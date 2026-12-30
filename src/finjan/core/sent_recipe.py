"""A recipe sent from a person's iPhone to wait on the Pi (#179).

It only waits: it starts nothing and holds no place in the queue. The person taps Brew on
the Pi. See ``docs/decisions/0067-send-to-the-pi.md``.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta

from finjan.core.activity import ActivitySource
from finjan.core.recipes import Recipe

WAITS_FOR = timedelta(minutes=15)


@dataclass(frozen=True)
class SentRecipe:
    id: int
    """New for each send, so a replaced one can't be brewed from an old screen."""
    recipe_id: str
    recipe: Recipe
    """The version on the phone when it was sent. This is what the Pi shows and brews."""
    version: datetime
    """When that version was last changed."""
    expires_at: datetime
    source: ActivitySource
