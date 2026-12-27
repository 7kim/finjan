"""The activity log (FR-51): what was done, when, by which profile, from which surface
and, where an AI was involved, which AI.

Every core action in :class:`~finjan.core.hub.Hub` that changes something
writes exactly one entry, whether it worked or failed with a stable code. The
surface and the AI come with every request (:class:`ActivitySource`); the hub
never guesses them. See ``docs/decisions/0018-activity-log.md``.
"""

from finjan.core.activity.model import (
    AI_REQUIRED,
    DONE,
    NO_AI,
    ActivityAction,
    ActivityEntry,
    ActivitySource,
    AiName,
    Surface,
)
from finjan.core.activity.store import (
    MAX_ENTRIES,
    NewEntry,
    list_activity,
    note_brew,
    record_activity,
)

__all__ = [
    "AI_REQUIRED",
    "DONE",
    "MAX_ENTRIES",
    "NO_AI",
    "ActivityAction",
    "ActivityEntry",
    "ActivitySource",
    "AiName",
    "NewEntry",
    "Surface",
    "list_activity",
    "note_brew",
    "record_activity",
]
