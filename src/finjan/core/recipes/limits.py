"""Load the machine limits from ``limits.toml``.

The numbers live in that file, not in code, so a change after the machine
test (#7, Q-01) is a one-line edit. None of them is verified on Hakim's
machine yet: see the note at the top of the file.
"""

import math
import tomllib
from dataclasses import dataclass
from functools import cache
from importlib.resources import files

from finjan.core.recipes.model import DripperType

LIMITS_FILE = "limits.toml"

# How close a value must be to a step to count as on it (float rounding).
_STEP_TOLERANCE = 1e-9


@dataclass(frozen=True)
class Limit:
    """One inclusive range, with an optional step grid counted from ``min``."""

    min: float
    max: float
    step: float | None = None
    unit: str = ""
    verified: bool = False

    def allows(self, value: object) -> bool:
        """True if ``value`` is a real number inside the range and on the step grid."""
        if isinstance(value, bool) or not isinstance(value, int | float):
            return False
        if math.isnan(value) or not self.min <= value <= self.max:
            return False
        if self.step is None:
            return True
        steps = (value - self.min) / self.step
        return abs(steps - round(steps)) < _STEP_TOLERANCE

    def describe(self) -> str:
        """The range in words, for error messages: "5 to 18 g in 0.5 g steps"."""
        if self.min == self.max:
            return f"exactly {_number(self.min)}{self.unit}"
        text = f"{_number(self.min)} to {_number(self.max)}{self.unit}"
        if self.step is not None and self.step != 1:
            text += f" in {_number(self.step)}{self.unit} steps"
        elif self.step == 1:
            text += ", whole numbers"
        return text


@dataclass(frozen=True)
class MachineLimits:
    """Every limit in spec section 9 that a recipe is checked against."""

    dose: dict[DripperType, Limit]
    ratio: Limit
    grind: Limit
    grinder_speed: Limit
    pours: Limit
    pour_water: Limit
    temperature: Limit
    flow: Limit
    pause: Limit
    bypass_water: Limit

    def all_limits(self) -> dict[str, Limit]:
        """Every limit by its name in ``limits.toml``."""
        named = {f"dose.{dripper.value}": limit for dripper, limit in self.dose.items()}
        named.update(
            ratio=self.ratio,
            grind=self.grind,
            grinder_speed=self.grinder_speed,
            pours=self.pours,
            pour_water=self.pour_water,
            temperature=self.temperature,
            flow=self.flow,
            pause=self.pause,
            bypass_water=self.bypass_water,
        )
        return named


def _number(value: float) -> str:
    return f"{value:g}"


def _limit(name: str, raw: object) -> Limit:
    if not isinstance(raw, dict):
        msg = f"{LIMITS_FILE}: [{name}] must be a table"
        raise ValueError(msg)
    unknown = set(raw) - {"min", "max", "step", "unit", "verified"}
    if unknown:
        msg = f"{LIMITS_FILE}: [{name}] has unknown keys {sorted(unknown)}"
        raise ValueError(msg)
    try:
        low = float(raw["min"])
        high = float(raw["max"])
    except KeyError as missing:
        msg = f"{LIMITS_FILE}: [{name}] needs {missing}"
        raise ValueError(msg) from None
    if low > high:
        msg = f"{LIMITS_FILE}: [{name}] has min {low} above max {high}"
        raise ValueError(msg)
    step = raw.get("step")
    if step is not None and float(step) <= 0:
        msg = f"{LIMITS_FILE}: [{name}] step must be above 0"
        raise ValueError(msg)
    return Limit(
        min=low,
        max=high,
        step=None if step is None else float(step),
        unit=str(raw.get("unit", "")),
        verified=bool(raw.get("verified", False)),
    )


def parse_limits(text: str) -> MachineLimits:
    """Build the limits from the text of a ``limits.toml`` file."""
    data = tomllib.loads(text)
    doses = data.get("dose", {})
    missing = [dripper.value for dripper in DripperType if dripper.value not in doses]
    if missing:
        msg = f"{LIMITS_FILE}: no dose limit for {missing}"
        raise ValueError(msg)
    names = (
        "ratio",
        "grind",
        "grinder_speed",
        "pours",
        "pour_water",
        "temperature",
        "flow",
        "pause",
        "bypass_water",
    )
    for name in names:
        if name not in data:
            msg = f"{LIMITS_FILE}: no [{name}] limit"
            raise ValueError(msg)
    return MachineLimits(
        dose={d: _limit(f"dose.{d.value}", doses[d.value]) for d in DripperType},
        ratio=_limit("ratio", data["ratio"]),
        grind=_limit("grind", data["grind"]),
        grinder_speed=_limit("grinder_speed", data["grinder_speed"]),
        pours=_limit("pours", data["pours"]),
        pour_water=_limit("pour_water", data["pour_water"]),
        temperature=_limit("temperature", data["temperature"]),
        flow=_limit("flow", data["flow"]),
        pause=_limit("pause", data["pause"]),
        bypass_water=_limit("bypass_water", data["bypass_water"]),
    )


@cache
def machine_limits() -> MachineLimits:
    """The limits from the ``limits.toml`` that ships with the hub."""
    text = files("finjan.core.recipes").joinpath(LIMITS_FILE).read_text(encoding="utf-8")
    return parse_limits(text)
