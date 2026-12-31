"""A starting recipe for a bag of beans, from its origin, its roast and past ratings (#94, FR-21).

A plain function of what Finjan already knows, so it needs no AI. It only suggests: nothing
is saved until the person saves it. See ``docs/decisions/0073-starting-recipe.md``.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass, replace

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from finjan.core.beans import TAKES_BEANS, BeanBag, Roast
from finjan.core.brewing import BrewStatus
from finjan.core.recipes import (
    NO_GRINDING,
    DripperType,
    Pour,
    PourPattern,
    Recipe,
    check_recipe,
    machine_limits,
)
from finjan.core.storage import BeanBagRow, BeanDrawRow, BrewRow, CupRatingRow
from finjan.core.sync.local import recipe_from_json

GOOD = 4
"""A cup rated this or better is worth starting from."""

# ponytail: general brewing practice, not measured on Hakim's machine. Dial-in mode corrects
# it for each bean; tune the numbers here once a few beans have been dialled in.
GRIND = {Roast.LIGHT: 56, Roast.MEDIUM: 60, Roast.DARK: 64}
DEGREES = {Roast.LIGHT: 94, Roast.MEDIUM: 92, Roast.DARK: 88}
DOSE_G = 15
BLOOM_ML = 45
RATIO = 16
RATIO_OF = {
    # More water for the bright, floral coffees of East Africa.
    "ethiopia": 17,
    "kenya": 17,
    "rwanda": 17,
    "burundi": 17,
    # Less for heavy, low-acid ones.
    "brazil": 15,
    "indonesia": 15,
    "india": 15,
    "vietnam": 15,
}
# The words that name each country, as people type them. Arabic ones have a plain alef.
PLACES = {
    "ethiopia": ("ethiopia", "yirgacheffe", "sidam", "guji", "harrar", "اثيوبيا", "حبشي"),
    "kenya": ("kenya", "nyeri", "كينيا"),
    "rwanda": ("rwanda", "رواندا"),
    "burundi": ("burundi", "بوروندي"),
    "tanzania": ("tanzania", "تنزانيا"),
    "uganda": ("uganda", "اوغندا"),
    "yemen": ("yemen", "haraz", "اليمن", "يمني", "حراز"),
    "brazil": ("brazil", "brasil", "cerrado", "برازيل"),
    "colombia": ("colombia", "huila", "كولومبيا"),
    "peru": ("peru", "بيرو"),
    "bolivia": ("bolivia", "بوليفيا"),
    "ecuador": ("ecuador", "اكوادور"),
    "panama": ("panama", "boquete", "بنما"),
    "costa rica": ("costa rica", "كوستاريكا"),
    "guatemala": ("guatemala", "antigua", "غواتيمالا", "جواتيمالا"),
    "honduras": ("honduras", "هندوراس"),
    "el salvador": ("salvador", "سلفادور"),
    "nicaragua": ("nicaragua", "نيكاراغوا"),
    "mexico": ("mexico", "المكسيك"),
    "indonesia": ("indonesia", "sumatra", "sulawesi", "اندونيسيا", "سومطرة"),
    "india": ("india", "الهند"),
    "vietnam": ("vietnam", "فيتنام"),
}
_PLAIN = str.maketrans("أإآ", "ااا")  # noqa: RUF001 - these are Arabic alefs


@dataclass(frozen=True)
class RatedCup:
    """A cup this person liked, and the bag it was brewed from."""

    recipe: Recipe
    score: int
    bean: str
    country: str | None
    roast: Roast | None
    decaf: bool


@dataclass(frozen=True)
class FirstRecipe:
    """A recipe to start a bag with, named after its beans, and why."""

    recipe: Recipe
    for_origin: bool
    """True when the water was chosen for where the beans are from."""
    cup: RatedCup | None
    """The person's own cup it starts from. None when it is Finjan's own starting point."""
    changed_for_roast: bool
    """True when that cup's grind and heat were moved, for beans of another roast."""


def country_of(*words: str | None) -> str | None:
    """The one country the words name, or None for none, or for a blend of several."""
    said = " ".join(word for word in words if word).casefold().translate(_PLAIN)
    named = [country for country, places in PLACES.items() if any(p in said for p in places)]
    return named[0] if len(named) == 1 else None


def liked_cups(engine: Engine, profile: str) -> list[RatedCup]:
    """The person's own cups of ground beans rated ``GOOD`` or better, oldest first."""
    query = (
        select(BrewRow.recipe, CupRatingRow.score, BeanBagRow)
        .join(CupRatingRow, CupRatingRow.brew_id == BrewRow.id)
        .join(BeanDrawRow, BeanDrawRow.brew_id == BrewRow.id)
        .join(BeanBagRow, BeanBagRow.id == BeanDrawRow.bag_id)
        .where(
            BrewRow.profile == profile,
            BrewRow.status == BrewStatus.FINISHED,
            BrewRow.recipe.is_not(None),
            CupRatingRow.score >= GOOD,
        )
        .order_by(BrewRow.id)
    )
    with Session(engine) as session:
        rows = session.execute(query).all()
        cups = [
            RatedCup(
                recipe_from_json(sent),
                score,
                bag.name,
                country_of(bag.origin, bag.name),
                None if bag.roast is None else Roast(bag.roast),
                bag.decaf,
            )
            for sent, score, bag in rows
            if sent is not None
        ]
    return [
        cup for cup in cups if cup.recipe.dripper in TAKES_BEANS and cup.recipe.grind != NO_GRINDING
    ]


def first_recipe(bag: BeanBag, cups: Sequence[RatedCup]) -> FirstRecipe:
    """The recipe to start ``bag`` with.

    From the person's best cup of the same beans, or else of the same country, or else of
    the same roast. With none, Finjan's own starting point for the country and the roast.
    It is always inside the machine's limits.
    """
    country = country_of(bag.origin, bag.name)

    def closeness(cup: RatedCup) -> tuple[bool, bool, bool]:
        return (
            cup.bean.casefold() == bag.name.casefold(),
            country is not None and cup.country == country,
            bag.roast is not None and cup.roast is bag.roast,
        )

    near = [cup for cup in cups if cup.decaf == bag.decaf and any(closeness(cup))]
    # Of two as good, the later one: ``max`` keeps the first, so look from the newest.
    best = max(reversed(near), key=lambda cup: (*closeness(cup), cup.score), default=None)
    if best is not None:
        recipe = _for_roast(best.recipe, best.roast, bag.roast)
        moved = recipe != best.recipe
        recipe = replace(recipe, name=bag.name)
        if not check_recipe(recipe):
            return FirstRecipe(recipe, for_origin=False, cup=best, changed_for_roast=moved)
    return FirstRecipe(
        _starting_point(bag.name, country, bag.roast or Roast.MEDIUM),
        for_origin=country in RATIO_OF,
        cup=None,
        changed_for_roast=False,
    )


def _starting_point(name: str, country: str | None, roast: Roast) -> Recipe:
    ratio = RATIO_OF.get(country or "", RATIO)
    rest = DOSE_G * ratio - BLOOM_ML
    waters = ((BLOOM_ML, 30), (math.ceil(rest / 2), 0), (rest // 2, 0))
    return Recipe(
        name=name,
        dripper=DripperType.OMNI,
        dose_g=DOSE_G,
        ratio=ratio,
        grind=GRIND[roast],
        grinder_speed_rpm=100,
        pours=tuple(
            Pour(water, DEGREES[roast], PourPattern.SPIRAL, flow_ml_s=3.0, pause_s=pause)
            for water, pause in waters
        ),
    )


def _for_roast(recipe: Recipe, was: Roast | None, now: Roast | None) -> Recipe:
    """The recipe moved from one roast to another: darker is coarser and cooler."""
    if was is None or now is None or was is now:
        return recipe
    limits = machine_limits()

    def within(value: float, low: float, high: float) -> int:
        return int(min(max(value, low), high))

    grind, heat = limits.grind, limits.temperature
    warmer = DEGREES[now] - DEGREES[was]
    return replace(
        recipe,
        grind=within(recipe.grind + GRIND[now] - GRIND[was], grind.min, grind.max),
        pours=tuple(
            pour
            if isinstance(pour.temperature, str)
            else replace(pour, temperature=within(pour.temperature + warmer, heat.min, heat.max))
            for pour in recipe.pours
        ),
    )
