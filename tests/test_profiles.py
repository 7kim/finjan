"""Profiles (#26, FR-49, NFR-16): Hakim, his brother and a guest.

Each profile keeps its own favourites, usual, language, xBloom account link
and brew history, and one profile's data never shows for another. The guest
keeps nothing (Q-03). Beans, the machine and the schedule are shared, so they
aren't in a profile. All values are fake, and nothing reaches a machine.
"""

import asyncio
from datetime import timedelta

import pytest
from alembic import command
from sqlalchemy import Engine, delete, insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from finjan.core.brewing import BrewStatus, list_brews
from finjan.core.brewing.history import add_brew
from finjan.core.errors import ErrorCode, ProfileKeepsNothingError, ProfileNotFoundError
from finjan.core.hub import Hub
from finjan.core.profiles import (
    BROTHER,
    GUEST,
    HAKIM,
    Language,
    ProfileRole,
    add_favourite,
    clear_usual,
    get_profile,
    list_profiles,
    remove_favourite,
    set_language,
    set_usual,
    set_xbloom_login,
)
from finjan.core.storage import Base, BrewRow, SyncedRecipeRow, current_revision, migrate
from finjan.core.storage.database import alembic_config
from finjan.core.sync import LocalRecipeNotFoundError, RecipeNotBrewableError
from finjan.core.sync.local import recipe_to_json
from tests.fake_hub import PI, SeededHub, seeded_hub
from tests.test_brew import NOW, USUAL, keep_local_copy

HAKIMS = "acct-hakim"
NOT_BREWABLE = "acct-odd"
BROTHERS = "acct-brother"


def keep_copy(engine: Engine, profile: str, recipe_id: str, *, brewable: bool = True) -> None:
    """A local copy synced for ``profile``: local copies are kept per profile."""
    with Session(engine) as session:
        session.add(
            SyncedRecipeRow(
                profile=profile,
                account_recipe_id=recipe_id,
                name=f"{profile}'s {recipe_id}",
                recipe=recipe_to_json(USUAL),
                brewable=brewable,
                not_brewable_reason=None if brewable else "grind is 12.5",
                in_account=True,
                first_synced_at=NOW,
                last_seen_at=NOW,
                changed_at=NOW,
            )
        )
        session.commit()


@pytest.fixture
def db(engine: Engine) -> Engine:
    """Hakim has a brewable and a not-brewable copy; the brother has one of his own."""
    migrate(engine)
    keep_local_copy(engine, recipe_id=HAKIMS)
    keep_local_copy(engine, recipe_id=NOT_BREWABLE, brewable=False, reason="grind is 12.5")
    keep_copy(engine, BROTHER, BROTHERS)
    return engine


# --- The three profiles ------------------------------------------------------


def test_there_are_three_profiles_in_the_order_the_pi_shows_them(db: Engine) -> None:
    profiles = list_profiles(db)
    assert [(p.id, p.name, p.role) for p in profiles] == [
        (HAKIM, "Hakim", ProfileRole.OWNER),
        (BROTHER, "Brother", ProfileRole.MEMBER),
        (GUEST, "Guest", ProfileRole.GUEST),
    ]


def test_hakim_is_owner_and_admin_and_nobody_else_is(db: Engine) -> None:
    assert [p.id for p in list_profiles(db) if p.is_admin] == [HAKIM]


def test_every_profile_starts_with_nothing_picked(db: Engine) -> None:
    for profile in list_profiles(db):
        assert profile.usual_recipe_id is None
        assert profile.favourite_recipe_ids == ()
        assert profile.language is Language.ENGLISH


def test_only_the_guest_keeps_nothing(db: Engine) -> None:
    assert [p.id for p in list_profiles(db) if not p.keeps_data] == [GUEST]


def test_hakim_keeps_his_stage_1_xbloom_login(db: Engine) -> None:
    assert get_profile(db, HAKIM).xbloom_login == "hakim"
    assert get_profile(db, BROTHER).has_xbloom_account is False
    assert get_profile(db, GUEST).has_xbloom_account is False


def test_an_unknown_profile_has_its_code(db: Engine) -> None:
    with pytest.raises(ProfileNotFoundError) as caught:
        get_profile(db, "cousin")
    assert caught.value.code is ErrorCode.PROFILE_NOT_FOUND
    assert "cousin" in caught.value.message


# --- Per-profile data stays apart ---------------------------------------------


def test_favourites_are_kept_per_profile(db: Engine) -> None:
    add_favourite(db, HAKIM, HAKIMS, clock=lambda: NOW)
    add_favourite(db, BROTHER, BROTHERS, clock=lambda: NOW)
    assert get_profile(db, HAKIM).favourite_recipe_ids == (HAKIMS,)
    assert get_profile(db, BROTHER).favourite_recipe_ids == (BROTHERS,)
    remove_favourite(db, HAKIM, HAKIMS)
    assert get_profile(db, HAKIM).favourite_recipe_ids == ()
    assert get_profile(db, BROTHER).favourite_recipe_ids == (BROTHERS,)


def test_favourites_list_first_marked_first_and_twice_is_harmless(db: Engine) -> None:
    add_favourite(db, HAKIM, NOT_BREWABLE, clock=lambda: NOW)
    add_favourite(db, HAKIM, HAKIMS, clock=lambda: NOW + timedelta(minutes=1))
    profile = add_favourite(db, HAKIM, NOT_BREWABLE, clock=lambda: NOW + timedelta(minutes=2))
    assert profile.favourite_recipe_ids == (NOT_BREWABLE, HAKIMS)


def test_removing_a_recipe_that_isnt_a_favourite_is_harmless(db: Engine) -> None:
    assert remove_favourite(db, HAKIM, HAKIMS).favourite_recipe_ids == ()


def test_a_profile_cant_favourite_another_profiles_recipe(db: Engine) -> None:
    with pytest.raises(LocalRecipeNotFoundError):
        add_favourite(db, BROTHER, HAKIMS)
    assert get_profile(db, BROTHER).favourite_recipe_ids == ()


def test_the_usual_is_kept_per_profile(db: Engine) -> None:
    set_usual(db, HAKIM, HAKIMS)
    set_usual(db, BROTHER, BROTHERS)
    assert get_profile(db, HAKIM).usual_recipe_id == HAKIMS
    assert get_profile(db, BROTHER).usual_recipe_id == BROTHERS
    clear_usual(db, HAKIM)
    assert get_profile(db, HAKIM).usual_recipe_id is None
    assert get_profile(db, BROTHER).usual_recipe_id == BROTHERS


def test_the_usual_must_be_the_profiles_own_recipe(db: Engine) -> None:
    with pytest.raises(LocalRecipeNotFoundError):
        set_usual(db, BROTHER, HAKIMS)
    assert get_profile(db, BROTHER).usual_recipe_id is None


def test_the_usual_must_be_brewable(db: Engine) -> None:
    set_usual(db, HAKIM, HAKIMS)
    with pytest.raises(RecipeNotBrewableError) as caught:
        set_usual(db, HAKIM, NOT_BREWABLE)
    assert caught.value.code is ErrorCode.RECIPE_NOT_BREWABLE
    assert get_profile(db, HAKIM).usual_recipe_id == HAKIMS


def test_the_language_is_kept_per_profile(db: Engine) -> None:
    set_language(db, HAKIM, Language.ARABIC)
    assert get_profile(db, HAKIM).language is Language.ARABIC
    assert get_profile(db, BROTHER).language is Language.ENGLISH


def test_each_profile_can_hold_its_own_xbloom_account_link(db: Engine) -> None:
    set_xbloom_login(db, BROTHER, "brother")
    assert get_profile(db, BROTHER).xbloom_login == "brother"
    assert get_profile(db, HAKIM).xbloom_login == "hakim"
    assert set_xbloom_login(db, BROTHER, None).has_xbloom_account is False


def test_an_xbloom_link_must_be_a_name_the_secrets_file_accepts(db: Engine) -> None:
    with pytest.raises(ValueError, match="isn't a login name"):
        set_xbloom_login(db, BROTHER, "Brother@example")
    assert get_profile(db, BROTHER).xbloom_login is None


# --- The guest keeps nothing (Q-03) --------------------------------------------


@pytest.mark.parametrize(
    "change",
    [
        lambda db: set_usual(db, GUEST, HAKIMS),
        lambda db: clear_usual(db, GUEST),
        lambda db: add_favourite(db, GUEST, HAKIMS),
        lambda db: remove_favourite(db, GUEST, HAKIMS),
        lambda db: set_language(db, GUEST, Language.ARABIC),
        lambda db: set_xbloom_login(db, GUEST, "guest"),
    ],
    ids=["set usual", "clear usual", "favourite", "unfavourite", "language", "xbloom"],
)
def test_the_guest_keeps_nothing(db: Engine, change: object) -> None:
    with pytest.raises(ProfileKeepsNothingError) as caught:
        change(db)  # type: ignore[operator]
    assert caught.value.code is ErrorCode.PROFILE_KEEPS_NOTHING
    guest = get_profile(db, GUEST)
    assert (guest.usual_recipe_id, guest.favourite_recipe_ids) == (None, ())
    assert (guest.language, guest.xbloom_login) == (Language.ENGLISH, None)


@pytest.mark.parametrize(
    "change",
    [
        lambda db: set_usual(db, "cousin", HAKIMS),
        lambda db: clear_usual(db, "cousin"),
        lambda db: add_favourite(db, "cousin", HAKIMS),
        lambda db: remove_favourite(db, "cousin", HAKIMS),
        lambda db: set_language(db, "cousin", Language.ARABIC),
        lambda db: set_xbloom_login(db, "cousin", "cousin"),
    ],
    ids=["set usual", "clear usual", "favourite", "unfavourite", "language", "xbloom"],
)
def test_an_unknown_profile_changes_nothing(db: Engine, change: object) -> None:
    with pytest.raises(ProfileNotFoundError):
        change(db)  # type: ignore[operator]


# --- Every brew record carries its profile --------------------------------------


def test_a_brew_belongs_to_a_profile_that_exists(db: Engine) -> None:
    add_brew(db, GUEST, HAKIMS, NOW)
    with pytest.raises(IntegrityError):
        add_brew(db, "cousin", HAKIMS, NOW)


def test_every_table_with_a_profile_column_points_at_profiles() -> None:
    """A table that keeps something per person ties it to a real profile.

    The sync's and the keys' tables name the profile whose xBloom login and
    surface they came from, and are tied to profiles when the brother's login
    comes (#41). Any new table must point at ``profiles``.
    """
    not_yet = {"synced_recipes", "recipe_sync_runs", "brew_request_keys"}
    for table in Base.metadata.sorted_tables:
        if "profile" not in table.columns or table.name in not_yet:
            continue
        targets = {fk.target_fullname for fk in table.columns["profile"].foreign_keys}
        assert targets == {"profiles.id"}, table.name


@pytest.fixture
def seeded(engine: Engine) -> SeededHub:
    seeded = seeded_hub(engine)
    keep_copy(engine, BROTHER, "r-1")
    return seeded


def test_each_profiles_brews_are_its_own(seeded: SeededHub, engine: Engine) -> None:
    hub = seeded.hub

    async def run() -> None:
        await hub.start_brew("r-1", "hakims-key", source=PI)
        await seeded.studio.wait_until_idle()
        await until_idle(hub)
        await hub.start_brew("r-1", "brothers-key", BROTHER, source=PI)
        await seeded.studio.wait_until_idle()
        await until_idle(hub)

    asyncio.run(run())
    assert [b.profile for b in list_brews(engine)] == [BROTHER, HAKIM]
    assert [b.profile for b in hub.profile_brews(BROTHER)] == [BROTHER]
    assert [b.profile for b in hub.profile_brews(HAKIM)] == [HAKIM]
    assert {b.status for b in hub.brews()} == {BrewStatus.FINISHED}


async def until_idle(hub: Hub) -> None:
    async with asyncio.timeout(5):
        while hub.brew_queue().busy:
            await asyncio.sleep(0.005)


def test_the_guest_keeps_no_history_but_its_brews_are_recorded(
    seeded: SeededHub, engine: Engine
) -> None:
    add_brew(engine, GUEST, "r-1", NOW)
    with pytest.raises(ProfileKeepsNothingError):
        seeded.hub.profile_brews(GUEST)
    assert [b.profile for b in list_brews(engine)] == [GUEST]
    assert seeded.hub.profile_brews(HAKIM) == []


def test_a_brew_for_an_unknown_profile_is_refused_before_it_queues(seeded: SeededHub) -> None:
    async def run() -> None:
        with pytest.raises(ProfileNotFoundError):
            await seeded.hub.start_brew("r-1", "a-key", "cousin", source=PI)

    asyncio.run(run())
    assert seeded.hub.brew_queue().waiting == ()
    assert seeded.hub.brew_queue().running is None


def test_the_hub_sets_and_clears_each_profiles_picks(seeded: SeededHub) -> None:
    hub = seeded.hub
    assert [p.id for p in hub.profiles()] == [HAKIM, BROTHER, GUEST]
    assert hub.set_usual(HAKIM, "r-1", source=PI).usual_recipe_id == "r-1"
    assert hub.profile(BROTHER).usual_recipe_id is None
    assert hub.add_favourite(BROTHER, "r-1", source=PI).favourite_recipe_ids == ("r-1",)
    assert hub.profile(HAKIM).favourite_recipe_ids == ()
    assert hub.remove_favourite(BROTHER, "r-1", source=PI).favourite_recipe_ids == ()
    assert hub.clear_usual(HAKIM, source=PI).usual_recipe_id is None
    assert hub.set_language(BROTHER, Language.ARABIC, source=PI).language is Language.ARABIC


# --- The migration ----------------------------------------------------------


def test_the_migration_keeps_stage_1_brews_as_hakims(engine: Engine) -> None:
    migrate(engine, "0004")
    # Core inserts name only the columns given, so later columns (#16) aren't needed yet.
    with engine.begin() as connection:
        connection.execute(
            insert(BrewRow).values(
                profile=HAKIM, account_recipe_id=HAKIMS, status="finished", requested_at=NOW
            )
        )
    migrate(engine)
    assert [b.profile for b in list_brews(engine)] == [HAKIM]
    with pytest.raises(IntegrityError):
        add_brew(engine, "cousin", HAKIMS, NOW)


def test_the_migration_goes_back_down(engine: Engine) -> None:
    migrate(engine)
    command.downgrade(alembic_config(engine), "0004")
    assert current_revision(engine) == "0004"
    with engine.begin() as connection:  # no profiles to point at any more
        connection.execute(
            insert(BrewRow).values(
                profile="anyone", account_recipe_id=HAKIMS, status="requested", requested_at=NOW
            )
        )
        connection.execute(delete(BrewRow).where(BrewRow.profile == "anyone"))
    migrate(engine)
    assert len(list_profiles(engine)) == 3
