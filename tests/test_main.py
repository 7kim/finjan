"""The hub's entry point (#18): secrets and redaction first, then the rest.

Nothing here starts a real server or reaches xBloom: ``uvicorn.run`` is
replaced, and the secrets file holds fake values only.
"""

import logging
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
import uvicorn
from fastapi import FastAPI

import finjan.main as hub_main
from finjan.core.hub import Hub
from finjan.core.machine import DriverMachineStatus, NoMachineDriver
from finjan.core.secrets import EXIT_CONFIG, uninstall_log_redaction
from finjan.core.secrets.loader import SECRETS_PATH_ENV
from finjan.core.storage import create_db_engine
from finjan.core.storage.database import DATABASE_PATH_ENV
from finjan.main import DEFAULT_HOST, DEFAULT_PORT, Address, listen_address, machine_source

FAKE_PASSWORD = "fake-xbloom-pass-0001"
GOOD_FILE = f"""
[xbloom.hakim]
email = "hakim@example.invalid"
password = "{FAKE_PASSWORD}"
"""


@pytest.fixture(autouse=True)
def _no_redaction_left_behind() -> Iterator[None]:
    yield
    uninstall_log_redaction()


def write_secrets(folder: Path) -> Path:
    path = folder / "secrets.toml"
    path.write_text(GOOD_FILE, encoding="utf-8")
    path.chmod(0o600)
    return path


def test_default_address_is_the_pi_only() -> None:
    assert listen_address({}) == Address(DEFAULT_HOST, DEFAULT_PORT)
    assert DEFAULT_HOST == "127.0.0.1"


def test_address_from_the_environment() -> None:
    env = {"FINJAN_HOST": "0.0.0.0", "FINJAN_PORT": "8080"}  # noqa: S104 - a test value
    assert listen_address(env) == Address("0.0.0.0", 8080)  # noqa: S104


@pytest.mark.parametrize("port", ["eighty", "0", "70000", "-1"])
def test_bad_port_stops_with_exit_78(port: str, capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as caught:
        listen_address({"FINJAN_PORT": port})
    assert caught.value.code == EXIT_CONFIG
    assert "FINJAN_PORT" in capsys.readouterr().err


def test_address_matches_the_firewall_port() -> None:
    assert listen_address({"FINJAN_PORT": "08081", "FINJAN_FIREWALL_PORT": "8081"}) == Address(
        DEFAULT_HOST, 8081
    )


def test_port_change_cannot_start_the_hub_behind_stale_firewall_rules(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as caught:
        listen_address({"FINJAN_PORT": "8081", "FINJAN_FIREWALL_PORT": "8000"})
    assert caught.value.code == EXIT_CONFIG
    assert "rerun the installer" in capsys.readouterr().err


def test_no_machine_by_default() -> None:
    assert isinstance(machine_source({}), NoMachineDriver)
    assert isinstance(machine_source({"FINJAN_MACHINE": "none"}), NoMachineDriver)


def test_simulator_machine() -> None:
    assert isinstance(machine_source({"FINJAN_MACHINE": "Simulator"}), DriverMachineStatus)


def test_unknown_machine_stops_with_exit_78(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as caught:
        machine_source({"FINJAN_MACHINE": "toaster"})
    assert caught.value.code == EXIT_CONFIG
    assert "FINJAN_MACHINE" in capsys.readouterr().err


def test_bad_secrets_file_stops_the_hub_before_anything_else(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(SECRETS_PATH_ENV, str(tmp_path / "missing.toml"))
    monkeypatch.setenv(DATABASE_PATH_ENV, str(tmp_path / "data" / "finjan.sqlite3"))

    def no_database(*_args: object) -> None:
        raise AssertionError("the database was opened before the secrets loaded")

    monkeypatch.setattr("finjan.main.create_db_engine", no_database)
    with pytest.raises(SystemExit) as caught:
        hub_main.main()
    assert caught.value.code == EXIT_CONFIG


def test_main_loads_secrets_and_redaction_first_then_serves_the_api(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(SECRETS_PATH_ENV, str(write_secrets(tmp_path)))
    monkeypatch.setenv(DATABASE_PATH_ENV, str(tmp_path / "data" / "finjan.sqlite3"))
    monkeypatch.delenv("FINJAN_HOST", raising=False)
    monkeypatch.delenv("FINJAN_PORT", raising=False)
    monkeypatch.delenv("FINJAN_MACHINE", raising=False)
    seen: dict[str, Any] = {}

    def engine_after_redaction(*args: Any) -> Any:  # noqa: ANN401 - passes through
        record = logging.getLogRecordFactory()("x", logging.INFO, "", 0, FAKE_PASSWORD, (), None)
        seen["redacted_before_database"] = record.getMessage() == "[redacted]"
        return create_db_engine(*args)

    def fake_run(app: FastAPI, **kwargs: Any) -> None:  # noqa: ANN401
        seen["app"] = app
        seen["kwargs"] = kwargs

    monkeypatch.setattr("finjan.main.create_db_engine", engine_after_redaction)
    monkeypatch.setattr(uvicorn, "run", fake_run)
    hub_main.main()

    assert seen["redacted_before_database"]
    assert seen["kwargs"]["host"] == DEFAULT_HOST
    assert seen["kwargs"]["port"] == DEFAULT_PORT
    assert isinstance(seen["app"].state.hub, Hub)
    assert (tmp_path / "data" / "finjan.sqlite3").is_file()
