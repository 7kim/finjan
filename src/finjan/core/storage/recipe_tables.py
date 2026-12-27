"""Tables for the local copies of synced recipes (FR-12, NFR-14).

Times are stored in UTC.
"""

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from finjan.core.storage.database import Base


class SyncedRecipeRow(Base):
    """The local copy of one recipe from a profile's xBloom account.

    Brewing reads this copy, never the account. A copy stays when the recipe
    leaves the account (``in_account`` turns false), so a sync can't take a
    recipe away from the Pi.
    """

    __tablename__ = "synced_recipes"
    __table_args__ = (UniqueConstraint("profile", "account_recipe_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    profile: Mapped[str] = mapped_column(String(32), ForeignKey("profiles.id"))
    account_recipe_id: Mapped[str] = mapped_column(String(64))
    name: Mapped[str] = mapped_column(String(200))
    recipe: Mapped[dict[str, Any]] = mapped_column(JSON)
    """The recipe in Finjan's own shape (see ``finjan.core.sync.local``)."""
    brewable: Mapped[bool]
    not_brewable_reason: Mapped[str | None] = mapped_column(Text)
    in_account: Mapped[bool]
    first_synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    """The last sync that found the recipe in the account."""
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    """The last sync that changed the local copy."""


class RecipeSyncRunRow(Base):
    """One run of the recipe sync, ok or failed."""

    __tablename__ = "recipe_sync_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    profile: Mapped[str] = mapped_column(String(32), ForeignKey("profiles.id"))
    trigger: Mapped[str] = mapped_column(String(16))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ok: Mapped[bool]
    error: Mapped[str | None] = mapped_column(Text)
    fetched: Mapped[int]
    added: Mapped[int]
    updated: Mapped[int]
    unchanged: Mapped[int]
    not_brewable: Mapped[int]
    gone_from_account: Mapped[int]


class MadeRecipeRow(Base):
    """One recipe a person made in Finjan (#42, FR-13).

    It belongs to the profile that made it, and only that profile can change
    it. It passed the limits check before it was saved (NFR-01). Writing it to
    the maker's xBloom account is #44. Every save is also kept as a
    :class:`MadeRecipeVersionRow` (#43); this row is always the newest one.
    """

    __tablename__ = "made_recipes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    profile: Mapped[str] = mapped_column(String(32), ForeignKey("profiles.id"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    recipe: Mapped[dict[str, Any]] = mapped_column(JSON)
    """The recipe in Finjan's own shape (see ``finjan.core.sync.local``)."""
    made_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    """The last save. The same as ``made_at`` until the recipe is first changed."""
    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    """The number of the newest version, which is what this row holds (#43)."""


class MadeRecipeVersionRow(Base):
    """One saved version of a recipe made in Finjan (#43, FR-16).

    Every save adds one: making the recipe is version 1, and each change or
    restore adds the next number. A version is never changed or removed, so a
    bad change costs nothing. Restoring an earlier version adds a new one with
    its settings, and ``restored_from`` names the version it came from.
    """

    __tablename__ = "made_recipe_versions"
    __table_args__ = (UniqueConstraint("recipe_id", "number"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    recipe_id: Mapped[int] = mapped_column(Integer, ForeignKey("made_recipes.id"), index=True)
    number: Mapped[int]
    """1 for the recipe as it was made, then one more for each save."""
    name: Mapped[str] = mapped_column(String(200))
    recipe: Mapped[dict[str, Any]] = mapped_column(JSON)
    """The recipe in Finjan's own shape, as this version saved it."""
    saved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    saved_by: Mapped[str] = mapped_column(String(32), ForeignKey("profiles.id"))
    """The profile that saved it."""
    surface: Mapped[str | None] = mapped_column(String(16))
    """Where it was saved from (the iPhone, the Pi, an AI...). Unknown for a recipe
    made before versions were kept."""
    ai: Mapped[str | None] = mapped_column(String(16))
    """The AI involved, where one was."""
    restored_from: Mapped[int | None]
    """The earlier version this one restored, or none for a made or changed one."""
