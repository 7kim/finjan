"""The profile tables (FR-49, #26): who uses Finjan, and what each person keeps.

Beans, the machine and the schedule are shared. What the spec keeps per
profile (favourites, the usual, the language, and later ratings, taste memory,
insights and caffeine) hangs off :class:`ProfileRow` by its id, so each
person's data stays their own. Times are stored in UTC.
"""

from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from finjan.core.storage.database import Base

PROFILE_ID_LENGTH = 32
"""The longest profile id. It matches the ``profile`` column of every other table."""


class ProfileRow(Base):
    """One person, or the guest.

    The three profiles are written by migration 0005. A table that keeps
    something per person names its profile with a foreign key to ``profiles.id``.
    """

    __tablename__ = "profiles"

    id: Mapped[str] = mapped_column(String(PROFILE_ID_LENGTH), primary_key=True)
    """Lowercase, such as ``hakim``. The same name as the secrets file's ``[xbloom.<id>]``."""
    name: Mapped[str] = mapped_column(String(64))
    """The name a person taps on the Pi."""
    role: Mapped[str] = mapped_column(String(16))
    """A ``finjan.core.profiles.ProfileRole`` value."""
    position: Mapped[int] = mapped_column(Integer)
    """Where the profile shows in a list: Hakim first, the guest last."""
    language: Mapped[str] = mapped_column(String(8))
    """A ``finjan.core.profiles.Language`` value (NFR-16)."""
    usual_recipe_id: Mapped[str | None] = mapped_column(String(64))
    """The recipe "brew my usual" brews: an ``account_recipe_id`` of this profile's
    own synced recipes. None until the person picks one."""
    xbloom_login: Mapped[str | None] = mapped_column(
        String(PROFILE_ID_LENGTH), index=True, unique=True
    )
    """The name of this profile's ``[xbloom.<name>]`` login in the Pi-only secrets
    file. Only the name is kept here, never the login. None for no account. One
    login belongs to one profile (migration 0008)."""

    owner_named: Mapped[bool] = mapped_column(Boolean, server_default="0")
    """True after an explicit rename in Owner Setup."""
    xbloom_sync_after_id: Mapped[int | None] = mapped_column(Integer)
    """Ignore earlier attempts when reporting sync for a replacement account."""
    caffeine_cut_off_hour: Mapped[int | None] = mapped_column(Integer)
    """The hour at home after which Finjan suggests decaf (#78). None for no suggestion."""
    rinse_ml: Mapped[int | None] = mapped_column(Integer)
    """The water of the filter rinse offered before each brew (#160). None for no rinse."""


class ProfileFavouriteRow(Base):
    """One recipe a profile marked as a favourite."""

    __tablename__ = "profile_favourites"
    __table_args__ = (UniqueConstraint("profile", "account_recipe_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    profile: Mapped[str] = mapped_column(String(PROFILE_ID_LENGTH), ForeignKey("profiles.id"))
    account_recipe_id: Mapped[str] = mapped_column(String(64))
    marked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
