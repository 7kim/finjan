"""The hub's entry point: the ``finjan-hub`` command.

This is the one place that puts the hub together. It sits above the four
layers: it loads the secrets, builds the real xBloom account from the driver,
hands it to core, and serves the API on top. It holds no rules of its own.
See ``docs/decisions/0013-hub-api-v1.md``.

Order matters. The secrets are loaded and log redaction is on before anything
else runs, so no log line, from Finjan or any library, can print a secret
(NFR-10, decision 0007). A bad secrets file stops the hub with exit code 78.
"""

import logging
import os
import sys
from dataclasses import dataclass
from functools import partial

import uvicorn
from sqlalchemy import Engine

from finjan.api.app import create_app
from finjan.core.ai import AiConnections
from finjan.core.backup import BackupRunner, RestoreTester
from finjan.core.brewing import interrupt_unfinished_brews, wait_out_running_brew
from finjan.core.brewing.live import LiveBrew
from finjan.core.hub import Hub, brew_queue
from finjan.core.machine import (
    LINK_KEPT_S,
    DriverMachineStatus,
    MachineStatusSource,
    NoMachineDriver,
)
from finjan.core.profiles import BROTHER, ProfileSyncs, get_profile, rename_profile
from finjan.core.profiles.store import PROFILE_NAME_LENGTH
from finjan.core.secrets import (
    EXIT_CONFIG,
    default_secrets_path,
    install_log_redaction,
    load_secrets_or_exit,
)
from finjan.core.storage import create_db_engine, migrate
from finjan.driver.interface import MachineDriver
from finjan.driver.link import xbloom_link_factory
from finjan.driver.simulator import SimulatedDriver
from finjan.driver.xbloom_account import XBloomAccount
from finjan.driver.xbloom_driver import XBloomDriver
from finjan.driver.xbloom_share import XBloomSharedRecipes
from finjan.mcp import add_mcp

MACHINE_ENV = "FINJAN_MACHINE"
BLUETOOTH_NAME_ENV = "FINJAN_BLUETOOTH_NAME"
"""The name the real xBloom Studio advertises over Bluetooth, such as "XBLOOM ABC123"."""
HOST_ENV = "FINJAN_HOST"
PORT_ENV = "FINJAN_PORT"
FIREWALL_PORT_ENV = "FINJAN_FIREWALL_PORT"
BROTHER_NAME_ENV = "FINJAN_BROTHER_NAME"
"""The name the brother's profile shows. Until it is set, the profile shows "Brother"."""
DEFAULT_HOST = "127.0.0.1"
"""Only the Pi itself. The installer sets 0.0.0.0, behind its firewall, once the Pi is on
the tailnet (#29, decision 0023)."""
DEFAULT_PORT = 8000

log = logging.getLogger("finjan")


@dataclass(frozen=True)
class Address:
    """Where the API listens."""

    host: str
    port: int


STOP_WAIT_S = 3
"""How long a stopping hub waits for open requests, in seconds."""


def listen_address(environ: dict[str, str] | None = None) -> Address:
    """The host and port from ``FINJAN_HOST`` and ``FINJAN_PORT``, or the defaults.

    A port that isn't a number from 1 to 65535 or differs from the installed
    firewall's port stops the hub with exit code 78.
    """
    env = os.environ if environ is None else environ
    host = env.get(HOST_ENV) or DEFAULT_HOST
    raw_port = env.get(PORT_ENV) or str(DEFAULT_PORT)
    try:
        port = int(raw_port)
    except ValueError:
        port = 0
    if not 1 <= port <= 65535:
        print(f"Finjan can't start: {PORT_ENV} must be a port from 1 to 65535.", file=sys.stderr)
        raise SystemExit(EXIT_CONFIG)
    protected_port = env.get(FIREWALL_PORT_ENV)
    if protected_port is not None and protected_port != str(port):
        print(
            "Finjan can't start: FINJAN_PORT differs from the firewall port. "
            "Restore the previous port or rerun the installer.",
            file=sys.stderr,
        )
        raise SystemExit(EXIT_CONFIG)
    return Address(host=host, port=port)


def machine_driver(environ: dict[str, str] | None = None) -> MachineDriver | None:
    """The machine the hub drives, from ``FINJAN_MACHINE``.

    ``xbloom`` drives the real xBloom Studio over Bluetooth, found by its name in
    ``FINJAN_BLUETOOTH_NAME`` (#162). Nothing connects until the hub needs the machine.
    ``simulator`` drives a simulated xBloom Studio, for trying the API, brews
    included, with no machine. Unset or ``none`` gives no machine (None).
    Anything else, or ``xbloom`` with no name, stops the hub with exit code 78.
    """
    env = os.environ if environ is None else environ
    choice = (env.get(MACHINE_ENV) or "none").strip().lower()
    if choice == "none":
        return None
    if choice == "simulator":
        return SimulatedDriver(release_after_s=LINK_KEPT_S)
    if choice == "xbloom":
        name = (env.get(BLUETOOTH_NAME_ENV) or "").strip()
        if name:
            return XBloomDriver(xbloom_link_factory(name), release_after_s=LINK_KEPT_S)
        print(
            f"Finjan can't start: {MACHINE_ENV}=xbloom needs the machine's Bluetooth name "
            f"in {BLUETOOTH_NAME_ENV} (see docs/setup.md).",
            file=sys.stderr,
        )
        raise SystemExit(EXIT_CONFIG)
    print(f"Finjan can't start: {MACHINE_ENV} must be none, simulator or xbloom.", file=sys.stderr)
    raise SystemExit(EXIT_CONFIG)


def machine_source(environ: dict[str, str] | None = None) -> MachineStatusSource:
    """The machine status the hub reports, from ``FINJAN_MACHINE`` (see :func:`machine_driver`)."""
    return status_source(machine_driver(environ))


def status_source(driver: MachineDriver | None) -> MachineStatusSource:
    """The machine status of ``driver``, or "not connected" with no machine."""
    return NoMachineDriver() if driver is None else DriverMachineStatus(driver)


def brother_name(environ: dict[str, str] | None = None) -> str | None:
    """The brother's name from ``FINJAN_BROTHER_NAME``, or None to keep the one he has.

    A name longer than :data:`PROFILE_NAME_LENGTH` characters stops the hub with exit code 78.
    """
    env = os.environ if environ is None else environ
    name = (env.get(BROTHER_NAME_ENV) or "").strip()
    if not name:
        return None
    if len(name) > PROFILE_NAME_LENGTH:
        print(
            f"Finjan can't start: {BROTHER_NAME_ENV} must be "
            f"{PROFILE_NAME_LENGTH} characters or fewer.",
            file=sys.stderr,
        )
        raise SystemExit(EXIT_CONFIG)
    return name


def name_the_brother(engine: Engine, environ: dict[str, str] | None = None) -> None:
    """Give the brother's profile the name in ``FINJAN_BROTHER_NAME``, when it is set."""
    profile = get_profile(engine, BROTHER)
    if profile.owner_named:
        return
    name = brother_name(environ)
    if name is not None and profile.name != name:
        rename_profile(engine, BROTHER, name)


def main() -> None:
    """Start the hub: secrets first, then the database, the sync, the backup, its weekly
    restore test and the API.

    Once the database is migrated, any brew the last run of the hub left
    unfinished is recorded as interrupted, before the API serves anything.
    """
    secrets = load_secrets_or_exit()
    install_log_redaction(secrets)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")

    address = listen_address()
    driver = machine_driver()
    engine = create_db_engine()
    migrate(engine)
    # A brew the last run left unfinished, as after a power cut, is closed off
    # before anything can brew, and never resumed (#40, decision 0025).
    interrupted = interrupt_unfinished_brews(engine)
    name_the_brother(engine)
    account = XBloomAccount()
    hub = Hub(
        engine=engine,
        # Each profile with its own xBloom account syncs on its own (#41).
        # Each also writes the recipes its profile made in Finjan to that account (#44).
        sync=ProfileSyncs(
            engine, secrets, account, writer=account, secrets_path=default_secrets_path()
        ),
        machine=status_source(driver),
        # The Pi opens the link on a touch and can let it go (decision 0063).
        driver=driver,
        # The brew action and the status read the same driver (decision 0016).
        queue=None if driver is None else brew_queue(engine, driver),
        # The live brew status hears the same driver (#35, decision 0022).
        live=LiveBrew(driver),
        # Once a day, data only, add-only, to the backup repo (#48, decision 0027).
        backup=BackupRunner(engine, secrets),
        # Once a week, rebuild a working hub from the newest backup (#49, decision 0028).
        restore=RestoreTester(engine, secrets),
        # A friend's recipe, read from its xBloom share link, with no sign-in (#45).
        shares=XBloomSharedRecipes(),
        # The AI keys the owner saves in Setup, in the same secrets file (#67).
        ai=AiConnections(secrets, default_secrets_path()),
        # The machine may still be brewing what the last run left (#117).
        at_start=partial(wait_out_running_brew, driver) if driver and interrupted else None,
    )
    log.info("Finjan hub %s starting on %s:%d", hub.info().hub_version, address.host, address.port)
    app = create_app(hub)
    # Claude and Codex, on a computer on the tailnet (#79, decision 0080).
    add_mcp(app, hub)
    uvicorn.run(
        app,
        host=address.host,
        port=address.port,
        log_config=None,
        # The touchscreen's live stream never ends by itself, so the hub can't wait for
        # it: it has to get to letting the machine's link go before systemd kills it.
        timeout_graceful_shutdown=STOP_WAIT_S,
    )


if __name__ == "__main__":  # pragma: no cover - how the restore test starts a second hub (#49)
    main()
