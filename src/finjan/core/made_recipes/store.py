"""Keep the recipes each profile makes in Finjan (#42), and every version of each (#43).

Every save, made, changed or restored, adds a version with the next number,
who saved it and from where, and the recipe row holds the newest. A version is
never changed or removed (FR-16).

Saving takes a :class:`~finjan.core.recipes.CheckedRecipe` from
``check_before_save``, never a bare recipe, so a recipe outside the machine's
limits can't be saved (NFR-01, decision 0006). The guest keeps nothing of its
own (Q-03), so it can't make or change one.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from finjan.core.activity import ActivitySource, AiName, Surface
from finjan.core.errors import CoreError, ErrorCode
from finjan.core.profiles import require_profile_with_data
from finjan.core.recipes import CheckedRecipe, CheckPoint, Recipe
from finjan.core.storage import MadeRecipeRow, MadeRecipeVersionRow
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


class MadeRecipeVersionNotFoundError(CoreError, LookupError):
    """The recipe has no version with that number (#43)."""

    code = ErrorCode.RECIPE_VERSION_NOT_FOUND

    def __init__(self, recipe_id: int, number: int) -> None:
        self.recipe_id = recipe_id
        self.number = number
        super().__init__(f"Recipe {recipe_id} has no version {number}.")


@dataclass(frozen=True)
class MadeRecipe:
    """One recipe a person made in Finjan."""

    id: int
    profile: str
    """The profile that made it. Only that profile can change it."""
    recipe: Recipe
    made_at: datetime
    changed_at: datetime
    version: int = 1
    """The number of the newest version, which is what ``recipe`` holds (#43)."""

    @property
    def name(self) -> str:
        """The recipe's name."""
        return self.recipe.name


@dataclass(frozen=True)
class MadeRecipeVersion:
    """One saved version of a recipe made in Finjan (#43, FR-16)."""

    recipe_id: int
    number: int
    """1 for the recipe as it was made, then one more for each save."""
    recipe: Recipe
    saved_at: datetime
    saved_by: str
    """The profile that saved it."""
    surface: Surface | None
    """Where it was saved from. None for a recipe made before versions were kept."""
    ai: AiName | None
    restored_from: int | None
    """The earlier version this one restored, or None when it was made or changed."""

    @property
    def name(self) -> str:
        """The recipe's name in this version."""
        return self.recipe.name


def _made(row: MadeRecipeRow) -> MadeRecipe:
    return MadeRecipe(
        id=row.id,
        profile=row.profile,
        recipe=recipe_from_json(row.recipe),
        made_at=row.made_at,
        changed_at=row.changed_at,
        version=row.version,
    )


def _version(row: MadeRecipeVersionRow) -> MadeRecipeVersion:
    return MadeRecipeVersion(
        recipe_id=row.recipe_id,
        number=row.number,
        recipe=recipe_from_json(row.recipe),
        saved_at=row.saved_at,
        saved_by=row.saved_by,
        surface=None if row.surface is None else Surface(row.surface),
        ai=None if row.ai is None else AiName(row.ai),
        restored_from=row.restored_from,
    )


def _add_version(
    session: Session,
    row: MadeRecipeRow,
    *,
    source: ActivitySource,
    restored_from: int | None = None,
) -> None:
    """Keep what ``row`` now holds as its next version, saved by its own profile."""
    newest = session.scalar(
        select(func.max(MadeRecipeVersionRow.number)).where(
            MadeRecipeVersionRow.recipe_id == row.id
        )
    )
    row.version = (newest or 0) + 1
    session.add(
        MadeRecipeVersionRow(
            recipe_id=row.id,
            number=row.version,
            name=row.name,
            recipe=row.recipe,
            saved_at=row.changed_at,
            saved_by=row.profile,
            surface=source.surface.value,
            ai=None if source.ai is None else source.ai.value,
            restored_from=restored_from,
        )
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
    source: ActivitySource,
    clock: Callable[[], datetime],
) -> MadeRecipe:
    """Save a new recipe for the profile that made it, as its version 1."""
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
        _add_version(session, row, source=source)
        session.flush()
        return _made(row)


def change_recipe(  # noqa: PLR0913 - which recipe, the change, then who and when
    engine: Engine,
    profile_id: str,
    recipe_id: int,
    checked: CheckedRecipe,
    *,
    source: ActivitySource,
    clock: Callable[[], datetime],
) -> MadeRecipe:
    """Save a change to one of the profile's own recipes, as its next version.

    The change replaces the recipe whole; the earlier versions stay (#43).
    Raises :class:`MadeRecipeNotFoundError` for a recipe the profile didn't make.
    """
    require_profile_with_data(engine, profile_id)
    recipe = _saved(checked)
    with Session(engine) as session, session.begin():
        row = _own_row(session, profile_id, recipe_id)
        row.name = recipe.name
        row.recipe = recipe_to_json(recipe)
        row.changed_at = clock()
        _add_version(session, row, source=source)
        session.flush()
        return _made(row)


def list_versions(engine: Engine, profile_id: str, recipe_id: int) -> list[MadeRecipeVersion]:
    """Every version of one of the profile's own recipes, newest first (#43).

    Raises :class:`MadeRecipeNotFoundError` for a recipe the profile didn't make.
    """
    require_profile_with_data(engine, profile_id)
    with Session(engine) as session:
        _own_row(session, profile_id, recipe_id)
        rows = session.scalars(
            select(MadeRecipeVersionRow)
            .where(MadeRecipeVersionRow.recipe_id == recipe_id)
            .order_by(MadeRecipeVersionRow.number.desc())
        )
        return [_version(row) for row in rows]


def _own_version(
    session: Session, profile_id: str, recipe_id: int, number: int
) -> MadeRecipeVersionRow:
    _own_row(session, profile_id, recipe_id)
    row = session.scalar(
        select(MadeRecipeVersionRow).where(
            MadeRecipeVersionRow.recipe_id == recipe_id,
            MadeRecipeVersionRow.number == number,
        )
    )
    if row is None:
        raise MadeRecipeVersionNotFoundError(recipe_id, number)
    return row


def get_version(engine: Engine, profile_id: str, recipe_id: int, number: int) -> MadeRecipeVersion:
    """One version of one of the profile's own recipes.

    Raises :class:`MadeRecipeNotFoundError` for a recipe the profile didn't make,
    then :class:`MadeRecipeVersionNotFoundError` for a number it doesn't have.
    """
    require_profile_with_data(engine, profile_id)
    with Session(engine) as session:
        return _version(_own_version(session, profile_id, recipe_id, number))


def restore_version(  # noqa: PLR0913 - which version, the checked recipe, who and when
    engine: Engine,
    profile_id: str,
    recipe_id: int,
    number: int,
    checked: CheckedRecipe,
    *,
    source: ActivitySource,
    clock: Callable[[], datetime],
) -> MadeRecipe:
    """Make an earlier version the newest again, as a new version that names it.

    ``checked`` is that version's recipe after ``check_before_save``, so a
    version from before a change to the limits can't come back outside them.
    Every version stays, the restored one and those after it too.
    """
    require_profile_with_data(engine, profile_id)
    recipe = _saved(checked)
    with Session(engine) as session, session.begin():
        _own_version(session, profile_id, recipe_id, number)
        row = _own_row(session, profile_id, recipe_id)
        row.name = recipe.name
        row.recipe = recipe_to_json(recipe)
        row.changed_at = clock()
        _add_version(session, row, source=source, restored_from=number)
        session.flush()
        return _made(row)
