"""Sync each profile's own xBloom recipes into its own list (FR-12, FR-13, #41).

Every profile linked to an xBloom account gets its own
:class:`~finjan.core.sync.RecipeSyncer`, which signs in with that profile's
login from the Pi-only secrets file, writes the recipes that profile made in
Finjan to that same account (#44), and keeps the recipes under that profile.
The runs are independent: each has its own lock, its own log lines and its
own row in ``recipe_sync_runs``, and one account failing, or hanging, never
stops another's. See ``docs/decisions/0019-brother-xbloom-login.md``.
"""

import asyncio
import logging
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from functools import partial
from pathlib import Path
from typing import NoReturn

from sqlalchemy import Engine
from sqlalchemy.exc import SQLAlchemyError

from finjan.core.errors import NoXBloomAccountError, OwnerSetupInvalidError
from finjan.core.profiles.model import HAKIM
from finjan.core.profiles.store import (
    linked_xbloom_logins,
    require_profile,
    require_profile_with_data,
    set_xbloom_login,
)
from finjan.core.secrets import Secret, Secrets, SecretsError, XBloomLogin, install_log_redaction
from finjan.core.secrets.xbloom import save_xbloom_login
from finjan.core.sync import SYNC_INTERVAL, RecipeSyncer, SyncResult, SyncTrigger
from finjan.core.sync.service import Sleep
from finjan.driver.account import RecipeAccount, RecipeWriter

log = logging.getLogger(__name__)


def _utc_now() -> datetime:
    return datetime.now(UTC)


class ProfileSyncs:
    """The recipe sync for every profile with its own xBloom account.

    The links are read from the database at each run, so a profile linked or
    unlinked while the hub runs is picked up at the next run. A profile whose
    login isn't in the secrets file is left out of the timed runs, with one
    warning, until the hub restarts with it; asking for its sync still records
    the failure, so a screen can say what to add.
    """

    def __init__(  # noqa: PLR0913 - each is a separate thing a test can swap
        self,
        engine: Engine,
        secrets: Secrets,
        account: RecipeAccount,
        *,
        writer: RecipeWriter | None = None,
        secrets_path: Path | None = None,
        interval: timedelta = SYNC_INTERVAL,
        sleep: Sleep = asyncio.sleep,
        now: Callable[[], datetime] = _utc_now,
    ) -> None:
        self._engine = engine
        self._secrets = secrets
        self._secrets_path = secrets_path
        self._profile_locks: dict[str, asyncio.Lock] = {}
        self._account = account
        self._writer = writer
        """Writes each profile's recipes made in Finjan to its own account (#44)."""
        self._interval_s = interval.total_seconds()
        self._sleep = sleep
        self._now = now
        self._syncers: dict[tuple[str, str], RecipeSyncer] = {}
        self._warned_missing: set[tuple[str, str]] = set()

    def _syncer(self, profile: str, login: str) -> RecipeSyncer:
        # One syncer per profile and login, so its lock keeps its runs one at a time.
        key = (profile, login)
        found = self._syncers.get(key)
        if found is None:
            found = RecipeSyncer(
                self._engine,
                self._secrets,
                self._account,
                profile=profile,
                login=login,
                writer=self._writer,
                now=self._now,
            )
            self._syncers[key] = found
        return found

    def busy(self, profile: str) -> bool:
        """True while this profile's recipes are being written or read."""
        lock = self._profile_locks.get(profile)
        return lock is not None and lock.locked()

    async def sync_now(self, profile: str = HAKIM) -> SyncResult:
        """Sync one profile's recipes now, for a person who asked. A failure is returned.

        Raises:
            ProfileNotFoundError: No such profile.
            ProfileKeepsNothingError: The guest.
            NoXBloomAccountError: The profile has no xBloom account linked.
        """
        async with self._profile_locks.setdefault(profile, asyncio.Lock()):
            found = require_profile_with_data(self._engine, profile)
            if found.xbloom_login is None:
                raise NoXBloomAccountError(found.name)
            return await self._syncer(profile, found.xbloom_login).sync_now()

    def has_saved_login(self, slot: str | None) -> bool:
        """Only the configuration state, never the credentials."""
        return slot is not None and slot in self._secrets.xbloom

    async def set_account(self, profile: str, email: str, password: str) -> None:
        """Store the owner's settings, then try one sync without a hub restart."""
        if self._secrets_path is None:
            raise OwnerSetupInvalidError("This hub has no writable secrets file configured.")
        email = email.strip()
        if "@" not in email or not password.strip():
            raise OwnerSetupInvalidError("Enter an xBloom email and password.")
        login = XBloomLogin(email, Secret(password))
        async with self._profile_locks.setdefault(profile, asyncio.Lock()):
            found = require_profile_with_data(self._engine, profile)
            slot = found.xbloom_login or found.id
            others = set(linked_xbloom_logins(self._engine).values()) - {found.xbloom_login}
            if slot in others or any(
                other.email.casefold() == email.casefold()
                for name in others
                if (other := self._secrets.xbloom.get(name)) is not None
            ):
                raise OwnerSetupInvalidError("This xBloom account is linked to another profile.")
            if self._secrets.xbloom.get(slot) != login or found.xbloom_login != slot:
                try:
                    save_xbloom_login(
                        self._secrets_path,
                        slot,
                        login,
                        after_replace=partial(
                            set_xbloom_login, self._engine, profile, slot, replaced=True
                        ),
                    )
                except (OSError, SecretsError, SQLAlchemyError, ValueError):
                    raise OwnerSetupInvalidError(
                        "Finjan couldn't save the xBloom login in its private secrets file."
                    ) from None
                self._secrets.xbloom[slot] = login
                install_log_redaction(self._secrets)
            await self._syncer(profile, slot).sync_now()

    async def _timed_sync(self, profile: str, trigger: SyncTrigger) -> SyncResult | None:
        async with self._profile_locks.setdefault(profile, asyncio.Lock()):
            login = require_profile(self._engine, profile).xbloom_login
            if login is None or not self._has_login(profile, login):
                return None
            return await self._syncer(profile, login).sync_once(trigger)

    async def sync_all(self, trigger: SyncTrigger = SyncTrigger.TIMER) -> list[SyncResult]:
        """One run for every profile with a login in the secrets file, side by side.

        Each run's failure is its own: it is logged and recorded for that
        profile, and the other runs go on.
        """
        try:
            links = linked_xbloom_logins(self._engine)
        except Exception:
            log.exception("Recipe sync: the profiles couldn't be read, so nothing synced")
            return []
        outcomes = await asyncio.gather(
            *(self._timed_sync(profile, trigger) for profile in links), return_exceptions=True
        )
        results: list[SyncResult] = []
        for profile, outcome in zip(links, outcomes, strict=True):
            if isinstance(outcome, BaseException):
                if isinstance(outcome, asyncio.CancelledError):
                    raise outcome
                log.error(
                    "Recipe sync for %s: the run failed: %s",
                    profile,
                    type(outcome).__name__,
                    exc_info=outcome,
                )
            elif outcome is not None:
                results.append(outcome)
        return results

    def _has_login(self, profile: str, login: str) -> bool:
        if login in self._secrets.xbloom:
            return True
        if (profile, login) not in self._warned_missing:
            self._warned_missing.add((profile, login))
            name = require_profile(self._engine, profile).name
            log.warning(
                "Recipe sync for %s is off: the secrets file has no [xbloom.%s] login. "
                "Add it with the email and password, then restart the hub.",
                name,
                login,
            )
        return False

    async def run_on_timer(self) -> NoReturn:
        """Sync every profile at once, then every interval, until cancelled.

        A failed run, for one profile or all, doesn't stop the timer.
        """
        while True:
            try:
                await self.sync_all(SyncTrigger.TIMER)
            except Exception:
                log.exception("Recipe sync: the timed run failed")
            await self._sleep(self._interval_s)
