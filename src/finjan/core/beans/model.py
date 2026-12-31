"""What a bag of beans and the shared stock are (#51, FR-23, FR-25)."""

import math
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from enum import StrEnum

from finjan.core.errors import CoreError, ErrorCode, FieldProblem
from finjan.core.recipes import DripperType

DEFAULT_LOW_BELOW_G = 50.0
"""The low level the stock starts with: about three cups at a 15 g dose (decision 0043)."""
MAX_BAG_G = 5000.0
"""The most a bag may weigh when it is typed in. A typo of 2500 for 250 still fits;
one of 25000 doesn't."""
MAX_PRICE = 100000.0
"""The most a bag may cost, so a slip of the finger is caught."""
MAX_TEXT = 200
"""The longest a bag's name, origin, variety or process may be."""
ROAST_DAYS_AHEAD = 1
"""How many days after the hub's own (UTC) date a roast date may be. The hub keeps
UTC and the household is ahead of it, so today's date there can be tomorrow's here."""

MAX_REST_DAYS = 365
"""The most days after roast a resting range may name."""

TAKES_BEANS = frozenset({DripperType.OMNI, DripperType.OTHER})
"""Drippers whose brews take their dose from the bag in use. An xPod brings its own
coffee and a tea recipe its own leaves, so neither takes from a bag (decision 0043)."""


class BeanBagNotFoundError(CoreError, LookupError):
    """Finjan has no bag of beans with that id."""

    code = ErrorCode.BEAN_BAG_NOT_FOUND

    def __init__(self, bag_id: int) -> None:
        self.bag_id = bag_id
        super().__init__(f"Finjan has no bag of beans number {bag_id}.")


class BeanBagInvalidError(CoreError, ValueError):
    """A bag, or the low level, has fields that can't be right. Nothing was saved."""

    code = ErrorCode.BEAN_BAG_INVALID

    def __init__(self, problems: tuple[FieldProblem, ...]) -> None:
        self.problems = problems
        super().__init__(
            "Check the bag's details: " + "; ".join(p.message for p in problems),
            details=tuple(f"{p.field}: {p.message}" for p in problems),
            fields=problems,
        )


class RestStatus(StrEnum):
    """Where a bag stands in its resting range today (#52). Advice only: any bag can be used."""

    RESTING = "resting"
    READY = "ready"
    PAST = "past"
    """Past its range. It has finished resting, so it is still offered: the oldest goes first."""
    UNKNOWN = "unknown"
    """No roast date, or no resting range."""


class Roast(StrEnum):
    """How dark the beans were roasted (#94)."""

    LIGHT = "light"
    MEDIUM = "medium"
    DARK = "dark"


@dataclass(frozen=True)
class BagDraft:
    """A bag of beans as a person typed it in, before Finjan checks it."""

    name: str
    weight_g: float
    """What the bag holds now, in grams: on a new bag, what its label says."""
    origin: str | None = None
    roast_date: date | None = None
    price: float | None = None
    """What it cost, in the household's own currency."""
    rest_from_days: int | None = None
    """Days after roast when the beans are ready, or None with no resting range (#52)."""
    rest_to_days: int | None = None
    """Days after roast when their range ends. Both ends are given, or neither."""
    variety: str | None = None
    """The kind of coffee plant, such as Geisha."""
    process: str | None = None
    """How the beans were dried, such as Washed."""


@dataclass(frozen=True)
class BeanBag:
    """One bag of beans in the shared stock."""

    id: int
    name: str
    origin: str | None
    roast_date: date | None
    weight_g: float
    """What the bag held when it was added."""
    grams_left: float
    """Counted down by each brew's dose. Never below zero."""
    price: float | None
    added_by: str
    """Who typed it in. The bag is still everyone's."""
    added_at: datetime
    in_use: bool
    """True for the bag every brew takes its dose from."""
    low: bool
    """True when the bag has fewer grams left than the stock's low level."""
    brews: int
    """How many brews took their dose from it."""
    rest_from_days: int | None
    rest_to_days: int | None
    decaf: bool
    """True once a person marked it as decaf (#78)."""
    roast: Roast | None
    """How dark it was roasted, or None until a person says (#94)."""
    today: date
    """The household's day the status is for: the Pi's own local date."""
    variety: str | None = None
    process: str | None = None

    @property
    def ready_from(self) -> date | None:
        """The first day in its range, or None with no roast date or no range."""
        return self._after_roast(self.rest_from_days)

    @property
    def ready_until(self) -> date | None:
        """The last day in its range, or None with no roast date or no range."""
        return self._after_roast(self.rest_to_days)

    @property
    def status(self) -> RestStatus:
        """Resting, ready, past its range or unknown, today."""
        if self.ready_from is None or self.ready_until is None:
            return RestStatus.UNKNOWN
        if self.today < self.ready_from:
            return RestStatus.RESTING
        return RestStatus.READY if self.today <= self.ready_until else RestStatus.PAST

    def _after_roast(self, days: int | None) -> date | None:
        if self.roast_date is None or days is None:
            return None
        return self.roast_date + timedelta(days=days)


@dataclass(frozen=True)
class BeanStock:
    """The shared stock: every bag, the one in use and the low level."""

    bags: tuple[BeanBag, ...]
    """Every bag, oldest roast date first, then the ones with no roast date (#52)."""
    low_below_g: float
    """A bag with fewer grams left than this is low."""

    @property
    def in_use(self) -> BeanBag | None:
        """The bag brews take from. None before the first bag is added."""
        return next((bag for bag in self.bags if bag.in_use), None)

    @property
    def offered(self) -> BeanBag | None:
        """The bag to use next: the oldest open one that has finished resting (#52)."""
        rested = (RestStatus.READY, RestStatus.PAST)
        return next((b for b in self.bags if b.grams_left > 0 and b.status in rested), None)

    @property
    def decaf(self) -> BeanBag | None:
        """The decaf bag to use: the one in use, or the oldest with beans left (#78)."""
        if self.in_use is not None and self.in_use.decaf:
            return self.in_use
        return next((bag for bag in self.bags if bag.decaf and bag.grams_left > 0), None)

    @property
    def grams_left(self) -> float | None:
        """The grams left in the bag in use, or None with no bag."""
        bag = self.in_use
        return None if bag is None else bag.grams_left

    @property
    def low(self) -> bool:
        """True when the bag in use is low."""
        bag = self.in_use
        return bag is not None and bag.low


def _finite(value: float | None) -> bool:
    return value is not None and math.isfinite(value)


def check_low_level(grams: float) -> float:
    """The low level, once it passes. Raises :class:`BeanBagInvalidError` naming ``grams``."""
    if not _finite(grams) or grams < 0 or grams > MAX_BAG_G:
        raise BeanBagInvalidError((FieldProblem("grams", f"must be from 0 to {MAX_BAG_G:g} g"),))
    return float(grams)


def _rest_problems(from_days: int | None, to_days: int | None) -> list[FieldProblem]:
    if from_days is None and to_days is None:
        return []
    problems = [
        FieldProblem(field, f"must be from 0 to {MAX_REST_DAYS} days")
        for field, days in (("rest_from_days", from_days), ("rest_to_days", to_days))
        if days is None or not 0 <= days <= MAX_REST_DAYS
    ]
    if not problems and from_days is not None and to_days is not None and to_days < from_days:
        problems.append(FieldProblem("rest_to_days", "can't be before the first day"))
    return problems


def check_rest(from_days: int | None, to_days: int | None) -> None:
    """Pass a resting range, or none. Raises :class:`BeanBagInvalidError` naming each bad end."""
    if problems := _rest_problems(from_days, to_days):
        raise BeanBagInvalidError(tuple(problems))


def _optional_text(field: str, value: str | None, problems: list[FieldProblem]) -> str | None:
    """The text trimmed, or None when it is empty. Adds a problem when it is too long."""
    text = None if value is None else value.strip() or None
    if text is not None and len(text) > MAX_TEXT:
        problems.append(FieldProblem(field, f"must be {MAX_TEXT} characters or fewer"))
    return text


def check_coffee(variety: str | None, process: str | None) -> tuple[str | None, str | None]:
    """A bag's variety and process, trimmed. Raises :class:`BeanBagInvalidError`."""
    problems: list[FieldProblem] = []
    checked = (
        _optional_text("variety", variety, problems),
        _optional_text("process", process, problems),
    )
    if problems:
        raise BeanBagInvalidError(tuple(problems))
    return checked


def check_draft(draft: BagDraft, today: date) -> BagDraft:
    """The draft with its text trimmed, once every field passes.

    Raises :class:`BeanBagInvalidError` naming each field that can't be right.
    """
    problems: list[FieldProblem] = []
    name = draft.name.strip()
    if not name:
        problems.append(FieldProblem("name", "type the beans' name"))
    elif len(name) > MAX_TEXT:
        problems.append(FieldProblem("name", f"must be {MAX_TEXT} characters or fewer"))
    origin = _optional_text("origin", draft.origin, problems)
    variety = _optional_text("variety", draft.variety, problems)
    process = _optional_text("process", draft.process, problems)
    if not _finite(draft.weight_g) or draft.weight_g <= 0 or draft.weight_g > MAX_BAG_G:
        problems.append(
            FieldProblem("weight_g", f"must be more than 0 g and at most {MAX_BAG_G:g} g")
        )
    if draft.roast_date is not None and (draft.roast_date - today).days > ROAST_DAYS_AHEAD:
        problems.append(FieldProblem("roast_date", "can't be in the future"))
    if draft.price is not None and (
        not _finite(draft.price) or draft.price < 0 or draft.price > MAX_PRICE
    ):
        problems.append(FieldProblem("price", f"must be from 0 to {MAX_PRICE:g}"))
    problems += _rest_problems(draft.rest_from_days, draft.rest_to_days)
    if problems:
        raise BeanBagInvalidError(tuple(problems))
    return BagDraft(
        name=name,
        weight_g=float(draft.weight_g),
        origin=origin,
        roast_date=draft.roast_date,
        price=None if draft.price is None else float(draft.price),
        rest_from_days=draft.rest_from_days,
        rest_to_days=draft.rest_to_days,
        variety=variety,
        process=process,
    )
