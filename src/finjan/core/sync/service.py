"""Sync a profile's xBloom recipes into local copies, on a timer and on demand (FR-12, FR-13).

Each run signs in with the profile's login from the secrets file, first writes
the recipes the profile made or changed in Finjan to its account (#44,
``finjan.core.sync.write``), then pulls every recipe, puts each through the
limits check and saves a local copy of each. A recipe that fails the check is
kept, marked as not brewable with the reason. If the run fails, the local
copies stay as they were and the failure is logged. If only part of the account
could be read, that part is saved, nothing is marked as gone, and the run is
recorded as failed with the reason (#120). See
``docs/decisions/0010-recipe-sync.md`` and ``0041-write-made-recipes-to-xbloom.md``.
"""

import asyncio
import json
import logging
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import NoReturn

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from finjan.core.recipes import RecipeRefusedError, check_on_sync_import
from finjan.core.secrets import Secrets, redact
from finjan.core.storage import MadeRecipeRow, RecipeSyncRunRow, SyncedRecipeRow
from finjan.core.sync.convert import recipe_from_account
from finjan.core.sync.local import DEFAULT_PROFILE, recipe_to_json
from finjan.core.sync.write import WriteRun, write_waiting_recipes
from finjan.driver.account import (
    AccountError,
    AccountPartlyReadError,
    AccountRecipe,
    RecipeAccount,
    RecipeWriter,
)

log = logging.getLogger(__name__)

SYNC_INTERVAL = timedelta(minutes=30)
"""How often the timer syncs. The spec sets none; see decision 0010."""


class SyncTrigger(StrEnum):
    """What started a sync run."""

    TIMER = "timer"
    ON_DEMAND = "on demand"


@dataclass(frozen=True)
class SyncResult:
    """What one sync run did."""

    profile: str
    trigger: SyncTrigger
    ok: bool
    error: str | None = None
    """Why the run failed, for a person. ``None`` when it worked.

    A run that read only part of the account is failed too, but has counts:
    what it read is saved (#120)."""
    fetched: int = 0
    added: int = 0
    updated: int = 0
    unchanged: int = 0
    not_brewable: int = 0
    """Recipes from this run that failed the limits check (kept, not brewable)."""
    gone_from_account: int = 0
    """Local copies whose recipe is no longer in the account (kept)."""
    written: int = 0
    """Recipes made in Finjan this run wrote to the account (#44)."""
    write_failed: int = 0
    """Recipes made in Finjan this run couldn't write. They wait for the next run."""


def _utc_now() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True)
class _Checked:
    account_id: str
    name: str
    recipe: dict[str, object]
    brewable: bool
    reason: str | None


def _check(account_recipe: AccountRecipe) -> _Checked:
    recipe = recipe_from_account(account_recipe)
    reasons = list(account_recipe.problems)
    try:
        check_on_sync_import(recipe)
    except RecipeRefusedError as refused:
        reasons.extend(str(violation) for violation in refused.violations)
    return _Checked(
        account_id=account_recipe.account_id,
        name=recipe.name,
        recipe=recipe_to_json(recipe),
        brewable=not reasons,
        reason="; ".join(reasons) if reasons else None,
    )


def _same_json(saved: object, new: object) -> bool:
    # Compare as text: an unreadable value is NaN, which never equals itself.
    return json.dumps(saved, sort_keys=True) == json.dumps(new, sort_keys=True)


def _apply(  # noqa: PLR0913 - the run's parts, and what its writes did
    engine: Engine,
    profile: str,
    trigger: SyncTrigger,
    checked: list[_Checked],
    now: datetime,
    *,
    writes: WriteRun,
    missed: str | None,
) -> SyncResult:
    """Save every recipe in one transaction, so a failure leaves the copies as they were.

    ``missed`` says what couldn't be read of the account. A recipe that isn't in
    ``checked`` may be there then, so none is marked as gone.
    """
    added = updated = unchanged = gone = 0
    with Session(engine) as session, session.begin():
        rows = {
            row.account_recipe_id: row
            for row in session.scalars(
                select(SyncedRecipeRow).where(SyncedRecipeRow.profile == profile)
            )
        }
        ice = {
            made.xbloom_recipe_id: made.recipe["ice_g"]
            for made in session.scalars(
                select(MadeRecipeRow).where(MadeRecipeRow.profile == profile)
            )
            if made.xbloom_recipe_id and made.recipe.get("ice_g")
        }
        for item in checked:
            if item.account_id in ice:  # xBloom has no place for it (#174)
                item.recipe["ice_g"] = ice[item.account_id]
            row = rows.pop(item.account_id, None)
            if row is None:
                session.add(
                    SyncedRecipeRow(
                        profile=profile,
                        account_recipe_id=item.account_id,
                        name=item.name,
                        recipe=item.recipe,
                        brewable=item.brewable,
                        not_brewable_reason=item.reason,
                        in_account=True,
                        first_synced_at=now,
                        last_seen_at=now,
                        changed_at=now,
                    )
                )
                added += 1
                continue
            same = (
                row.name == item.name
                and _same_json(row.recipe, item.recipe)
                and row.brewable == item.brewable
                and row.not_brewable_reason == item.reason
                and row.in_account
            )
            row.last_seen_at = now
            if same:
                unchanged += 1
                continue
            row.name = item.name
            row.recipe = item.recipe
            row.brewable = item.brewable
            row.not_brewable_reason = item.reason
            row.in_account = True
            row.changed_at = now
            updated += 1
        for row in rows.values():
            if row.in_account:
                if missed is not None:
                    continue
                row.in_account = False
                row.changed_at = now
            gone += 1
    return SyncResult(
        profile=profile,
        trigger=trigger,
        ok=missed is None,
        error=missed,
        fetched=len(checked),
        added=added,
        updated=updated,
        unchanged=unchanged,
        not_brewable=sum(1 for item in checked if not item.brewable),
        gone_from_account=gone,
        written=writes.written,
        write_failed=writes.failed,
    )


def _record(engine: Engine, result: SyncResult, started: datetime, finished: datetime) -> None:
    try:
        with Session(engine) as session, session.begin():
            session.add(
                RecipeSyncRunRow(
                    profile=result.profile,
                    trigger=str(result.trigger),
                    started_at=started,
                    finished_at=finished,
                    ok=result.ok,
                    error=result.error,
                    fetched=result.fetched,
                    added=result.added,
                    updated=result.updated,
                    unchanged=result.unchanged,
                    not_brewable=result.not_brewable,
                    gone_from_account=result.gone_from_account,
                    written=result.written,
                    write_failed=result.write_failed,
                )
            )
    except Exception:
        log.exception("Recipe sync for %s: the run couldn't be recorded", result.profile)


def _failed(
    profile: str, trigger: SyncTrigger, error: str, writes: WriteRun | None = None
) -> SyncResult:
    log.warning(
        "Recipe sync for %s failed: %s The local copies are unchanged and still brewable.",
        profile,
        error,
    )
    writes = writes or WriteRun()
    return SyncResult(
        profile=profile,
        trigger=trigger,
        ok=False,
        error=error,
        written=writes.written,
        write_failed=writes.failed,
    )


def _log_result(result: SyncResult, checked: list[_Checked]) -> None:
    for item in checked:
        if not item.brewable:
            log.warning(
                "Recipe sync for %s: %r is kept but can't be brewed: %s",
                result.profile,
                item.name,
                item.reason,
            )
    if result.error is not None:
        log.warning(
            "Recipe sync for %s: %s What was read is saved, and no recipe is marked as gone.",
            result.profile,
            result.error,
        )
    log.info(
        "Recipe sync for %s (%s): %d recipes, %d new, %d changed, %d unchanged, "
        "%d not brewable, %d no longer in the account; %d written to it, %d not written",
        result.profile,
        result.trigger,
        result.fetched,
        result.added,
        result.updated,
        result.unchanged,
        result.not_brewable,
        result.gone_from_account,
        result.written,
        result.write_failed,
    )


Sleep = Callable[[float], Awaitable[None]]


class RecipeSyncer:
    """Runs the sync on a timer and on demand, one run at a time."""

    def __init__(  # noqa: PLR0913 - each is a separate thing a test can swap
        self,
        engine: Engine,
        secrets: Secrets,
        account: RecipeAccount,
        *,
        profile: str = DEFAULT_PROFILE,
        login: str | None = None,
        writer: RecipeWriter | None = None,
        interval: timedelta = SYNC_INTERVAL,
        sleep: Sleep = asyncio.sleep,
        now: Callable[[], datetime] = _utc_now,
    ) -> None:
        self._engine = engine
        self._secrets = secrets
        self._account = account
        self._profile = profile
        self._login = profile if login is None else login
        """The name of the ``[xbloom.<name>]`` login in the secrets file (#41)."""
        self._writer = writer
        """Writes the recipes made in Finjan to the account (#44). None: they wait."""
        self._interval_s = interval.total_seconds()
        self._sleep = sleep
        self._now = now
        self._lock = asyncio.Lock()

    @property
    def profile(self) -> str:
        """The profile whose recipes this syncs."""
        return self._profile

    @property
    def login(self) -> str:
        """The name of the login in the secrets file this signs in with."""
        return self._login

    async def sync_once(self, trigger: SyncTrigger) -> SyncResult:
        """Run one sync, after any run already going. Never raises: a failure is returned."""
        async with self._lock:
            started = self._now()
            result = await self._sync(trigger, started)
            _record(self._engine, result, started, self._now())
            return result

    async def _sync(self, trigger: SyncTrigger, started: datetime) -> SyncResult:
        profile = self._profile
        login = self._secrets.xbloom.get(self._login)
        if login is None:
            return _failed(
                profile,
                trigger,
                f"The secrets file has no xBloom login {self._login} for {profile}. "
                f"Add an [xbloom.{self._login}] table with the email and password, "
                "then restart the hub.",
            )
        writes = WriteRun()
        if self._writer is not None:
            # Written first, so the same run brings each one back as a synced copy.
            writes = await write_waiting_recipes(
                self._engine,
                self._writer,
                profile,
                login.email,
                login.password.reveal(),
                now=started,
            )
        missed: str | None = None
        fetched: Sequence[AccountRecipe]
        try:
            # The password leaves Finjan here, on its way to xBloom.
            fetched = await self._account.fetch_recipes(login.email, login.password.reveal())
        except AccountPartlyReadError as partly:
            fetched, missed = partly.recipes, redact(str(partly))
        except AccountError as error:
            return _failed(profile, trigger, redact(str(error)), writes)
        except Exception as error:
            log.exception("Recipe sync for %s: unexpected error reading the account", profile)
            return _failed(profile, trigger, f"Unexpected error: {type(error).__name__}.", writes)

        # The last copy of a recipe the account lists twice wins.
        by_id = {recipe.account_id: recipe for recipe in fetched}
        try:
            checked = [_check(recipe) for recipe in by_id.values()]
            result = _apply(
                self._engine, profile, trigger, checked, started, writes=writes, missed=missed
            )
        except Exception as error:
            log.exception("Recipe sync for %s: the local copies couldn't be saved", profile)
            return _failed(
                profile, trigger, redact(f"The local copies couldn't be saved: {error}."), writes
            )
        _log_result(result, checked)
        return result

    async def sync_now(self) -> SyncResult:
        """Sync now, for a person who asked. Waits for a run already going, then runs."""
        return await self.sync_once(SyncTrigger.ON_DEMAND)

    async def run_on_timer(self) -> NoReturn:
        """Sync at once, then every interval, until cancelled. A failed run doesn't stop it."""
        while True:
            try:
                await self.sync_once(SyncTrigger.TIMER)
            except Exception:
                log.exception("Recipe sync for %s: the timed run failed", self._profile)
            await self._sleep(self._interval_s)
