"""Phone sign-in (#30, Q-12, decision 0026): each iPhone knows whose it is.

A phone signs in once, with a six-digit code made on the Pi, and keeps a
secret of its own. The hub keeps only hashes. These tests cover the codes,
the secrets, signing out from the phone and from the Pi, where requests may
come from, the activity log, the API's cookie, the Pi's Phones page and the
migration. Every value is fake.
"""

import hashlib
import html
import re
import subprocess
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest
from alembic import command
from fastapi.testclient import TestClient
from sqlalchemy import Engine, inspect, select
from sqlalchemy.orm import Session

from finjan.api.app import API_PREFIX, PHONE_COOKIE, SCREEN_DIR, SURFACE_HEADER, create_app
from finjan.api.phone_view import PHONES_PATH, render_phones
from finjan.core.activity import (
    MAX_ENTRIES,
    ActivityAction,
    ActivitySource,
    AiName,
    Surface,
    list_activity,
)
from finjan.core.errors import (
    NotOverTailscaleError,
    PhoneNotFoundError,
    PhoneNotSignedInError,
    PiOnlyError,
    ProfileKeepsNothingError,
    ProfileNotFoundError,
    SignInCodeWrongError,
)
from finjan.core.phones import (
    CODE_LIFETIME,
    MAX_WRONG_TRIES,
    claim_sign_in_code,
    is_tailnet,
    is_the_pi,
    list_phones,
    make_sign_in_code,
    phone_for_secret,
    remove_phone,
    require_phone_network,
    require_the_pi,
    sign_out_phone,
)
from finjan.core.profiles import BROTHER, GUEST, HAKIM
from finjan.core.storage import (
    PhoneRow,
    PhoneSignInCodeRow,
    current_revision,
    migrate,
)
from finjan.core.storage.database import alembic_config
from tests.fake_hub import PI, SeededHub, seeded_hub

NOW = datetime(2026, 12, 27, 7, 0, tzinfo=UTC)
IPHONE = ActivitySource(Surface.IPHONE)
TAILNET_PHONE = ("100.101.102.103", 50000)
THE_PI = ("127.0.0.1", 50000)
HOME_WIFI = ("192.168.1.20", 50000)
FROM_IPHONE = {SURFACE_HEADER: "iphone"}


class Clock:
    """A clock the test moves on by hand."""

    def __init__(self) -> None:
        self.now = NOW

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def migrated(engine: Engine) -> Engine:
    migrate(engine)
    return engine


@pytest.fixture
def seeded(engine: Engine) -> SeededHub:
    return seeded_hub(engine)


def client_from(seeded: SeededHub, address: tuple[str, int]) -> TestClient:
    return TestClient(create_app(seeded.hub, run_background=False), client=address)


@pytest.fixture
def phone(seeded: SeededHub) -> Iterator[TestClient]:
    """The iPhone web app's view of the hub: over the tailnet."""
    with client_from(seeded, TAILNET_PHONE) as test_client:
        yield test_client


@pytest.fixture
def pi(seeded: SeededHub) -> Iterator[TestClient]:
    """The Pi's own browser and commands: from the Pi itself."""
    with client_from(seeded, THE_PI) as test_client:
        yield test_client


def stored_hashes(engine: Engine) -> str:
    with Session(engine) as session:
        codes = session.scalars(select(PhoneSignInCodeRow.code_hash)).all()
        secrets = session.scalars(select(PhoneRow.secret_hash)).all()
    return " ".join([*codes, *secrets])


# --- Codes --------------------------------------------------------------------


def test_a_code_is_six_digits_for_ten_minutes(migrated: Engine, clock: Clock) -> None:
    made = make_sign_in_code(migrated, HAKIM, clock=clock)
    assert re.fullmatch(r"[0-9]{6}", made.code)
    assert made.profile == HAKIM
    assert made.expires_at == NOW + CODE_LIFETIME == NOW + timedelta(minutes=10)


def test_a_code_signs_one_phone_in_once(migrated: Engine, clock: Clock) -> None:
    made = make_sign_in_code(migrated, HAKIM, clock=clock)
    signed = claim_sign_in_code(migrated, made.code, clock=clock)
    assert signed.phone.profile == HAKIM
    assert signed.phone.signed_in_at == NOW
    with pytest.raises(SignInCodeWrongError):
        claim_sign_in_code(migrated, made.code, clock=clock)


def test_a_code_stops_working_after_ten_minutes(migrated: Engine, clock: Clock) -> None:
    made = make_sign_in_code(migrated, BROTHER, clock=clock)
    clock.now = NOW + CODE_LIFETIME
    with pytest.raises(SignInCodeWrongError) as raised:
        claim_sign_in_code(migrated, made.code, clock=clock)
    assert raised.value.profile is None  # no code is open any more


def test_a_new_code_ends_the_one_still_open(migrated: Engine, clock: Clock) -> None:
    first = make_sign_in_code(migrated, HAKIM, clock=clock)
    second = make_sign_in_code(migrated, BROTHER, clock=clock)
    if first.code != second.code:
        with pytest.raises(SignInCodeWrongError):
            claim_sign_in_code(migrated, first.code, clock=clock)
    assert claim_sign_in_code(migrated, second.code, clock=clock).phone.profile == BROTHER


def test_too_many_wrong_codes_stop_the_open_code(migrated: Engine, clock: Clock) -> None:
    made = make_sign_in_code(migrated, HAKIM, clock=clock)
    wrong = f"{(int(made.code) + 1) % 1_000_000:06d}"
    for _ in range(MAX_WRONG_TRIES):
        with pytest.raises(SignInCodeWrongError) as raised:
            claim_sign_in_code(migrated, wrong, clock=clock)
        assert raised.value.profile == HAKIM
    with pytest.raises(SignInCodeWrongError):
        claim_sign_in_code(migrated, made.code, clock=clock)


def test_wrong_codes_sent_at_the_same_time_all_count(migrated: Engine, clock: Clock) -> None:
    made = make_sign_in_code(migrated, HAKIM, clock=clock)
    wrong = f"{(int(made.code) + 1) % 1_000_000:06d}"

    def guess(_: int) -> None:
        with pytest.raises(SignInCodeWrongError):
            claim_sign_in_code(migrated, wrong, clock=clock)

    with ThreadPoolExecutor(max_workers=40) as pool:
        list(pool.map(guess, range(40)))
    with Session(migrated) as session:
        assert session.scalars(select(PhoneSignInCodeRow.wrong_tries)).one() == MAX_WRONG_TRIES
    with pytest.raises(SignInCodeWrongError):
        claim_sign_in_code(migrated, made.code, clock=clock)


def test_a_few_wrong_codes_leave_the_right_one_working(migrated: Engine, clock: Clock) -> None:
    made = make_sign_in_code(migrated, HAKIM, clock=clock)
    wrong = f"{(int(made.code) + 1) % 1_000_000:06d}"
    for _ in range(MAX_WRONG_TRIES - 1):
        with pytest.raises(SignInCodeWrongError):
            claim_sign_in_code(migrated, wrong, clock=clock)
    assert claim_sign_in_code(migrated, made.code, clock=clock).phone.profile == HAKIM


def test_the_guest_has_no_phone_of_its_own(migrated: Engine) -> None:
    with pytest.raises(ProfileKeepsNothingError):
        make_sign_in_code(migrated, GUEST)
    with pytest.raises(ProfileNotFoundError):
        make_sign_in_code(migrated, "cousin")


# --- Secrets ------------------------------------------------------------------


def test_the_hub_keeps_only_hashes(migrated: Engine, clock: Clock) -> None:
    made = make_sign_in_code(migrated, HAKIM, clock=clock)
    assert hashlib.sha256(made.code.encode()).hexdigest() in stored_hashes(migrated)
    signed = claim_sign_in_code(migrated, made.code, clock=clock)
    stored = stored_hashes(migrated)
    assert signed.secret not in stored
    assert hashlib.sha256(signed.secret.encode()).hexdigest() in stored
    assert len(signed.secret) >= 40


def test_the_secret_says_whose_phone_it_is(migrated: Engine, clock: Clock) -> None:
    hakims = claim_sign_in_code(
        migrated, make_sign_in_code(migrated, HAKIM, clock=clock).code, clock=clock
    )
    brothers = claim_sign_in_code(
        migrated, make_sign_in_code(migrated, BROTHER, clock=clock).code, clock=clock
    )
    clock.now = NOW + timedelta(days=3)
    seen = phone_for_secret(migrated, hakims.secret, clock=clock)
    assert (seen.id, seen.profile, seen.last_seen_at) == (hakims.phone.id, HAKIM, clock.now)
    assert phone_for_secret(migrated, brothers.secret, clock=clock).profile == BROTHER


@pytest.mark.parametrize("secret", [None, "", "not-a-secret-finjan-gave", "x" * 500])
def test_no_secret_or_a_wrong_one_is_not_signed_in(migrated: Engine, secret: str | None) -> None:
    with pytest.raises(PhoneNotSignedInError):
        phone_for_secret(migrated, secret)


def test_signing_out_ends_the_secret(migrated: Engine, clock: Clock) -> None:
    signed = claim_sign_in_code(
        migrated, make_sign_in_code(migrated, HAKIM, clock=clock).code, clock=clock
    )
    assert sign_out_phone(migrated, signed.secret).id == signed.phone.id
    with pytest.raises(PhoneNotSignedInError):
        phone_for_secret(migrated, signed.secret)


def test_the_pi_signs_out_a_lost_phone(migrated: Engine, clock: Clock) -> None:
    lost = claim_sign_in_code(
        migrated, make_sign_in_code(migrated, HAKIM, clock=clock).code, clock=clock
    )
    new = claim_sign_in_code(
        migrated, make_sign_in_code(migrated, HAKIM, clock=clock).code, clock=clock
    )
    assert [p.id for p in list_phones(migrated)] == [lost.phone.id, new.phone.id]
    remove_phone(migrated, lost.phone.id)
    with pytest.raises(PhoneNotSignedInError):
        phone_for_secret(migrated, lost.secret)
    assert phone_for_secret(migrated, new.secret).id == new.phone.id
    with pytest.raises(PhoneNotFoundError):
        remove_phone(migrated, lost.phone.id)


def test_phones_list_in_the_pis_profile_order(migrated: Engine, clock: Clock) -> None:
    for profile in (BROTHER, HAKIM):
        claim_sign_in_code(
            migrated, make_sign_in_code(migrated, profile, clock=clock).code, clock=clock
        )
    assert [p.profile for p in list_phones(migrated)] == [HAKIM, BROTHER]


# --- Where requests come from -------------------------------------------------


@pytest.mark.parametrize(
    ("host", "pi", "tailnet"),
    [
        ("127.0.0.1", True, False),
        ("::1", True, False),
        ("::ffff:127.0.0.1", True, False),
        ("100.64.0.1", False, True),
        ("100.127.255.254", False, True),
        ("fd7a:115c:a1e0::1234", False, True),
        ("::ffff:100.101.102.103", False, True),
        ("100.128.0.1", False, False),
        ("192.168.1.20", False, False),
        ("10.0.0.5", False, False),
        ("8.8.8.8", False, False),
        ("testclient", False, False),
        ("", False, False),
        (None, False, False),
    ],
)
def test_where_a_request_comes_from(host: str | None, pi: bool, tailnet: bool) -> None:
    assert is_the_pi(host) is pi
    assert is_tailnet(host) is tailnet


def test_only_the_pi_makes_codes_and_phones_use_the_tailnet() -> None:
    require_the_pi("127.0.0.1")
    with pytest.raises(PiOnlyError):
        require_the_pi("100.101.102.103")
    require_phone_network("100.101.102.103")
    require_phone_network("127.0.0.1")
    with pytest.raises(NotOverTailscaleError):
        require_phone_network("192.168.1.20")


# --- The activity log ---------------------------------------------------------


def test_each_phone_action_writes_one_entry(seeded: SeededHub, engine: Engine) -> None:
    hub = seeded.hub
    made = hub.make_phone_code(HAKIM, source=PI)
    wrong = f"{(int(made.code) + 1) % 1_000_000:06d}"
    with pytest.raises(SignInCodeWrongError):
        hub.sign_in_phone(wrong, source=IPHONE)
    signed = hub.sign_in_phone(made.code, source=IPHONE)
    hub.sign_out_phone(signed.secret, source=IPHONE)
    other = hub.sign_in_phone(hub.make_phone_code(BROTHER, source=PI).code, source=IPHONE)
    hub.remove_phone(other.phone.id, source=PI)

    log = list_activity(engine, limit=MAX_ENTRIES)[::-1]
    assert [(e.action, e.profile, e.source.surface, e.outcome) for e in log] == [
        (ActivityAction.PHONE_CODE_MADE, HAKIM, Surface.PI, "done"),
        (ActivityAction.PHONE_SIGNED_IN, HAKIM, Surface.IPHONE, "sign_in_code_wrong"),
        (ActivityAction.PHONE_SIGNED_IN, HAKIM, Surface.IPHONE, "done"),
        (ActivityAction.PHONE_SIGNED_OUT, HAKIM, Surface.IPHONE, "done"),
        (ActivityAction.PHONE_CODE_MADE, BROTHER, Surface.PI, "done"),
        (ActivityAction.PHONE_SIGNED_IN, BROTHER, Surface.IPHONE, "done"),
        (ActivityAction.PHONE_REMOVED, BROTHER, Surface.PI, "done"),
    ]
    assert log[2].detail == f"phone {signed.phone.id}"
    # Asking whose phone it is reads; it writes nothing.
    hub.this_phone(
        hub.sign_in_phone(hub.make_phone_code(HAKIM, source=PI).code, source=IPHONE).secret
    )
    assert len(list_activity(engine, limit=MAX_ENTRIES)) == len(log) + 2


def test_a_wrong_code_with_none_open_logs_nothing(seeded: SeededHub, engine: Engine) -> None:
    with pytest.raises(SignInCodeWrongError):
        seeded.hub.sign_in_phone("123456", source=IPHONE)
    assert list_activity(engine, limit=MAX_ENTRIES) == []


def test_the_guests_code_is_refused_and_logged(seeded: SeededHub, engine: Engine) -> None:
    with pytest.raises(ProfileKeepsNothingError):
        seeded.hub.make_phone_code(GUEST, source=PI)
    [entry] = list_activity(engine, limit=MAX_ENTRIES)
    assert (entry.profile, entry.outcome) == (GUEST, "profile_keeps_nothing")


# --- The API: the phone's cookie ----------------------------------------------


def _code(pi: TestClient, profile: str = HAKIM) -> str:
    response = pi.post(
        f"{API_PREFIX}/phones/sign-in-codes",
        json={"profile": profile},
        headers={SURFACE_HEADER: "pi"},
    )
    assert response.status_code == 200, response.text
    code: str = response.json()["code"]
    return code


def _cookie_header(response_headers: list[str]) -> str:
    [header] = [h for h in response_headers if h.startswith(f"{PHONE_COOKIE}=")]
    return header


def test_signing_in_sets_a_cookie_only_the_hub_reads(pi: TestClient, phone: TestClient) -> None:
    response = phone.post(
        f"{API_PREFIX}/phone/sign-in", json={"code": _code(pi)}, headers=FROM_IPHONE
    )
    assert response.status_code == 200
    assert response.json()["profile"]["name"] == "Hakim"
    cookie = _cookie_header(response.headers.get_list("set-cookie"))
    assert "HttpOnly" in cookie
    assert "SameSite=lax" in cookie
    assert "Path=/" in cookie
    assert "Max-Age=34560000" in cookie
    assert "Secure" not in cookie  # plain HTTP on the tailnet; HTTPS would add it


def test_the_app_knows_whose_phone_it_is_with_no_picker(pi: TestClient, phone: TestClient) -> None:
    phone.post(
        f"{API_PREFIX}/phone/sign-in", json={"code": _code(pi, BROTHER)}, headers=FROM_IPHONE
    )
    response = phone.get(f"{API_PREFIX}/phone")
    assert response.status_code == 200
    assert response.json()["profile"]["id"] == BROTHER
    # Each open keeps the cookie for 400 days more.
    assert "Max-Age=34560000" in _cookie_header(response.headers.get_list("set-cookie"))


def test_a_phone_with_no_sign_in_is_asked_for_a_code(phone: TestClient) -> None:
    response = phone.get(f"{API_PREFIX}/phone")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "phone_not_signed_in"


def test_signing_out_clears_the_cookie(pi: TestClient, phone: TestClient) -> None:
    phone.post(f"{API_PREFIX}/phone/sign-in", json={"code": _code(pi)}, headers=FROM_IPHONE)
    response = phone.delete(f"{API_PREFIX}/phone", headers=FROM_IPHONE)
    assert response.status_code == 200
    assert 'finjan_phone=""' in _cookie_header(response.headers.get_list("set-cookie"))
    assert phone.get(f"{API_PREFIX}/phone").status_code == 401


def test_a_phone_the_pi_signed_out_is_asked_for_a_code(pi: TestClient, phone: TestClient) -> None:
    phone_id = phone.post(
        f"{API_PREFIX}/phone/sign-in", json={"code": _code(pi)}, headers=FROM_IPHONE
    ).json()["phone"]["id"]
    removed = pi.delete(f"{API_PREFIX}/phones/{phone_id}", headers={SURFACE_HEADER: "pi"})
    assert removed.status_code == 200
    assert phone.get(f"{API_PREFIX}/phone").status_code == 401


def test_the_phone_routes_refuse_the_home_network(seeded: SeededHub) -> None:
    with client_from(seeded, HOME_WIFI) as home:
        assert home.get(f"{API_PREFIX}/phone").json()["error"]["code"] == "not_over_tailscale"
        made = home.post(
            f"{API_PREFIX}/phones/sign-in-codes",
            json={"profile": HAKIM},
            headers={SURFACE_HEADER: "pi"},
        )
        assert made.json()["error"]["code"] == "pi_only"


# --- The Pi's Phones page -----------------------------------------------------


def test_the_phones_page_is_for_the_pi_only(pi: TestClient, phone: TestClient) -> None:
    page = pi.get(PHONES_PATH)
    assert page.status_code == 200
    assert page.headers["content-type"].startswith("text/html")
    text = html.unescape(page.text)
    assert "Sign in Hakim's phone" in text
    assert "Sign in Brother's phone" in text
    assert "Guest" not in text
    assert phone.get(PHONES_PATH).status_code == 403


def test_the_phones_page_shows_a_code_once(pi: TestClient, phone: TestClient) -> None:
    page = pi.post(f"{PHONES_PATH}/code/{HAKIM}")
    assert page.status_code == 200
    assert page.headers["cache-control"] == "no-store"
    match = re.search(r'<p class="code">([0-9]{6})</p>', page.text)
    assert match is not None
    signed = phone.post(
        f"{API_PREFIX}/phone/sign-in", json={"code": match.group(1)}, headers=FROM_IPHONE
    )
    assert signed.status_code == 200
    listed = pi.get(PHONES_PATH).text
    assert "Hakim's phone, signed in" in listed
    assert '<p class="code">' not in listed


def test_the_phones_page_signs_a_phone_out(pi: TestClient, phone: TestClient) -> None:
    phone_id = phone.post(
        f"{API_PREFIX}/phone/sign-in", json={"code": _code(pi)}, headers=FROM_IPHONE
    ).json()["phone"]["id"]
    done = pi.post(f"{PHONES_PATH}/{phone_id}/sign-out", follow_redirects=False)
    assert done.status_code == 303
    assert done.headers["location"] == PHONES_PATH
    assert "No phone is signed in yet." in pi.get(PHONES_PATH).text
    assert phone.get(f"{API_PREFIX}/phone").status_code == 401


def test_the_phones_page_works_by_touch_alone() -> None:
    page = render_phones([], [])
    assert "<input" not in page
    assert "<textarea" not in page
    assert "<select" not in page
    assert "<script" not in page
    assert ":hover" not in page
    assert "min-height: var(--touch-target);" in page
    assert "--touch-target: 64px;" in page


def test_the_pi_screen_links_to_the_phones_page() -> None:
    assert f'href="{PHONES_PATH}"' in (SCREEN_DIR / "index.html").read_text(encoding="utf-8")


# --- The tables and their migration -------------------------------------------


def test_both_tables_point_at_real_profiles(migrated: Engine) -> None:
    for table in ("phones", "phone_sign_in_codes"):
        foreign = {
            fk["constrained_columns"][0]: fk["referred_table"]
            for fk in inspect(migrated).get_foreign_keys(table)
        }
        assert foreign == {"profile": "profiles"}


def test_the_migration_goes_up_from_the_activity_log_and_back_down(engine: Engine) -> None:
    migrate(engine, "0009")
    assert "phones" not in inspect(engine).get_table_names()
    migrate(engine, "0012")
    assert current_revision(engine) == "0012"
    tables = set(inspect(engine).get_table_names())
    assert {"phones", "phone_sign_in_codes"} <= tables
    command.downgrade(alembic_config(engine), "0009")
    assert current_revision(engine) == "0009"
    tables = set(inspect(engine).get_table_names())
    assert not {"phones", "phone_sign_in_codes"} & tables


# --- Computers (#247) ----------------------------------------------------------


def test_a_person_connects_and_removes_only_their_own_computers(
    seeded: SeededHub, pi: TestClient
) -> None:
    hub = seeded.hub
    claude = ActivitySource(Surface.MCP, AiName.CLAUDE)

    def signed(code: str, source: ActivitySource) -> str:
        return hub.sign_in_phone(code, source=source).secret

    mine = signed(hub.make_phone_code(HAKIM, source=PI).code, IPHONE)
    theirs = signed(hub.make_phone_code(BROTHER, source=PI).code, IPHONE)
    computer = signed(hub.make_computer_code(mine, source=IPHONE).code, claude)

    assert hub.this_phone(computer)[1].id == HAKIM
    (listed,) = hub.computers(mine)
    assert listed.ai is AiName.CLAUDE
    assert hub.computers(theirs) == []
    assert "Hakim's computer with Claude" in html.unescape(pi.get(PHONES_PATH).text)
    for other in (listed.id, hub.this_phone(mine)[0].id):
        with pytest.raises(PhoneNotFoundError):
            hub.remove_computer(theirs, other, source=IPHONE)
    with pytest.raises(PhoneNotFoundError):  # their own phone isn't a computer
        hub.remove_computer(mine, hub.this_phone(mine)[0].id, source=IPHONE)

    hub.remove_computer(mine, listed.id, source=IPHONE)
    with pytest.raises(PhoneNotSignedInError):
        hub.this_phone(computer)
    assert hub.this_phone(mine)[1].id == HAKIM


def test_the_connect_script_has_the_address_asked_and_nothing_a_shell_would_run(
    phone: TestClient, seeded: SeededHub
) -> None:
    script = phone.get("/connect", headers={"Host": "finjan.example.ts.net:8000"})
    assert script.status_code == 200
    assert 'hub="http://finjan.example.ts.net:8000"' in script.text
    assert (
        subprocess.run(["/bin/bash", "-n"], input=script.text, text=True, check=False).returncode
        == 0
    )
    for host in ("a$(id)", 'a"b', "a`id`", "a;id", "a b"):
        assert phone.get("/connect", headers={"Host": host}).status_code == 400
    with client_from(seeded, HOME_WIFI) as outside:
        assert outside.get("/connect").status_code == 403
