"""Write the recipes made in Finjan to their maker's xBloom account (FR-13, #44).

A recipe made or changed in Finjan waits to be written until a write of its
newest save works. Each sync run of a profile writes that profile's waiting
recipes first, then reads the account, so the recipe comes back as a synced
copy on the brew list in the same run. A write that fails leaves the recipe
as it is in Finjan, logs why, keeps the reason on the recipe and is tried
again at the next run. See ``docs/decisions/0041-write-made-recipes-to-xbloom.md``.
"""

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from finjan.core.secrets import redact
from finjan.core.storage import MadeRecipeRow, SyncedRecipeRow
from finjan.core.sync.convert import account_recipe_from
from finjan.core.sync.local import recipe_from_json
from finjan.driver.account import AccountError, RecipeToWrite, RecipeWriter, WriteOutcome

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class WriteRun:
    """What one run's writes did."""

    written: int = 0
    failed: int = 0


@dataclass(frozen=True)
class _Waiting:
    recipe_id: int
    name: str
    save: int
    """The save being written, as counted in ``saves``."""
    write: RecipeToWrite


def _waiting(engine: Engine, profile: str) -> list[_Waiting]:
    """The profile's recipes whose newest save isn't in its account yet, oldest change first."""
    with Session(engine) as session:
        gone = set(
            session.scalars(
                select(SyncedRecipeRow.account_recipe_id).where(
                    SyncedRecipeRow.profile == profile,
                    SyncedRecipeRow.in_account.is_(False),
                )
            )
        )
        rows = session.scalars(
            select(MadeRecipeRow)
            .where(MadeRecipeRow.profile == profile)
            .order_by(MadeRecipeRow.changed_at, MadeRecipeRow.id)
        )
        waiting: list[_Waiting] = []
        for row in rows:
            if row.xbloom_written_save == row.saves:
                continue
            # A recipe someone deleted in the xBloom app is added again as a new one.
            account_id = None if row.xbloom_recipe_id in gone else row.xbloom_recipe_id
            recipe = recipe_from_json(row.recipe)
            waiting.append(
                _Waiting(
                    recipe_id=row.id,
                    name=row.name,
                    save=row.saves,
                    write=RecipeToWrite(
                        key=row.id, recipe=account_recipe_from(recipe), account_id=account_id
                    ),
                )
            )
        return waiting


def _save_outcomes(
    engine: Engine,
    waiting: Sequence[_Waiting],
    outcomes: dict[object, WriteOutcome],
    now: datetime,
) -> None:
    with Session(engine) as session, session.begin():
        for item in waiting:
            row = session.get(MadeRecipeRow, item.recipe_id)
            outcome = outcomes.get(item.recipe_id)
            if row is None or outcome is None:
                continue
            if outcome.account_id is not None:
                # Kept even when the recipe changed meanwhile, so its next write
                # changes this recipe in the account rather than adding another.
                row.xbloom_recipe_id = outcome.account_id
            if outcome.ok:
                if row.saves == item.save:
                    row.xbloom_written_save = item.save
                    row.xbloom_write_error = None
                    row.xbloom_write_failed_at = None
                row.xbloom_written_at = now
            elif row.saves == item.save:
                row.xbloom_write_error = redact(outcome.error or "")
                row.xbloom_write_failed_at = now


async def write_waiting_recipes(  # noqa: PLR0913 - each is a separate thing the run passes in
    engine: Engine,
    writer: RecipeWriter,
    profile: str,
    email: str,
    password: str,
    *,
    now: datetime,
) -> WriteRun:
    """Write every waiting recipe of the profile to its account. Never raises.

    Each failure is logged and saved on its recipe, and the recipe waits for
    the next run. Nothing about the recipe itself changes in Finjan.
    """
    try:
        waiting = _waiting(engine, profile)
    except Exception:
        log.exception("Writing recipes to xBloom for %s: they couldn't be read", profile)
        return WriteRun()
    if not waiting:
        return WriteRun()

    keys = [item.write.key for item in waiting]
    try:
        # The password leaves Finjan here, on its way to xBloom.
        answers = await writer.write_recipes(email, password, [item.write for item in waiting])
    except AccountError as error:
        answers = [
            WriteOutcome(item.write.key, item.write.account_id, str(error)) for item in waiting
        ]
    except Exception as error:
        log.exception("Writing recipes to xBloom for %s: unexpected error", profile)
        reason = f"Unexpected error: {type(error).__name__}."
        answers = [WriteOutcome(item.write.key, item.write.account_id, reason) for item in waiting]
    outcomes = {answer.key: answer for answer in answers if answer.key in keys}
    for item in waiting:
        if item.write.key not in outcomes:
            outcomes[item.write.key] = WriteOutcome(
                item.write.key, item.write.account_id, "xBloom gave no answer for this recipe."
            )

    try:
        _save_outcomes(engine, waiting, outcomes, now)
    except Exception:
        log.exception("Writing recipes to xBloom for %s: the outcome couldn't be saved", profile)

    written = failed = 0
    for item in waiting:
        outcome = outcomes[item.write.key]
        if outcome.ok:
            written += 1
            log.info(
                "Wrote recipe %r (#%d) to the xBloom account of %s",
                item.name,
                item.recipe_id,
                profile,
            )
        else:
            failed += 1
            log.warning(
                "Recipe %r (#%d) couldn't be written to the xBloom account of %s: %s "
                "It stays in Finjan and is tried again at the next sync.",
                item.name,
                item.recipe_id,
                profile,
                outcome.error,
            )
    return WriteRun(written=written, failed=failed)
