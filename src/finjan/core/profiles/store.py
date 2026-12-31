"""Read and change profiles in the local database.

Each change checks the profile exists and keeps data, then acts on that
profile's rows only, so one person's favourites, usual and language never
touch another's.
"""

import re
from collections.abc import Callable
from datetime import UTC, datetime

from sqlalchemy import Engine, delete, func, select
from sqlalchemy.orm import Session

from finjan.core.errors import ProfileKeepsNothingError, ProfileNotFoundError
from finjan.core.profiles.model import Language, Profile, ProfileRole
from finjan.core.storage import ProfileFavouriteRow, ProfileRow, RecipeSyncRunRow
from finjan.core.sync.local import RecipeNotBrewableError, get_local_recipe

PROFILE_NAME_LENGTH = 64
"""The longest name a profile can show, as ``profiles.name`` holds."""

XBLOOM_LOGIN_NAME = re.compile(r"^[a-z][a-z0-9-]{0,31}$")
"""A login's name in the secrets file, as the secrets loader accepts it."""


def _now() -> datetime:
    return datetime.now(UTC)


def _favourites(session: Session, profile_id: str) -> tuple[str, ...]:
    return tuple(
        session.scalars(
            select(ProfileFavouriteRow.account_recipe_id)
            .where(ProfileFavouriteRow.profile == profile_id)
            .order_by(ProfileFavouriteRow.marked_at, ProfileFavouriteRow.id)
        )
    )


def _profile(session: Session, row: ProfileRow) -> Profile:
    return Profile(
        id=row.id,
        name=row.name,
        role=ProfileRole(row.role),
        language=Language(row.language),
        usual_recipe_id=row.usual_recipe_id,
        favourite_recipe_ids=_favourites(session, row.id),
        xbloom_login=row.xbloom_login,
        owner_named=row.owner_named,
        xbloom_sync_after_id=row.xbloom_sync_after_id,
        caffeine_cut_off_hour=row.caffeine_cut_off_hour,
        rinse_ml=row.rinse_ml,
    )


def _row(session: Session, profile_id: str) -> ProfileRow:
    row = session.get(ProfileRow, profile_id)
    if row is None:
        raise ProfileNotFoundError(profile_id)
    return row


def _row_that_keeps_data(session: Session, profile_id: str) -> ProfileRow:
    row = _row(session, profile_id)
    if row.role == ProfileRole.GUEST.value:
        raise ProfileKeepsNothingError(row.name)
    return row


def list_profiles(engine: Engine) -> list[Profile]:
    """Every profile, in the order the Pi shows them: Hakim, his brother, the guest."""
    with Session(engine) as session:
        rows = session.scalars(select(ProfileRow).order_by(ProfileRow.position, ProfileRow.id))
        return [_profile(session, row) for row in rows]


def get_profile(engine: Engine, profile_id: str) -> Profile:
    """One profile. Raises :class:`~finjan.core.errors.ProfileNotFoundError`."""
    with Session(engine) as session:
        return _profile(session, _row(session, profile_id))


def require_profile(engine: Engine, profile_id: str) -> Profile:
    """The profile, or :class:`~finjan.core.errors.ProfileNotFoundError`.

    For any action that writes a row under a profile, such as a brew, so an
    unknown id fails with a plain error rather than at the database.
    """
    return get_profile(engine, profile_id)


def require_profile_with_data(engine: Engine, profile_id: str) -> Profile:
    """The profile, if it keeps data of its own.

    Raises :class:`~finjan.core.errors.ProfileNotFoundError` or, for the
    guest, :class:`~finjan.core.errors.ProfileKeepsNothingError`.
    """
    with Session(engine) as session:
        return _profile(session, _row_that_keeps_data(session, profile_id))


def set_usual(engine: Engine, profile_id: str, account_recipe_id: str) -> Profile:
    """Make one of the profile's own synced recipes its usual.

    The recipe must be a local copy synced for this profile, and brewable, so
    "brew my usual" can brew it.

    Raises:
        ProfileNotFoundError: No such profile.
        ProfileKeepsNothingError: The guest.
        LocalRecipeNotFoundError: The profile has no local copy of that recipe.
        RecipeNotBrewableError: The copy failed the limits check when it was synced.
    """
    with Session(engine) as session:
        row = _row_that_keeps_data(session, profile_id)
        local = get_local_recipe(engine, account_recipe_id, profile_id)
        if not local.brewable:
            raise RecipeNotBrewableError(local.name, local.not_brewable_reason or "")
        row.usual_recipe_id = account_recipe_id
        session.commit()
        return _profile(session, row)


def clear_usual(engine: Engine, profile_id: str) -> Profile:
    """Leave the profile with no usual. Harmless when it has none."""
    with Session(engine) as session:
        row = _row_that_keeps_data(session, profile_id)
        row.usual_recipe_id = None
        session.commit()
        return _profile(session, row)


def add_favourite(
    engine: Engine,
    profile_id: str,
    account_recipe_id: str,
    clock: Callable[[], datetime] = _now,
) -> Profile:
    """Mark one of the profile's own synced recipes as a favourite.

    Marking a favourite twice is harmless. A recipe that isn't brewable may be
    a favourite: the mark is the person's, and the sync may fix the recipe.

    Raises:
        ProfileNotFoundError: No such profile.
        ProfileKeepsNothingError: The guest.
        LocalRecipeNotFoundError: The profile has no local copy of that recipe.
    """
    with Session(engine) as session:
        row = _row_that_keeps_data(session, profile_id)
        get_local_recipe(engine, account_recipe_id, profile_id)
        found = session.scalars(
            select(ProfileFavouriteRow).where(
                ProfileFavouriteRow.profile == profile_id,
                ProfileFavouriteRow.account_recipe_id == account_recipe_id,
            )
        ).one_or_none()
        if found is None:
            session.add(
                ProfileFavouriteRow(
                    profile=profile_id, account_recipe_id=account_recipe_id, marked_at=clock()
                )
            )
            session.commit()
        return _profile(session, row)


def remove_favourite(engine: Engine, profile_id: str, account_recipe_id: str) -> Profile:
    """Take a recipe off the profile's favourites. Harmless when it isn't one."""
    with Session(engine) as session:
        row = _row_that_keeps_data(session, profile_id)
        session.execute(
            delete(ProfileFavouriteRow).where(
                ProfileFavouriteRow.profile == profile_id,
                ProfileFavouriteRow.account_recipe_id == account_recipe_id,
            )
        )
        session.commit()
        return _profile(session, row)


def set_language(engine: Engine, profile_id: str, language: Language) -> Profile:
    """Set the language the profile's screens and messages use (NFR-16)."""
    with Session(engine) as session:
        row = _row_that_keeps_data(session, profile_id)
        row.language = Language(language).value
        session.commit()
        return _profile(session, row)


def set_caffeine_cut_off(engine: Engine, profile_id: str, hour: int | None) -> Profile:
    """Set the hour at home after which Finjan suggests decaf (#78), or None for never."""
    with Session(engine) as session:
        row = _row_that_keeps_data(session, profile_id)
        row.caffeine_cut_off_hour = hour
        session.commit()
        return _profile(session, row)


def set_rinse(engine: Engine, profile_id: str, ml: int | None) -> Profile:
    """Offer a filter rinse with this much water before each brew (#160), or None for no rinse."""
    with Session(engine) as session:
        row = _row_that_keeps_data(session, profile_id)
        row.rinse_ml = ml
        session.commit()
        return _profile(session, row)


def set_xbloom_login(
    engine: Engine, profile_id: str, login_name: str | None, *, replaced: bool = False
) -> Profile:
    """Link the profile to its own xBloom account, by the login's name in the secrets file.

    Only the name of the ``[xbloom.<name>]`` table is kept; the login itself
    stays in the Pi-only secrets file (NFR-10). ``None`` unlinks it. The
    brother's login is added this way in stage 2 (#41).

    Raises:
        ProfileNotFoundError: No such profile.
        ProfileKeepsNothingError: The guest, who has no xBloom account.
        ValueError: The name isn't one the secrets file accepts.
    """
    if login_name is not None and not XBLOOM_LOGIN_NAME.match(login_name):
        msg = (
            f"{login_name!r} isn't a login name the secrets file accepts. Use lowercase "
            "letters, digits and hyphens, starting with a letter."
        )
        raise ValueError(msg)
    with Session(engine) as session:
        row = _row_that_keeps_data(session, profile_id)
        if login_name is not None:
            other = session.scalars(
                select(ProfileRow).where(
                    ProfileRow.xbloom_login == login_name, ProfileRow.id != profile_id
                )
            ).one_or_none()
            if other is not None:
                # One account syncing into two lists would mix two people's recipes.
                msg = f"The xBloom login {login_name!r} is already linked to {other.name}."
                raise ValueError(msg)
        if replaced or row.xbloom_login != login_name:
            row.xbloom_sync_after_id = session.scalar(
                select(func.max(RecipeSyncRunRow.id)).where(RecipeSyncRunRow.profile == profile_id)
            )
        row.xbloom_login = login_name
        linked = _profile(session, row)
        session.commit()
        return linked


def linked_xbloom_logins(engine: Engine) -> dict[str, str]:
    """Each profile that has its own xBloom account, and the name of its login.

    In the order the Pi lists the profiles. The guest never has one.
    """
    with Session(engine) as session:
        rows = session.scalars(
            select(ProfileRow)
            .where(ProfileRow.xbloom_login.is_not(None))
            .order_by(ProfileRow.position, ProfileRow.id)
        )
        return {row.id: row.xbloom_login for row in rows if row.xbloom_login is not None}


def rename_profile(
    engine: Engine, profile_id: str, name: str, *, by_owner: bool = False
) -> Profile:
    """Change the name a person taps on the Pi. Surrounding spaces are dropped.

    Raises:
        ProfileNotFoundError: No such profile.
        ValueError: The name is empty or longer than 64 characters.
    """
    name = name.strip()
    if not name or len(name) > PROFILE_NAME_LENGTH:
        msg = f"A profile's name must be 1 to {PROFILE_NAME_LENGTH} characters."
        raise ValueError(msg)
    with Session(engine) as session:
        row = _row(session, profile_id)
        row.name = name
        if by_owner:
            row.owner_named = True
        session.commit()
        return _profile(session, row)
