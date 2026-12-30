"""The hub on the real xBloom driver, from ``FINJAN_MACHINE=xbloom`` (#162).

The Bluetooth link is the simulated one, so nothing here scans or connects.
"""

import asyncio
import configparser
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
import uvicorn
from fastapi import FastAPI

import finjan.main as hub_main
from finjan.core.brewing import BrewStatus
from finjan.core.hub import Hub
from finjan.core.secrets import EXIT_CONFIG, uninstall_log_redaction
from finjan.core.secrets.loader import SECRETS_PATH_ENV
from finjan.core.storage import create_db_engine
from finjan.core.storage.database import DATABASE_PATH_ENV
from finjan.driver.link import LinkFactory
from finjan.driver.simulator import SimulatedStudio, simulated_link_factory
from finjan.driver.xbloom_driver import XBloomDriver
from tests.fake_hub import BREWABLE, PI, READY, seeded_hub
from tests.test_main import write_secrets

NAME = "XBLOOM TEST01"
ON_THE_MACHINE = {"FINJAN_MACHINE": "xbloom", "FINJAN_BLUETOOTH_NAME": NAME}
HUB_UNIT = Path(__file__).parents[1] / "deploy" / "pi" / "finjan-hub.service"


@pytest.fixture
def studio(monkeypatch: pytest.MonkeyPatch) -> SimulatedStudio:
    """The simulated machine, answering to :data:`NAME` in place of Bluetooth."""
    studio = SimulatedStudio()

    def links(name: str) -> LinkFactory:
        assert name == NAME
        return simulated_link_factory(studio)

    monkeypatch.setattr(hub_main, "xbloom_link_factory", links)
    return studio


def test_xbloom_builds_the_real_driver_for_the_named_machine(studio: SimulatedStudio) -> None:
    driver = hub_main.machine_driver({**ON_THE_MACHINE, "FINJAN_BLUETOOTH_NAME": f" {NAME} "})
    assert isinstance(driver, XBloomDriver)
    status = asyncio.run(driver.connect())
    assert status.firmware_version == studio.firmware_version


@pytest.mark.parametrize("name", [None, "", "  "])
def test_a_missing_name_stops_the_hub_with_one_message(
    name: str | None, capsys: pytest.CaptureFixture[str]
) -> None:
    env = {"FINJAN_MACHINE": "xbloom"}
    if name is not None:
        env["FINJAN_BLUETOOTH_NAME"] = name
    with pytest.raises(SystemExit) as caught:
        hub_main.machine_driver(env)
    assert caught.value.code == EXIT_CONFIG
    (line,) = capsys.readouterr().err.splitlines()
    assert "FINJAN_BLUETOOTH_NAME" in line


def test_the_queue_the_status_and_the_live_brew_share_the_real_driver(
    studio: SimulatedStudio, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database = tmp_path / "data" / "finjan.sqlite3"
    engine = create_db_engine(database)
    seeded = seeded_hub(engine)
    # The real driver can't send bypass water yet, so brew the recipe without it.
    seeded.account.recipes = (replace(BREWABLE, bypass_water_ml=None, bypass_temperature=None),)
    assert asyncio.run(seeded.hub.sync_now(source=PI)).ok
    engine.dispose()
    monkeypatch.setenv(SECRETS_PATH_ENV, str(write_secrets(tmp_path)))
    monkeypatch.setenv(DATABASE_PATH_ENV, str(database))
    for key, value in ON_THE_MACHINE.items():
        monkeypatch.setenv(key, value)
    served: list[Hub] = []
    monkeypatch.setattr(uvicorn, "run", lambda app, **_: served.append(_hub_of(app)))
    try:
        hub_main.main()
    finally:
        uninstall_log_redaction()
    (hub,) = served

    async def scenario() -> None:
        async with asyncio.timeout(10):
            started = await hub.start_brew("r-1", "real-1", source=PI, ready=READY)
            brew = started.view.brew
            assert brew is not None
            status = await hub.machine_status()
            assert (status.connected, status.busy) == (True, True)
            assert status.firmware == studio.firmware_version
            assert hub.live_status().brew_id == brew.id
            while hub.brew_queue().busy:
                await asyncio.sleep(0.005)
            assert hub.brew(brew.id).status is BrewStatus.FINISHED
        assert studio.accepted == ["load_recipe", "start"]
        assert studio.link_open  # kept a while for the next brew (decision 0063)
        await hub.disconnect_machine()
        assert not studio.link_open  # let go, so the phone app can connect

    asyncio.run(scenario())


def _hub_of(app: Any) -> Hub:  # noqa: ANN401 - uvicorn.run takes any app
    assert isinstance(app, FastAPI)
    hub = app.state.hub
    assert isinstance(hub, Hub)
    return hub


def test_the_hub_service_can_reach_bluetooth() -> None:
    """BlueZ is reached over the system D-Bus, a local socket (decision 0013)."""
    unit = configparser.ConfigParser(strict=False, interpolation=None)
    unit.optionxform = str  # type: ignore[assignment,method-assign]
    unit.read(HUB_UNIT, encoding="utf-8")
    assert "bluetooth.service" in unit["Unit"]["After"]
    assert unit["Unit"]["Wants"] == "bluetooth.service"
    service = unit["Service"]
    # Each of these can cut the hub off from the D-Bus socket.
    for setting in ("RestrictAddressFamilies", "InaccessiblePaths", "RootDirectory", "DynamicUser"):
        assert setting not in service
    installer = (HUB_UNIT.parent / "install.sh").read_text(encoding="utf-8")
    assert 'add_groups "$HUB_USER" bluetooth' in installer
