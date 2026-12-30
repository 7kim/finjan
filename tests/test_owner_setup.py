"""Owner Setup, using signed-in simulated phones and fake xBloom accounts."""

import logging
import stat
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from finjan.api.app import API_PREFIX, PHONE_COOKIE, create_app
from finjan.core.hub import Hub
from finjan.core.machine import NoMachineDriver
from finjan.core.profiles import BROTHER, GUEST, HAKIM, ProfileSyncs, get_profile, set_xbloom_login
from finjan.core.secrets import load_secrets, uninstall_log_redaction
from finjan.core.storage import migrate
from finjan.driver.account import AccountSignInError
from finjan.main import BROTHER_NAME_ENV, name_the_brother
from tests.fake_hub import PI
from tests.test_brother_sync import (
    BROTHER_EMAIL,
    BROTHER_PASSWORD,
    HAKIM_EMAIL,
    HAKIM_PASSWORD,
    TwoAccounts,
    names,
    recipe,
)
from tests.test_phones import FROM_IPHONE, IPHONE, TAILNET_PHONE

SETUP = f"{API_PREFIX}/phone/setup"
NEW_EMAIL = "replacement@example.invalid"
NEW_PASSWORD = 'fake-replacement-"password"'


@pytest.fixture
def configured(engine: Engine, tmp_path: Path) -> Iterator[tuple[Hub, Path, TwoAccounts]]:
    migrate(engine)
    path = tmp_path / "secrets.toml"
    path.write_text('[ai]\ngemini_api_key = "fake-ai-key"\n')
    path.chmod(0o600)
    accounts = TwoAccounts()
    hub = Hub(
        engine,
        ProfileSyncs(engine, load_secrets(path), accounts, secrets_path=path),
        NoMachineDriver(),
    )
    try:
        yield hub, path, accounts
    finally:
        uninstall_log_redaction()


def send_as(client: TestClient, hub: Hub, profile: str) -> None:
    code = hub.make_phone_code(profile, source=PI)
    client.cookies.set(PHONE_COOKIE, hub.sign_in_phone(code.code, source=IPHONE).secret)


def test_setup_requires_owner_cookie(configured: tuple[Hub, Path, TwoAccounts]) -> None:
    hub, path, accounts = configured
    original = path.read_bytes()
    with TestClient(create_app(hub, run_background=False), client=TAILNET_PHONE) as client:
        assert client.get(SETUP).status_code == 401
        send_as(client, hub, BROTHER)
        assert client.get(SETUP).status_code == 403
        assert (
            client.put(
                f"{SETUP}/{HAKIM}/name", json={"name": "Wrong"}, headers=FROM_IPHONE
            ).status_code
            == 403
        )
        assert (
            client.put(
                f"{SETUP}/{HAKIM}/xbloom",
                json={"email": HAKIM_EMAIL, "password": HAKIM_PASSWORD},
                headers=FROM_IPHONE,
            ).status_code
            == 403
        )
        send_as(client, hub, HAKIM)
        assert (
            client.put(
                f"{SETUP}/{GUEST}/name", json={"name": "Wrong"}, headers=FROM_IPHONE
            ).status_code
            == 409
        )
        assert (
            client.put(
                f"{SETUP}/{BROTHER}/name", json={"name": "    "}, headers=FROM_IPHONE
            ).status_code
            == 422
        )
    assert path.read_bytes() == original
    assert accounts.logins == []


def test_saved_name_survives_the_startup_default(
    engine: Engine, configured: tuple[Hub, Path, TwoAccounts]
) -> None:
    hub, _, _ = configured
    with TestClient(create_app(hub, run_background=False), client=TAILNET_PHONE) as client:
        send_as(client, hub, HAKIM)
        answer = client.put(
            f"{SETUP}/{BROTHER}/name", json={"name": "  Omar  "}, headers=FROM_IPHONE
        )
        assert answer.json() == {
            "id": BROTHER,
            "name": "Omar",
            "connected": False,
            "last_success_at": None,
            "sync_error": None,
        }
        name_the_brother(engine, {BROTHER_NAME_ENV: "Earlier name"})
        assert get_profile(engine, BROTHER).name == "Omar"
        assert get_profile(engine, BROTHER).id == BROTHER
        send_as(client, hub, BROTHER)
        assert client.get(f"{API_PREFIX}/phone").json()["profile"]["name"] == "Omar"


def test_saves_both_accounts_and_keeps_secrets_private(
    engine: Engine, configured: tuple[Hub, Path, TwoAccounts], caplog: pytest.LogCaptureFixture
) -> None:
    hub, path, _accounts = configured
    set_xbloom_login(engine, BROTHER, None)
    with TestClient(create_app(hub, run_background=False), client=TAILNET_PHONE) as client:
        send_as(client, hub, HAKIM)
        for profile, email, password in (
            (HAKIM, HAKIM_EMAIL, HAKIM_PASSWORD),
            (BROTHER, BROTHER_EMAIL, BROTHER_PASSWORD),
        ):
            response = client.put(
                f"{SETUP}/{profile}/xbloom",
                json={"email": email, "password": password},
                headers=FROM_IPHONE,
            )
            assert response.status_code == 200, response.text
            assert response.json()["connected"] is True
            assert response.json()["last_success_at"] is not None
            assert email not in response.text
            assert password not in response.text
        duplicate = client.put(
            f"{SETUP}/{BROTHER}/xbloom",
            json={"email": HAKIM_EMAIL.upper(), "password": HAKIM_PASSWORD},
            headers=FROM_IPHONE,
        )
        assert duplicate.status_code == 422
        assert "another profile" in duplicate.json()["error"]["message"]
        listing = client.get(SETUP)
        assert listing.status_code == 200
        with caplog.at_level(logging.WARNING):
            logging.warning("Fake provider returned %s %s", BROTHER_EMAIL, BROTHER_PASSWORD)
        assert not any(
            value in listing.text + caplog.text
            for value in (HAKIM_EMAIL, HAKIM_PASSWORD, BROTHER_EMAIL, BROTHER_PASSWORD)
        )
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    secrets = load_secrets(path)
    assert secrets.xbloom[HAKIM].password.reveal() == HAKIM_PASSWORD
    assert secrets.xbloom[BROTHER].password.reveal() == BROTHER_PASSWORD
    assert secrets.ai.gemini_api_key is not None
    assert secrets.ai.gemini_api_key.reveal() == "fake-ai-key"
    assert names(engine, HAKIM) == ["Hakim's omni", "Shared pick"]
    assert names(engine, BROTHER) == ["Brother's tea", "Shared pick"]


def test_replacing_account_starts_a_new_status_and_later_failure_keeps_success(
    engine: Engine, configured: tuple[Hub, Path, TwoAccounts]
) -> None:
    hub, path, accounts = configured
    with TestClient(create_app(hub, run_background=False), client=TAILNET_PHONE) as client:
        send_as(client, hub, HAKIM)
        endpoint = f"{SETUP}/{HAKIM}/xbloom"
        first = client.put(
            endpoint,
            json={"email": HAKIM_EMAIL, "password": HAKIM_PASSWORD},
            headers=FROM_IPHONE,
        )
        assert first.json()["last_success_at"] is not None
        accounts.passwords[NEW_EMAIL] = NEW_PASSWORD
        accounts.recipes[NEW_EMAIL] = [recipe("63", "New account coffee")]
        accounts.errors[NEW_EMAIL] = AccountSignInError(
            f"xBloom refused {NEW_EMAIL} or {NEW_PASSWORD}."
        )
        replacement = {"email": NEW_EMAIL, "password": NEW_PASSWORD}
        failed = client.put(endpoint, json=replacement, headers=FROM_IPHONE)
        assert failed.json()["last_success_at"] is None
        assert "xBloom refused" in failed.json()["sync_error"]
        assert NEW_EMAIL not in failed.text
        assert NEW_PASSWORD not in failed.text
        del accounts.errors[NEW_EMAIL]
        result = client.put(endpoint, json=replacement, headers=FROM_IPHONE).json()
        assert result["last_success_at"] is not None
        accounts.errors[NEW_EMAIL] = AccountSignInError("xBloom says the account is unavailable.")
        again = client.put(endpoint, json=replacement, headers=FROM_IPHONE).json()
        assert again["last_success_at"] == result["last_success_at"]
        assert "unavailable" in again["sync_error"]
    assert load_secrets(path).xbloom[HAKIM].email == NEW_EMAIL
    assert set(names(engine, HAKIM)) == {"Hakim's omni", "Shared pick", "New account coffee"}
    restarted = Hub(
        engine,
        ProfileSyncs(engine, load_secrets(path), accounts, secrets_path=path),
        NoMachineDriver(),
    )
    with TestClient(create_app(restarted, run_background=False), client=TAILNET_PHONE) as client:
        send_as(client, restarted, HAKIM)
        status = client.get(SETUP).json()["profiles"][0]
        assert status["connected"] is True
        assert status["last_success_at"] == result["last_success_at"]


def test_link_failure_restores_the_secrets_file(
    configured: tuple[Hub, Path, TwoAccounts], monkeypatch: pytest.MonkeyPatch
) -> None:
    from sqlalchemy.exc import SQLAlchemyError

    from finjan.core.profiles import sync

    def cannot_commit(*_args: object, **_kwargs: object) -> None:
        raise SQLAlchemyError("simulated commit failure")

    hub, path, accounts = configured
    original = path.read_bytes()
    monkeypatch.setattr(sync, "set_xbloom_login", cannot_commit)
    with TestClient(create_app(hub, run_background=False), client=TAILNET_PHONE) as client:
        send_as(client, hub, HAKIM)
        answer = client.put(
            f"{SETUP}/{HAKIM}/xbloom",
            json={"email": HAKIM_EMAIL, "password": HAKIM_PASSWORD},
            headers=FROM_IPHONE,
        )
        assert answer.status_code == 422
        assert answer.json()["error"]["code"] == "owner_setup_invalid"
        assert client.get(SETUP).json()["profiles"][0]["connected"] is False
    assert path.read_bytes() == original
    assert accounts.logins == []
