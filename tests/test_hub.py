"""The hub's core actions (#18): what every surface calls. All values are fake."""

import asyncio

import pytest
from sqlalchemy import Engine

import finjan
from finjan.core.errors import ErrorCode, SyncFailedError
from finjan.core.hub import Hub
from finjan.core.machine import MachineStatus, NoMachineDriver
from finjan.core.storage import migrate
from finjan.core.sync import LocalRecipeNotFoundError, SyncResult, SyncTrigger
from tests.fake_hub import FakeSync, seeded_hub


def test_recipes_lists_every_local_copy_with_the_last_sync(engine: Engine) -> None:
    found = seeded_hub(engine).hub.recipes()
    assert [(r.account_recipe_id, r.brewable) for r in found.recipes] == [
        ("r-1", True),
        ("r-2", False),
    ]
    assert found.last_sync is not None
    assert found.last_sync.ok


def test_recipes_before_the_first_sync(engine: Engine) -> None:
    migrate(engine)
    hub = Hub(
        engine, FakeSync(SyncResult("hakim", SyncTrigger.ON_DEMAND, ok=True)), NoMachineDriver()
    )
    found = hub.recipes()
    assert (found.recipes, found.last_sync) == ([], None)


def test_recipe_reads_one_local_copy(engine: Engine) -> None:
    assert seeded_hub(engine).hub.recipe("r-1").name == "House omni"


def test_missing_recipe_has_its_code(engine: Engine) -> None:
    with pytest.raises(LocalRecipeNotFoundError) as caught:
        seeded_hub(engine).hub.recipe("nope")
    assert caught.value.code == ErrorCode.RECIPE_NOT_FOUND
    assert "nope" in caught.value.message


def test_sync_now_returns_what_the_sync_did(engine: Engine) -> None:
    result = asyncio.run(seeded_hub(engine).hub.sync_now())
    assert (result.ok, result.trigger, result.unchanged) == (True, SyncTrigger.ON_DEMAND, 2)


def test_failed_sync_now_raises_sync_failed_with_the_reason(engine: Engine) -> None:
    seeded = seeded_hub(engine)
    seeded.account.go_offline()
    with pytest.raises(SyncFailedError) as caught:
        asyncio.run(seeded.hub.sync_now())
    assert caught.value.code == ErrorCode.SYNC_FAILED
    assert caught.value.reason == "xBloom couldn't be reached. Check the internet."
    assert caught.value.details == (caught.value.reason,)
    assert len(seeded.hub.recipes().recipes) == 2


def test_failed_sync_with_no_reason_still_says_so(engine: Engine) -> None:
    hub = Hub(
        engine, FakeSync(SyncResult("hakim", SyncTrigger.ON_DEMAND, ok=False)), NoMachineDriver()
    )
    with pytest.raises(SyncFailedError, match="unchanged"):
        asyncio.run(hub.sync_now())


def test_machine_status_before_the_driver_is_wired(engine: Engine) -> None:
    hub = Hub(
        engine, FakeSync(SyncResult("hakim", SyncTrigger.ON_DEMAND, ok=True)), NoMachineDriver()
    )
    assert asyncio.run(hub.machine_status()) == MachineStatus(
        connected=False, firmware=None, busy=False
    )


def test_machine_status_comes_from_the_source(engine: Engine) -> None:
    seeded = seeded_hub(engine)
    assert asyncio.run(seeded.hub.machine_status()).firmware == "V12.0D.500"


def test_info_is_the_hubs_version(engine: Engine) -> None:
    hub = Hub(
        engine, FakeSync(SyncResult("hakim", SyncTrigger.ON_DEMAND, ok=True)), NoMachineDriver()
    )
    assert hub.info().hub_version == finjan.__version__


def test_run_background_runs_the_sync_timer(engine: Engine) -> None:
    sync = FakeSync(SyncResult("hakim", SyncTrigger.ON_DEMAND, ok=True))
    hub = Hub(engine, sync, NoMachineDriver())

    async def run_briefly() -> None:
        task = asyncio.create_task(hub.run_background())
        await sync.timer_started.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(run_briefly())
    assert sync.timer_cancelled
