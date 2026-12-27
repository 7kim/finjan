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

import uvicorn

from finjan.api.app import create_app
from finjan.core.brewing import interrupt_unfinished_brews
from finjan.core.brewing.live import LiveBrew
from finjan.core.hub import Hub, brew_queue
from finjan.core.machine import DriverMachineStatus, MachineStatusSource, NoMachineDriver
from finjan.core.secrets import EXIT_CONFIG, install_log_redaction, load_secrets_or_exit
from finjan.core.storage import create_db_engine, migrate
from finjan.core.sync import RecipeSyncer
from finjan.driver.interface import MachineDriver
from finjan.driver.simulator import SimulatedDriver
from finjan.driver.xbloom_account import XBloomAccount

MACHINE_ENV = "FINJAN_MACHINE"
HOST_ENV = "FINJAN_HOST"
PORT_ENV = "FINJAN_PORT"
DEFAULT_HOST = "127.0.0.1"
"""Only the Pi itself until Tailscale is set up in stage 2 (#29)."""
DEFAULT_PORT = 8000

log = logging.getLogger("finjan")


@dataclass(frozen=True)
class Address:
    """Where the API listens."""

    host: str
    port: int


def listen_address(environ: dict[str, str] | None = None) -> Address:
    """The host and port from ``FINJAN_HOST`` and ``FINJAN_PORT``, or the defaults.

    A port that isn't a number from 1 to 65535 stops the hub with exit code 78.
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
    return Address(host=host, port=port)


def machine_driver(environ: dict[str, str] | None = None) -> MachineDriver | None:
    """The machine the hub drives, from ``FINJAN_MACHINE``.

    ``simulator`` drives a simulated xBloom Studio, for trying the API, brews
    included, with no machine. Unset or ``none`` gives no machine (None) until
    the hub is set up to reach the real one over Bluetooth. Anything else stops
    the hub with exit code 78.
    """
    env = os.environ if environ is None else environ
    choice = (env.get(MACHINE_ENV) or "none").strip().lower()
    if choice == "none":
        return None
    if choice == "simulator":
        return SimulatedDriver()
    print(f"Finjan can't start: {MACHINE_ENV} must be none or simulator.", file=sys.stderr)
    raise SystemExit(EXIT_CONFIG)


def machine_source(environ: dict[str, str] | None = None) -> MachineStatusSource:
    """The machine status the hub reports, from ``FINJAN_MACHINE`` (see :func:`machine_driver`)."""
    return status_source(machine_driver(environ))


def status_source(driver: MachineDriver | None) -> MachineStatusSource:
    """The machine status of ``driver``, or "not connected" with no machine."""
    return NoMachineDriver() if driver is None else DriverMachineStatus(driver)


def main() -> None:
    """Start the hub: secrets first, then the database, the sync and the API.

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
    interrupt_unfinished_brews(engine)
    hub = Hub(
        engine=engine,
        sync=RecipeSyncer(engine, secrets, XBloomAccount()),
        machine=status_source(driver),
        # The brew action and the status read the same driver (decision 0016).
        queue=None if driver is None else brew_queue(engine, driver),
        # The live brew status hears the same driver (#35, decision 0022).
        live=LiveBrew(driver),
    )
    log.info("Finjan hub %s starting on %s:%d", hub.info().hub_version, address.host, address.port)
    uvicorn.run(create_app(hub), host=address.host, port=address.port, log_config=None)
