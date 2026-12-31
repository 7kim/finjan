"""Sign phones in and out in the local database (#30, Q-12, decision 0026).

Only hashes of codes and secrets are kept. A code works once, for
:data:`~finjan.core.phones.model.CODE_LIFETIME`, and making a new one ends any
code still open, so there is never more than one code to guess.
"""

import hashlib
import hmac
import secrets
from collections.abc import Callable
from datetime import UTC, datetime

from sqlalchemy import Engine, delete, select, text
from sqlalchemy.orm import Session

from finjan.core.activity import AiName
from finjan.core.errors import PhoneNotFoundError, PhoneNotSignedInError, SignInCodeWrongError
from finjan.core.phones.model import (
    CODE_DIGITS,
    CODE_LIFETIME,
    MAX_WRONG_TRIES,
    SECRET_BYTES,
    Phone,
    PhoneSignIn,
    SignInCode,
)
from finjan.core.profiles import require_profile_with_data
from finjan.core.storage import PhoneRow, PhoneSignInCodeRow, ProfileRow

Clock = Callable[[], datetime]

MAX_SECRET_LENGTH = 128
"""A longer secret can't be one Finjan gave, so it isn't even hashed."""


def _now() -> datetime:
    return datetime.now(UTC)


def _utc(moment: datetime) -> datetime:
    # SQLite keeps no time zone; every time Finjan writes is UTC.
    return moment if moment.tzinfo is not None else moment.replace(tzinfo=UTC)


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _phone(row: PhoneRow) -> Phone:
    return Phone(
        id=row.id,
        profile=row.profile,
        signed_in_at=_utc(row.signed_in_at),
        last_seen_at=_utc(row.last_seen_at),
        ai=None if row.ai is None else AiName(row.ai),
    )


def make_sign_in_code(engine: Engine, profile_id: str, *, clock: Clock = _now) -> SignInCode:
    """A new one-time code that signs one phone in to ``profile_id``.

    Any code still open, for any profile, stops working. The guest has no phone
    of its own (it keeps nothing, Q-03).

    Raises:
        ProfileNotFoundError: No such profile.
        ProfileKeepsNothingError: The guest.
    """
    require_profile_with_data(engine, profile_id)
    code = f"{secrets.randbelow(10**CODE_DIGITS):0{CODE_DIGITS}d}"
    now = clock()
    with Session(engine) as session:
        session.execute(delete(PhoneSignInCodeRow))
        session.add(
            PhoneSignInCodeRow(
                profile=profile_id,
                code_hash=_hash(code),
                made_at=now,
                expires_at=now + CODE_LIFETIME,
                wrong_tries=0,
            )
        )
        session.commit()
    return SignInCode(code=code, profile=profile_id, expires_at=now + CODE_LIFETIME)


def claim_sign_in_code(
    engine: Engine, code: str, *, ai: AiName | None = None, clock: Clock = _now
) -> PhoneSignIn:
    """Sign a phone in with ``code``, which then stops working. With ``ai``, a computer (#247).

    A wrong code counts against the code that is open; after
    :data:`~finjan.core.phones.model.MAX_WRONG_TRIES` wrong tries that code
    stops working too, and the Pi has to make a new one.

    Raises:
        SignInCodeWrongError: No open code matches: mistyped, too old, used, or
            stopped after too many wrong tries.
    """
    now = clock()
    with Session(engine) as session:
        # Lock out other writers before reading the count, so guesses sent at the same
        # time are checked one by one and each wrong one counts (#140).
        session.execute(text("BEGIN IMMEDIATE"))
        open_codes = [
            row
            for row in session.scalars(select(PhoneSignInCodeRow))
            if _utc(row.expires_at) > now and row.wrong_tries < MAX_WRONG_TRIES
        ]
        given = _hash(code)
        match = next((row for row in open_codes if hmac.compare_digest(row.code_hash, given)), None)
        if match is None:
            for row in open_codes:
                row.wrong_tries += 1
            session.commit()
            raise SignInCodeWrongError(open_codes[0].profile if open_codes else None)
        secret = secrets.token_urlsafe(SECRET_BYTES)
        phone = PhoneRow(
            profile=match.profile,
            secret_hash=_hash(secret),
            signed_in_at=now,
            last_seen_at=now,
            ai=ai,
        )
        session.delete(match)
        session.add(phone)
        session.commit()
        return PhoneSignIn(phone=_phone(phone), secret=secret)


def _row_for_secret(session: Session, secret: str | None) -> PhoneRow:
    if not secret or len(secret) > MAX_SECRET_LENGTH:
        raise PhoneNotSignedInError
    row = session.scalars(select(PhoneRow).where(PhoneRow.secret_hash == _hash(secret))).first()
    if row is None:
        raise PhoneNotSignedInError
    return row


def phone_for_secret(engine: Engine, secret: str | None, *, clock: Clock = _now) -> Phone:
    """The phone that holds ``secret``, now marked as just seen.

    Raises :class:`~finjan.core.errors.PhoneNotSignedInError` for no secret, or
    one no signed-in phone holds.
    """
    with Session(engine) as session:
        row = _row_for_secret(session, secret)
        row.last_seen_at = clock()
        session.commit()
        return _phone(row)


def sign_out_phone(engine: Engine, secret: str | None) -> Phone:
    """Sign out the phone that holds ``secret``. Its secret stops working at once.

    Raises :class:`~finjan.core.errors.PhoneNotSignedInError` as :func:`phone_for_secret`.
    """
    with Session(engine) as session:
        row = _row_for_secret(session, secret)
        phone = _phone(row)
        session.delete(row)
        session.commit()
        return phone


def get_phone(engine: Engine, phone_id: int) -> Phone:
    """One signed-in phone. Raises :class:`~finjan.core.errors.PhoneNotFoundError`."""
    with Session(engine) as session:
        row = session.get(PhoneRow, phone_id)
        if row is None:
            raise PhoneNotFoundError(phone_id)
        return _phone(row)


def remove_phone(engine: Engine, phone_id: int) -> Phone:
    """Sign out one phone from the Pi, as for a lost or replaced phone.

    Raises :class:`~finjan.core.errors.PhoneNotFoundError`.
    """
    with Session(engine) as session:
        row = session.get(PhoneRow, phone_id)
        if row is None:
            raise PhoneNotFoundError(phone_id)
        phone = _phone(row)
        session.delete(row)
        session.commit()
        return phone


def list_phones(engine: Engine) -> list[Phone]:
    """Every signed-in phone, in the Pi's profile order, then first signed in first."""
    with Session(engine) as session:
        rows = session.scalars(
            select(PhoneRow)
            .join(ProfileRow, ProfileRow.id == PhoneRow.profile)
            .order_by(ProfileRow.position, PhoneRow.signed_in_at, PhoneRow.id)
        )
        return [_phone(row) for row in rows]
