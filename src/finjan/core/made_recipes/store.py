"""Keep the recipes each profile makes in Finjan (#42).

Saving takes a :class:`~finjan.core.recipes.CheckedRecipe` from
``check_before_save``, never a bare recipe, so a recipe outside the machine's
limits can't be saved (NFR-01, decision 0006). The guest keeps nothing of its
own (Q-03), so it can't make or change one.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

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


@dataclass(frozen=True)
class MadeRecipe:
    """One recipe a person made in Finjan."""

    id: int
    profile: str
    """The profile that made it. Only that profile can change it."""
    recipe: Recipe
    made_at: datetime
    changed_at: datetime

    @property
    def name(self) -> str:
        """The recipe's name."""
        return self.recipe.name


def _made(row: MadeRecipeRow) -> MadeRecipe:
    return MadeRecipe(
        id=row.id,
        profile=row.profile,
        recipe=recipe_from_json(row.recipe),
        made_at=row.made_at,
        changed_at=row.changed_at,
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
    require_profile_with_data(engine, profile_id)
    with Session(engine) as session:
        rows = session.scalars(
            select(MadeRecipeRow)
            .where(MadeRecipeRow.profile == profile_id)
            .order_by(MadeRecipeRow.name, MadeRecipeRow.id)
        )
        return [_made(row) for row in rows]


def get_made_recipe(engine: Engine, profile_id: str, recipe_id: int) -> MadeRecipe:
    """One recipe the profile made. Raises :class:`MadeRecipeNotFoundError` for any other."""
    require_profile_with_data(engine, profile_id)
    with Session(engine) as session:
        return _made(_own_row(session, profile_id, recipe_id))


def make_recipe(
    engine: Engine,
    profile_id: str,
    checked: CheckedRecipe,
    *,
    clock: Callable[[], datetime],
) -> MadeRecipe:
    """Save a new recipe for the profile that made it."""
    require_profile_with_data(engine, profile_id)
    recipe = _saved(checked)
    now = clock()
    with Session(engine) as session, session.begin():
        row = MadeRecipeRow(
            profile=profile_id,
            name=recipe.name,
            recipe=recipe_to_json(recipe),
            made_at=now,
            changed_at=now,
        )
        session.add(row)
        session.flush()
        return _made(row)


def change_recipe(
    engine: Engine,
    profile_id: str,
    recipe_id: int,
    checked: CheckedRecipe,
    *,
    clock: Callable[[], datetime],
) -> MadeRecipe:
    """Save a change to one of the profile's own recipes. The change replaces it whole.

    Raises :class:`MadeRecipeNotFoundError` for a recipe the profile didn't make.
    """
    require_profile_with_data(engine, profile_id)
    recipe = _saved(checked)
    with Session(engine) as session, session.begin():
        row = _own_row(session, profile_id, recipe_id)
        row.name = recipe.name
        row.recipe = recipe_to_json(recipe)
        row.changed_at = clock()
        session.flush()
        return _made(row)
