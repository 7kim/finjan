"""What a ready check answer is, and who may give one (FR-03, #28).

Before any brew a person says that beans, filter, water and cup are in place,
or skips the check for that one brew with an override. The hub can't see any
of the four, so the answer has to come from a person:

- Every answer says who said it (:class:`SaidBy`). An AI may pass on a
  person's words ("the cup is in"), but an answer an AI decided alone is
  refused.
- An override is stricter: only a person on a surface with no AI in it, the Pi
  touchscreen or their iPhone's own buttons, can give one. An override that
  comes through an AI is refused even when it says a person asked for it,
  because the hub can't check what the person really said.
- The schedule can't answer at all yet: how a 7:00 brew passes the check waits
  for Q-02 (#61).

See ``docs/decisions/0024-ready-check.md``.
"""

from dataclasses import dataclass
from enum import StrEnum

from finjan.core.activity import ActivitySource, Surface
from finjan.core.errors import ReadyCheckNeedsAPersonError


class ReadyItem(StrEnum):
    """The four things the ready check asks about, in the order it asks."""

    BEANS = "beans"
    FILTER = "filter"
    WATER = "water"
    CUP = "cup"


class SaidBy(StrEnum):
    """Who decided the answer: a person, or an AI on its own."""

    PERSON = "person"
    """A person said it: on a screen, or in words an AI passed on."""
    AI = "ai"
    """An AI decided it with no person's word. Always refused."""


OVERRIDE_SURFACES = frozenset({Surface.PI, Surface.IPHONE})
"""The only surfaces an override is taken from: a person's own touch, with no AI."""


@dataclass(frozen=True)
class ReadyAnswer:
    """A ready check answer for one brew.

    ``in_place`` lists what the person said is in place. With ``override``, the
    person skips the check for this one brew, whatever is in place.
    """

    said_by: SaidBy
    in_place: frozenset[ReadyItem] = frozenset()
    override: bool = False
    brew_on_low_water: bool = False
    """The person saw the low-water warning and wants this brew anyway (NFR-23, #39).

    It only lets the brew past the warning: the ready check itself still has
    to pass. Like the rest of the answer, it has to be a person's word."""
    rinse: bool = False
    """The person said the filter is empty, for a filter rinse (#160), which needs no beans."""

    @property
    def missing(self) -> tuple[ReadyItem, ...]:
        """What the person didn't say is in place, in the order the check asks."""
        needed = (one for one in ReadyItem if not (self.rinse and one is ReadyItem.BEANS))
        return tuple(item for item in needed if item not in self.in_place)

    @property
    def passed(self) -> bool:
        """True when the brew may go on: everything in place, or an override."""
        return self.override or not self.missing

    @property
    def detail(self) -> str:
        """The answer in a few words, for the activity log."""
        if self.override:
            said = "override for this brew, said by a person"
        elif self.rinse and not self.missing:
            said = "empty filter, water and cup in place, said by a person"
        elif not self.missing:
            said = "beans, filter, water and cup in place, said by a person"
        else:
            said = "missing: " + ", ".join(item.value for item in self.missing)
        if self.brew_on_low_water:
            said += "; brew even if the tank reads low"
        return said


def accept_answer(answer: ReadyAnswer, source: ActivitySource) -> None:
    """Refuse an answer that wasn't a person's to give.

    Raises :class:`~finjan.core.errors.ReadyCheckNeedsAPersonError` when an AI
    decided the answer alone, when the schedule answers, or when an override
    comes from anywhere but a person on the Pi or their iPhone.
    """
    if answer.said_by is SaidBy.AI:
        raise ReadyCheckNeedsAPersonError(
            "An AI can pass on what a person said, but it can't answer the ready check "
            "or skip it on its own."
        )
    if source.surface is Surface.SCHEDULE:
        raise ReadyCheckNeedsAPersonError(
            "The schedule can't answer the ready check yet: how a scheduled brew passes "
            "it waits for Q-02 (#61)."
        )
    if answer.override and (source.ai is not None or source.surface not in OVERRIDE_SURFACES):
        raise ReadyCheckNeedsAPersonError(
            "Only a person on the Pi touchscreen or their iPhone can skip the ready check. "
            "An override can't come through an AI, even with a person's words."
        )


@dataclass(frozen=True)
class GivenAnswer:
    """An answer the hub accepted, with where it came from, for the activity log."""

    answer: ReadyAnswer
    source: ActivitySource
