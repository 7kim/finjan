"""What the Pi's screensaver shows under the machine: the bag in use, example coffees or both.

One choice for the household, as there is one Pi screen. See
``docs/decisions/0084-screensaver-modes.md``.
"""

from enum import StrEnum

from sqlalchemy import Engine
from sqlalchemy.orm import Session

from finjan.core.profiles import require_profile
from finjan.core.storage import ScreensaverRow


class ScreensaverMode(StrEnum):
    """Which coffees take turns on the screensaver."""

    BOTH = "both"
    """The bag in use, then an example, then the bag again. Where it starts."""
    BAG = "bag"
    EXAMPLES = "examples"


def screensaver_mode(engine: Engine) -> ScreensaverMode:
    """The mode a person chose, or both."""
    with Session(engine) as session:
        row = session.get(ScreensaverRow, 1)
        return ScreensaverMode.BOTH if row is None else ScreensaverMode(row.mode)


def set_screensaver_mode(engine: Engine, mode: ScreensaverMode, profile_id: str) -> ScreensaverMode:
    """Choose what the screensaver shows, for everyone."""
    require_profile(engine, profile_id)
    with Session(engine) as session, session.begin():
        session.merge(ScreensaverRow(id=1, mode=mode))
    return mode
