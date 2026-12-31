"""What a profile is, as core and every surface read it."""

from dataclasses import dataclass
from enum import StrEnum

from finjan.core.sync.local import DEFAULT_PROFILE

HAKIM = DEFAULT_PROFILE
"""Hakim's profile id. Stage 1 brewed and synced as this profile."""
BROTHER = "brother"
GUEST = "guest"


class ProfileRole(StrEnum):
    """What a profile may do on the Pi."""

    OWNER = "owner"
    """Hakim: owner and admin of the Pi."""
    MEMBER = "member"
    """Hakim's brother: his own data, no admin."""
    GUEST = "guest"
    """Visitors: brew from a short menu, and keep nothing (FR-06, Q-03)."""


class Language(StrEnum):
    """The language a profile's screens and messages use (NFR-16)."""

    ENGLISH = "en"
    ARABIC = "ar"
    """Laid out right to left (#31)."""


@dataclass(frozen=True)
class Profile:
    """One profile and what it keeps of its own."""

    id: str
    name: str
    role: ProfileRole
    language: Language
    usual_recipe_id: str | None
    """The recipe "brew my usual" brews, from this profile's own synced recipes."""
    favourite_recipe_ids: tuple[str, ...]
    """In the order they were marked, first marked first."""
    xbloom_login: str | None
    """The name of this profile's login in the Pi-only secrets file, never the login."""

    owner_named: bool = False
    xbloom_sync_after_id: int | None = None
    caffeine_cut_off_hour: int | None = None
    """The hour at home after which Finjan suggests decaf (#78), or None."""
    rinse_ml: int | None = None
    """The water of the filter rinse offered before each brew (#160), or None."""

    @property
    def is_admin(self) -> bool:
        """True for the owner, who sets up the Pi."""
        return self.role is ProfileRole.OWNER

    @property
    def keeps_data(self) -> bool:
        """False for the guest, who keeps no favourites, usual, language or history."""
        return self.role is not ProfileRole.GUEST

    @property
    def has_xbloom_account(self) -> bool:
        """True once the profile has its own xBloom account linked."""
        return self.xbloom_login is not None
