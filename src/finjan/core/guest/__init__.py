"""Guest mode on the Pi (FR-06, #38): a short menu Hakim picks, with no history shown.

A guest brews from a short menu of the owner's own synced recipes. The guest
profile keeps nothing (Q-03): its brews are recorded as the guest's, pass the
ready check and go to the activity log, but count in nobody's history.

See ``docs/decisions/0038-pi-guest-mode.md``.
"""

from finjan.core.guest.menu import (
    GUEST_MENU_SIZE,
    add_to_guest_menu,
    brewing_profile_for,
    guest_menu,
    is_on_guest_menu,
    remove_from_guest_menu,
)

__all__ = [
    "GUEST_MENU_SIZE",
    "add_to_guest_menu",
    "brewing_profile_for",
    "guest_menu",
    "is_on_guest_menu",
    "remove_from_guest_menu",
]
