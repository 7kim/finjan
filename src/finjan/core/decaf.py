"""Suggest decaf after a person's caffeine cut-off hour (#78, FR-31).

A gentle nudge: nothing here can stop a brew. See
``docs/decisions/0053-decaf-after-the-cut-off.md``.
"""

from dataclasses import dataclass

from finjan.core.beans import TAKES_BEANS, BeanBag, BeanStock
from finjan.core.recipes import DripperType

DAY_STARTS = 5
"""A cut-off holds past midnight, until this hour. It is also the earliest cut-off."""


@dataclass(frozen=True)
class DecafAdvice:
    """Whether to suggest decaf for one recipe now, and which bag."""

    suggest: bool
    cut_off_hour: int | None
    bag: BeanBag | None = None
    """The decaf bag to use instead. None when there is none, or the recipe takes no bag."""


def is_late(cut_off_hour: int | None, hour: int) -> bool:
    """Whether ``hour`` is past a person's cut-off, which holds until morning."""
    return cut_off_hour is not None and (hour >= cut_off_hour or hour < DAY_STARTS)


def decaf_advice(
    dripper: DripperType, stock: BeanStock, cut_off_hour: int | None, hour: int
) -> DecafAdvice:
    """Advice for a brew at ``hour``, on the clock at home.

    None is needed before the cut-off, for tea, or with a decaf bag in use.
    """
    if not is_late(cut_off_hour, hour) or dripper is DripperType.TEA:
        return DecafAdvice(suggest=False, cut_off_hour=cut_off_hour)
    bag = stock.decaf if dripper in TAKES_BEANS else None
    return DecafAdvice(suggest=bag is None or not bag.in_use, cut_off_hour=cut_off_hour, bag=bag)
