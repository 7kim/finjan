"""What a signed-in phone is, and the one-time code that signs it in (#30, Q-12)."""

from dataclasses import dataclass
from datetime import datetime, timedelta

from finjan.core.activity import AiName

CODE_DIGITS = 6
"""A sign-in code is this many digits, so the iPhone shows its number pad."""
CODE_LIFETIME = timedelta(minutes=10)
"""How long a sign-in code works after the Pi makes it."""
MAX_WRONG_TRIES = 5
"""Wrong codes tried while a code is open before that code stops working too."""
SECRET_BYTES = 32
"""The size of each phone's own secret, before it is written as text."""


@dataclass(frozen=True)
class Phone:
    """One phone signed in to one profile."""

    id: int
    profile: str
    signed_in_at: datetime
    last_seen_at: datetime
    ai: AiName | None = None
    """The AI this link is for, on a computer (#247). ``None`` for a phone."""


@dataclass(frozen=True)
class SignInCode:
    """A code the Pi shows once, for one phone to sign in to ``profile``."""

    code: str
    profile: str
    expires_at: datetime


@dataclass(frozen=True)
class PhoneSignIn:
    """A phone just signed in, and the secret it keeps from now on.

    The secret is given here once. Finjan keeps only its hash.
    """

    phone: Phone
    secret: str
