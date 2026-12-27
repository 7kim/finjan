"""Read a shared recipe for its preview, without saving anything (#45)."""

from dataclasses import dataclass, replace

from finjan.core.errors import (
    SharedRecipeNotFoundError,
    ShareLinkInvalidError,
    XBloomUnavailableError,
)
from finjan.core.recipes import LimitViolation, Recipe, check_recipe
from finjan.core.sync.convert import recipe_from_account
from finjan.driver.shared import (
    BadShareLinkError,
    NoSharedRecipeError,
    SharedRecipes,
    ShareLinkUnavailableError,
    share_id_from_text,
)

SHARED_NAME = "Shared recipe"
"""The name a shared recipe gets when xBloom gives it none."""
NAME_LENGTH = 200
"""The longest name a recipe made in Finjan takes (decision 0033)."""


@dataclass(frozen=True)
class SharedRecipePreview:
    """A shared recipe as it would be added. Nothing is saved yet."""

    share_id: str
    """The recipe's id in its share link."""
    recipe: Recipe
    violations: tuple[LimitViolation, ...]
    """Each setting outside the machine's limits. Saving refuses the recipe while any is."""
    unreadable: tuple[str, ...]
    """What Finjan couldn't read in xBloom's copy. Saving refuses the recipe while any is."""

    @property
    def can_save(self) -> bool:
        """True when saving would add the recipe as it is."""
        return not self.violations and not self.unreadable


def _named(recipe: Recipe) -> Recipe:
    name = recipe.name.strip()[:NAME_LENGTH].strip()
    if name and name == recipe.name:
        return recipe
    return replace(recipe, name=name or SHARED_NAME)


def share_id(text: str) -> str:
    """The share id in what a person pasted or a QR code held.

    Raises :class:`~finjan.core.errors.ShareLinkInvalidError` when there is none.
    """
    try:
        return share_id_from_text(text)
    except BadShareLinkError as err:
        raise ShareLinkInvalidError(str(err)) from None


async def read_shared_recipe(source: SharedRecipes | None, text: str) -> SharedRecipePreview:
    """The recipe a share link names, checked against the limits but not saved.

    Raises :class:`~finjan.core.errors.ShareLinkInvalidError`,
    :class:`~finjan.core.errors.SharedRecipeNotFoundError` or
    :class:`~finjan.core.errors.XBloomUnavailableError`. ``source`` is None on a
    hub that can't reach xBloom, which reads as xBloom being unavailable.
    """
    found = share_id(text)
    if source is None:
        raise XBloomUnavailableError("This hub isn't set up to read xBloom share links.")
    try:
        shared = await source.fetch_shared(found)
    except NoSharedRecipeError as err:
        raise SharedRecipeNotFoundError(str(err)) from None
    except ShareLinkUnavailableError as err:
        raise XBloomUnavailableError(str(err)) from None
    recipe = _named(recipe_from_account(shared))
    return SharedRecipePreview(
        share_id=found,
        recipe=recipe,
        violations=check_recipe(recipe),
        unreadable=shared.problems,
    )
