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
from typing import NoReturn

from sqlalchemy import Engine

from finjan.core.errors import NoXBloomAccountError
from finjan.core.profiles.model import HAKIM
from finjan.core.profiles.store import (
    linked_xbloom_logins,
    require_profile,
    require_profile_with_data,
)
from finjan.core.secrets import Secrets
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
        interval: timedelta = SYNC_INTERVAL,
        sleep: Sleep = asyncio.sleep,
        now: Callable[[], datetime] = _utc_now,
    ) -> None:
        self._engine = engine
        self._secrets = secrets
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

    async def sync_now(self, profile: str = HAKIM) -> SyncResult:
        """Sync one profile's recipes now, for a person who asked. A failure is returned.

        Raises:
            ProfileNotFoundError: No such profile.
            ProfileKeepsNothingError: The guest.
            NoXBloomAccountError: The profile has no xBloom account linked.
        """
        found = require_profile_with_data(self._engine, profile)
        if found.xbloom_login is None:
            raise NoXBloomAccountError(found.name)
        return await self._syncer(profile, found.xbloom_login).sync_now()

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
        syncers = [
            self._syncer(profile, login)
            for profile, login in links.items()
            if self._has_login(profile, login)
        ]
        outcomes = await asyncio.gather(
            *(syncer.sync_once(trigger) for syncer in syncers), return_exceptions=True
        )
        results: list[SyncResult] = []
        for syncer, outcome in zip(syncers, outcomes, strict=True):
            if isinstance(outcome, BaseException):
                if isinstance(outcome, asyncio.CancelledError):
                    raise outcome
                log.error(
                    "Recipe sync for %s: the run failed: %s",
                    syncer.profile,
                    type(outcome).__name__,
                    exc_info=outcome,
                )
                continue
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
