"""The guest menu table (FR-06, #38): the short menu of recipes a guest brews from.

The owner, Hakim, picks each recipe from his own synced recipes. The guest
keeps nothing of its own (Q-03): this table is the owner's choice, not the
guest's data. Times are stored in UTC.
"""

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from finjan.core.storage.database import Base
from finjan.core.storage.profile_tables import PROFILE_ID_LENGTH


class GuestMenuRow(Base):
    """One recipe on the guest menu, from one profile's own synced recipes."""

    __tablename__ = "guest_menu"
    __table_args__ = (UniqueConstraint("recipe_profile", "account_recipe_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    recipe_profile: Mapped[str] = mapped_column(
        String(PROFILE_ID_LENGTH), ForeignKey("profiles.id")
    )
    """Whose synced recipe it is: the owner who put it on the menu."""
    account_recipe_id: Mapped[str] = mapped_column(String(64))
    """The recipe's id in that profile's xBloom account, as ``synced_recipes`` keeps it."""
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    """When it was put on the menu. The menu lists recipes in this order."""
