"""Profiles (FR-49, NFR-16): Hakim, his brother and a guest.

Beans, the machine and the schedule are shared. Everything the spec keeps per
profile is kept apart by profile id: the favourites, the usual, the language,
the xBloom account link and the brew history, and later ratings, taste memory,
insights and caffeine. The guest keeps nothing of its own (Q-03).

See ``docs/decisions/0017-profiles.md``.
"""

from finjan.core.profiles.model import (
    BROTHER,
    GUEST,
    HAKIM,
    Language,
    Profile,
    ProfileRole,
)
from finjan.core.profiles.store import (
    add_favourite,
    clear_usual,
    get_profile,
    linked_xbloom_logins,
    list_profiles,
    remove_favourite,
    rename_profile,
    require_profile,
    require_profile_with_data,
    set_caffeine_cut_off,
    set_language,
    set_rinse,
    set_usual,
    set_xbloom_login,
)
from finjan.core.profiles.sync import ProfileSyncs

__all__ = [
    "BROTHER",
    "GUEST",
    "HAKIM",
    "Language",
    "Profile",
    "ProfileRole",
    "ProfileSyncs",
    "add_favourite",
    "clear_usual",
    "get_profile",
    "linked_xbloom_logins",
    "list_profiles",
    "remove_favourite",
    "rename_profile",
    "require_profile",
    "require_profile_with_data",
    "set_caffeine_cut_off",
    "set_language",
    "set_rinse",
    "set_usual",
    "set_xbloom_login",
]
