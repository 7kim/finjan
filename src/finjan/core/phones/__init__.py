"""Phones (Q-12, FR-49): each iPhone knows whose it is, so nobody picks a profile on it.

A phone signs in once, with a six-digit code made on the Pi, and keeps a secret
of its own from then on. It is signed out from the phone itself, or from the
Pi for a lost or replaced phone. See ``docs/decisions/0026-iphone-web-app.md``.
"""

from finjan.core.phones.model import (
    CODE_DIGITS,
    CODE_LIFETIME,
    MAX_WRONG_TRIES,
    Phone,
    PhoneSignIn,
    SignInCode,
)
from finjan.core.phones.network import (
    is_tailnet,
    is_the_pi,
    require_phone_network,
    require_the_pi,
)
from finjan.core.phones.store import (
    claim_sign_in_code,
    get_phone,
    list_phones,
    make_sign_in_code,
    phone_for_secret,
    remove_phone,
    sign_out_phone,
)

__all__ = [
    "CODE_DIGITS",
    "CODE_LIFETIME",
    "MAX_WRONG_TRIES",
    "Phone",
    "PhoneSignIn",
    "SignInCode",
    "claim_sign_in_code",
    "get_phone",
    "is_tailnet",
    "is_the_pi",
    "list_phones",
    "make_sign_in_code",
    "phone_for_secret",
    "remove_phone",
    "require_phone_network",
    "require_the_pi",
    "sign_out_phone",
]
