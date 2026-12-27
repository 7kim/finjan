"""Read and change the guest menu (FR-06, #38).

The menu is a short list of the owner's own synced recipes. A guest brew of a
recipe on it brews the owner's local copy, while the brew itself belongs to the
guest, so it counts in nobody's history (Q-03, decision 0017).
"""

from collections.abc import Callable
from datetime import UTC, datetime

from sqlalchemy import Engine, delete, func, select
from sqlalchemy.orm import Session

from finjan.core.errors import GuestMenuFullError, OwnerOnlyError
from finjan.core.profiles.model import GUEST, ProfileRole
from finjan.core.profiles.store import require_profile
from finjan.core.storage import GuestMenuRow
from finjan.core.sync.local import LocalRecipe, RecipeNotBrewableError, get_local_recipe

GUEST_MENU_SIZE = 6
"""The most recipes the guest menu holds, so it stays a short menu (FR-06)."""


def _now() -> datetime:
    return datetime.now(UTC)


def _require_owner(engine: Engine, profile_id: str) -> None:
    if require_profile(engine, profile_id).role is not ProfileRole.OWNER:
        raise OwnerOnlyError


def guest_menu(engine: Engine) -> list[LocalRecipe]:
    """The recipes on the guest menu, in the order they were added, brewable or not.

    Each is the owner's own local copy, as the last sync left it. A recipe whose
    copy is gone is left out: there is nothing to brew.
    """
    with Session(engine) as session:
        rows = list(
            session.scalars(select(GuestMenuRow).order_by(GuestMenuRow.added_at, GuestMenuRow.id))
        )
    found: list[LocalRecipe] = []
    for row in rows:
        try:
            found.append(get_local_recipe(engine, row.account_recipe_id, row.recipe_profile))
        except LookupError:
            continue
    return found


def add_to_guest_menu(
    engine: Engine,
    owner_id: str,
    account_recipe_id: str,
    clock: Callable[[], datetime] = _now,
) -> list[LocalRecipe]:
    """Put one of the owner's own brewable synced recipes on the guest menu.

    Adding a recipe that is already on it is harmless. Returns the menu as it
    now stands.

    Raises:
        ProfileNotFoundError: No such profile.
        OwnerOnlyError: The profile isn't the owner.
        LocalRecipeNotFoundError: The owner has no local copy of that recipe.
        RecipeNotBrewableError: The copy failed the limits check when it was synced.
        GuestMenuFullError: The menu already holds :data:`GUEST_MENU_SIZE` recipes.
    """
    _require_owner(engine, owner_id)
    local = get_local_recipe(engine, account_recipe_id, owner_id)
    if not local.brewable:
        raise RecipeNotBrewableError(local.name, local.not_brewable_reason or "")
    with Session(engine) as session:
        found = session.scalars(
            select(GuestMenuRow).where(
                GuestMenuRow.recipe_profile == owner_id,
                GuestMenuRow.account_recipe_id == account_recipe_id,
            )
        ).one_or_none()
        if found is None:
            count = session.scalar(select(func.count()).select_from(GuestMenuRow)) or 0
            if count >= GUEST_MENU_SIZE:
                raise GuestMenuFullError(GUEST_MENU_SIZE)
            session.add(
                GuestMenuRow(
                    recipe_profile=owner_id,
                    account_recipe_id=account_recipe_id,
                    added_at=clock(),
                )
            )
            session.commit()
    return guest_menu(engine)


def remove_from_guest_menu(
    engine: Engine, owner_id: str, account_recipe_id: str
) -> list[LocalRecipe]:
    """Take a recipe off the guest menu. Harmless when it isn't on it.

    Raises :class:`~finjan.core.errors.ProfileNotFoundError` or
    :class:`~finjan.core.errors.OwnerOnlyError`.
    """
    _require_owner(engine, owner_id)
    with Session(engine) as session:
        session.execute(
            delete(GuestMenuRow).where(
                GuestMenuRow.recipe_profile == owner_id,
                GuestMenuRow.account_recipe_id == account_recipe_id,
            )
        )
        session.commit()
    return guest_menu(engine)


def _menu_profile(engine: Engine, account_recipe_id: str) -> str | None:
    with Session(engine) as session:
        return session.scalars(
            select(GuestMenuRow.recipe_profile)
            .where(GuestMenuRow.account_recipe_id == account_recipe_id)
            .order_by(GuestMenuRow.added_at, GuestMenuRow.id)
            .limit(1)
        ).one_or_none()


def is_on_guest_menu(engine: Engine, account_recipe_id: str) -> bool:
    """True when the recipe is on the guest menu now."""
    return _menu_profile(engine, account_recipe_id) is not None


def brewing_profile_for(engine: Engine, profile: str, account_recipe_id: str) -> str:
    """Whose local copy a brew for ``profile`` brews.

    A person's own, always. For the guest, the owner's copy of a recipe on the
    guest menu. A guest brew of a recipe that isn't on it looks for the guest's
    own copy, which never exists, so it fails as a recipe with no local copy.
    """
    if profile != GUEST:
        return profile
    return _menu_profile(engine, account_recipe_id) or profile
