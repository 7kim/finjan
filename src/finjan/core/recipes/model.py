"""The typed recipe model (NFR-01).

A recipe here is Finjan's own shape, whatever it came from: a button on a
screen, a sync from the xBloom account, Gahwaji or the MCP server. The driver
turns it into the machine's format; core never sees xBloom's field names.
"""

from dataclasses import dataclass
from enum import StrEnum


class DripperType(StrEnum):
    """What the recipe brews into. Each has its own dose range."""

    OMNI = "omni"
    OTHER = "other"
    XPOD = "xpod"
    TEA = "tea"


class PourPattern(StrEnum):
    """How the machine moves the water during a pour."""

    SPIRAL = "spiral"
    RING = "ring"
    CENTER = "center"


class SpecialTemperature(StrEnum):
    """The two pour temperatures that are settings rather than degrees."""

    ROOM = "room temperature"
    BOILING = "boiling point"


Temperature = int | float | SpecialTemperature
"""A pour temperature: whole degrees Celsius, or one of the two settings."""

NO_GRINDING = 0
"""The grind setting that skips the grinder."""


@dataclass(frozen=True)
class Pour:
    """One pour of water."""

    water_ml: float
    temperature: Temperature
    pattern: PourPattern
    flow_ml_s: float
    pause_s: int = 0
    agitate_before: bool = False
    agitate_after: bool = False

    @property
    def agitates(self) -> bool:
        """True if the pour shakes the dripper before or after it."""
        return self.agitate_before or self.agitate_after


@dataclass(frozen=True)
class Bypass:
    """Water added straight to the cup, not through the coffee."""

    water_ml: float
    temperature: Temperature


@dataclass(frozen=True)
class Recipe:
    """A whole recipe, as Finjan saves it and sends it to the machine."""

    name: str
    dripper: DripperType
    dose_g: float
    ratio: float
    """The N in 1:N, water to coffee."""
    grind: int
    """1 (finest) to 80, or 0 to skip the grinder (``NO_GRINDING``)."""
    grinder_speed_rpm: int
    pours: tuple[Pour, ...]
    bypass: Bypass | None = None
    ice_g: float = 0.0
    """Grams of ice a person puts in the cup before the brew (#174). The machine never
    handles it, and it isn't in the ratio, the pours or the tank's water."""

    @property
    def water_ml(self) -> float:
        """All the water the brew takes from the tank: every pour and the bypass (NFR-23)."""
        bypass = 0.0 if self.bypass is None else self.bypass.water_ml
        return sum(pour.water_ml for pour in self.pours) + bypass
