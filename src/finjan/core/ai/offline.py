"""The few commands the Pi answers by itself, so coffee never depends on an AI (FR-45, #90).

They are fixed phrases in English and Arabic. Anything else is a question for the AI.
"""

import re
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

STOP = {"stop", "stop it", "stop the brew", "stop my brew", "stop brewing"}
STOP |= {"توقف", "اوقف", "اوقفه", "اوقف التحضير", "اوقف تحضيري"}
NEXT = {"what s next", "whats next", "what is next", "who s next", "who is next"}
NEXT |= {"ما التالي", "من التالي", "ماذا بعد", "وش التالي", "شو التالي"}
USUAL = {"my usual", "my usual coffee", "the usual"}
USUAL |= {"المعتاد", "المعتاده", "قهوتي المعتاده", "مشروبي المعتاد"}
_BREW = re.compile(
    r"(?:(?:brew|make)(?: me)?(?: (?:one|a) cup of)?"
    r"|(?:حضر|اعمل|سوي)(?: لي)?(?: كوبا?(?: واحدا?)? من)?) (?P<what>.+)"
)


@dataclass(frozen=True)
class Command:
    """What the person asked for."""

    do: Literal["brew", "stop", "next"]
    recipe_id: str | None = None
    """The recipe to brew, or None for the person's usual."""


def plain(text: str) -> str:
    """``text`` without case, accents, Arabic vowel marks or punctuation, to compare by."""
    split = unicodedata.normalize("NFKD", text.casefold())
    letters = "".join(c for c in split if not unicodedata.combining(c) and c != "ـ")
    letters = letters.replace("ى", "ي").replace("ة", "ه")  # noqa: RUF001 - Arabic
    return " ".join(re.findall(r"[^\W_]+", letters))


def command_in(text: str, recipes: Mapping[str, str]) -> Command | None:
    """The command ``text`` is, or None when it is for the AI. ``recipes`` is names by id.

    A recipe's name has to match in full and fit only one: Finjan never guesses what to brew.
    """
    said = plain(text)
    if said in STOP:
        return Command("stop")
    if said in NEXT:
        return Command("next")
    brew = _BREW.fullmatch(said)
    what = said if brew is None else brew["what"]
    if what in USUAL:
        return Command("brew")
    if brew is None:
        return None
    named = [recipe_id for recipe_id, name in recipes.items() if plain(name) == what]
    return Command("brew", named[0]) if len(named) == 1 else None
