"""The phone sign-in tables (Q-12, #30): which iPhone belongs to which profile.

A phone signs in once, with a short code made on the Pi, and from then on
carries a long secret of its own. The database keeps only a SHA-256 hash of
each code and each phone's secret, never the values. A 6-digit code can still be
worked out from its hash, so the daily backup leaves the codes out (#142) and
holds nothing that signs a phone in. Times are stored in UTC.
"""

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from finjan.core.storage.database import Base
from finjan.core.storage.profile_tables import PROFILE_ID_LENGTH

HASH_LENGTH = 64
"""A SHA-256 hash as hex."""


class PhoneRow(Base):
    """One signed-in phone, and the profile it belongs to."""

    __tablename__ = "phones"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    profile: Mapped[str] = mapped_column(
        String(PROFILE_ID_LENGTH), ForeignKey("profiles.id"), index=True
    )
    secret_hash: Mapped[str] = mapped_column(String(HASH_LENGTH), unique=True)
    """The SHA-256 of the phone's secret. The secret itself is only on the phone."""
    signed_in_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    """When the phone last asked who it is: each time the web app opens."""
    ai: Mapped[str | None] = mapped_column(String(16))
    """The AI this link is for, on a computer (#247). ``None`` for a phone."""


class PhoneSignInCodeRow(Base):
    """A one-time code, made on the Pi, that signs one phone in to one profile."""

    __tablename__ = "phone_sign_in_codes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    profile: Mapped[str] = mapped_column(String(PROFILE_ID_LENGTH), ForeignKey("profiles.id"))
    code_hash: Mapped[str] = mapped_column(String(HASH_LENGTH))
    """The SHA-256 of the code. The code itself is shown once, on the Pi."""
    made_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    wrong_tries: Mapped[int] = mapped_column(Integer, default=0)
    """Wrong codes tried while this one was open. At the limit, this code stops working."""
