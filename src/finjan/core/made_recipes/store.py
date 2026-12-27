"""Keep the recipes each profile makes in Finjan (#42).

Saving takes a :class:`~finjan.core.recipes.CheckedRecipe` from
``check_before_save``, never a bare recipe, so a recipe outside the machine's
limits can't be saved (NFR-01, decision 0006). The guest keeps nothing of its
own (Q-03), so it can't make or change one.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from finjan.core.errors import CoreError, ErrorCode
from finjan.core.profiles import require_profile_with_data
from finjan.core.recipes import CheckedRecipe, CheckPoint, Recipe
from finjan.core.storage import MadeRecipeRow
from finjan.core.sync.local import recipe_from_json, recipe_to_json


class MadeRecipeNotFoundError(CoreError, LookupError):
    """The profile has no recipe made in Finjan with that id.

    A recipe another profile made reads as not found too: it isn't this profile's.
    """

    code = ErrorCode.RECIPE_NOT_FOUND

    def __init__(self, profile_id: str, recipe_id: int) -> None:
        self.profile_id = profile_id
        self.recipe_id = recipe_id
        super().__init__(f"{profile_id} has no recipe {recipe_id} made in Finjan.")


class XBloomState(StrEnum):
    """How a recipe made in Finjan stands in its maker's xBloom account (#44)."""

    WRITTEN = "written"
    """The newest save is in the account, so it shows in the maker's xBloom app."""
    WAITING = "waiting"
    """The newest save goes to the account at the profile's next sync."""
    FAILED = "failed"
    """Writing the newest save failed. It stays in Finjan and is tried again at the next sync."""
    NO_ACCOUNT = "no_account"
    """The profile has no xBloom account linked, so there is nowhere to write it yet."""


@dataclass(frozen=True)
class XBloomCopy:
    """Where a recipe made in Finjan is in its maker's xBloom account (#44)."""

    state: XBloomState
    account_recipe_id: str | None = None
    """The recipe's id in the account, once it has been written there."""
    written_at: datetime | None = None
    """When the last write worked."""
    error: str | None = None
    """Why the newest save couldn't be written, when ``state`` is ``FAILED``."""
    failed_at: datetime | None = None


def _xbloom_copy(row: MadeRecipeRow, *, linked: bool) -> XBloomCopy:
    if row.xbloom_written_save == row.saves:
        state = XBloomState.WRITTEN
    elif not linked:
        state = XBloomState.NO_ACCOUNT
    elif row.xbloom_write_error is not None:
        state = XBloomState.FAILED
    else:
        state = XBloomState.WAITING
    failed = state is XBloomState.FAILED
    return XBloomCopy(
        state=state,
        account_recipe_id=row.xbloom_recipe_id,
        written_at=row.xbloom_written_at,
        error=row.xbloom_write_error if failed else None,
        failed_at=row.xbloom_write_failed_at if failed else None,
    )


@dataclass(frozen=True)
class MadeRecipe:
    """One recipe a person made in Finjan."""

    id: int
    profile: str
    """The profile that made it. Only that profile can change it."""
    recipe: Recipe
    made_at: datetime
    changed_at: datetime
    xbloom: XBloomCopy = XBloomCopy(XBloomState.WAITING)
    """How it stands in the maker's xBloom account (#44)."""

    @property
    def name(self) -> str:
        """The recipe's name."""
        return self.recipe.name


def _made(row: MadeRecipeRow, *, linked: bool) -> MadeRecipe:
    return MadeRecipe(
        id=row.id,
        profile=row.profile,
        recipe=recipe_from_json(row.recipe),
        made_at=row.made_at,
        changed_at=row.changed_at,
        xbloom=_xbloom_copy(row, linked=linked),
    )


def _saved(checked: CheckedRecipe) -> Recipe:
    if checked.checkpoint is not CheckPoint.SAVE:
        msg = "a recipe is saved only after check_before_save"
        raise ValueError(msg)
    return checked.recipe


def _own_row(session: Session, profile_id: str, recipe_id: int) -> MadeRecipeRow:
    row = session.get(MadeRecipeRow, recipe_id)
    if row is None or row.profile != profile_id:
        raise MadeRecipeNotFoundError(profile_id, recipe_id)
    return row


def list_made_recipes(engine: Engine, profile_id: str) -> list[MadeRecipe]:
    """Every recipe the profile made in Finjan, by name.

    Raises the profile's errors: not found, or the guest, which keeps none.
    """
    linked = require_profile_with_data(engine, profile_id).has_xbloom_account
    with Session(engine) as session:
        rows = session.scalars(
            select(MadeRecipeRow)
            .where(MadeRecipeRow.profile == profile_id)
            .order_by(MadeRecipeRow.name, MadeRecipeRow.id)
        )
        return [_made(row, linked=linked) for row in rows]


def get_made_recipe(engine: Engine, profile_id: str, recipe_id: int) -> MadeRecipe:
    """One recipe the profile made. Raises :class:`MadeRecipeNotFoundError` for any other."""
    linked = require_profile_with_data(engine, profile_id).has_xbloom_account
    with Session(engine) as session:
        return _made(_own_row(session, profile_id, recipe_id), linked=linked)


def make_recipe(
    engine: Engine,
    profile_id: str,
    checked: CheckedRecipe,
    *,
    clock: Callable[[], datetime],
) -> MadeRecipe:
    """Save a new recipe for the profile that made it. It waits to be written to xBloom."""
    linked = require_profile_with_data(engine, profile_id).has_xbloom_account
    recipe = _saved(checked)
    now = clock()
    with Session(engine) as session, session.begin():
        row = MadeRecipeRow(
            profile=profile_id,
            name=recipe.name,
            recipe=recipe_to_json(recipe),
            made_at=now,
            changed_at=now,
            saves=1,
        )
        session.add(row)
        session.flush()
        return _made(row, linked=linked)


def change_recipe(
    engine: Engine,
    profile_id: str,
    recipe_id: int,
    checked: CheckedRecipe,
    *,
    clock: Callable[[], datetime],
) -> MadeRecipe:
    """Save a change to one of the profile's own recipes. The change replaces it whole.

    The new save waits to be written to xBloom, and the last write's failure,
    which was about the save before, is cleared.

    Raises :class:`MadeRecipeNotFoundError` for a recipe the profile didn't make.
    """
    linked = require_profile_with_data(engine, profile_id).has_xbloom_account
    recipe = _saved(checked)
    with Session(engine) as session, session.begin():
        row = _own_row(session, profile_id, recipe_id)
        row.name = recipe.name
        row.recipe = recipe_to_json(recipe)
        row.changed_at = clock()
        row.saves += 1
        row.xbloom_write_error = None
        row.xbloom_write_failed_at = None
        session.flush()
        return _made(row, linked=linked)
