"""The real driver's commands: load, start and stop, on a fake Bluetooth link (#11)."""

import asyncio
from collections.abc import AsyncIterator, Mapping

import pytest

from finjan.driver.brew_events import ENJOY
from finjan.driver.interface import (
    CommandRefusal,
    EventKind,
    LinkState,
    MachineEvent,
    MachineNoReplyError,
    MachineRefusedError,
    MachineState,
    NothingLoadedError,
    RecipeFormatError,
    RecipeNotSupportedError,
)
from finjan.driver.link import LinkNoReplyError, NotificationHandler
from finjan.driver.recipe import BrewPlan
from finjan.driver.xbloom_driver import XBloomDriver
from tests.fake_link import FakeLink, FakeLinkFactory, LinkScript
from tests.sim_helpers import RECIPE

NO_WATER = 0x000040
NOT_ON_HOME = 0x000800
BUSY = 0x800000


async def drain(stream: AsyncIterator[MachineEvent]) -> list[MachineEvent]:
    """Every event ``stream`` has heard so far."""
    events: list[MachineEvent] = []
    while True:
        try:
            events.append(await asyncio.wait_for(anext(stream), 0.01))
        except TimeoutError:
            return events


def brew_events(events: list[MachineEvent]) -> list[MachineEvent]:
    return [event for event in events if event.kind is not EventKind.MACHINE_NOTICE]


# --- Load and start are separate steps --------------------------------------------


def test_load_and_start_are_separate_steps_each_acknowledged() -> None:
    factory = FakeLinkFactory()

    async def scenario() -> None:
        driver = XBloomDriver(factory)
        await driver.load_recipe(RECIPE)
        link = factory.links[0]
        assert link.sent == ["load_recipe"]
        assert link.plans[0].water_ml == 225.0
        # The loaded recipe keeps the link open until it is started.
        assert link.is_connected
        await driver.start()
        assert link.sent == ["load_recipe", "start"]
        assert driver.status().machine_state is MachineState.BUSY
        assert len(factory.links) == 1

    asyncio.run(scenario())


def test_start_with_nothing_loaded_sends_nothing() -> None:
    factory = FakeLinkFactory()

    async def scenario() -> None:
        driver = XBloomDriver(factory)
        with pytest.raises(NothingLoadedError):
            await driver.start()
        assert factory.links == []

    asyncio.run(scenario())


def test_a_malformed_recipe_fails_before_the_link_opens() -> None:
    factory = FakeLinkFactory()

    async def scenario() -> None:
        driver = XBloomDriver(factory)
        with pytest.raises(RecipeFormatError, match="dose"):
            await driver.load_recipe({"pours": []})
        with pytest.raises(RecipeNotSupportedError, match="bypass"):
            await driver.load_recipe({**RECIPE, "bypass": {"water_ml": 50, "temperature": 93}})
        assert factory.links == []

    asyncio.run(scenario())


def test_a_loaded_recipe_lets_the_link_go_when_no_start_comes() -> None:
    factory = FakeLinkFactory()

    async def scenario() -> None:
        driver = XBloomDriver(factory, loaded_hold_s=0.01)
        stream = driver.events()
        await driver.load_recipe(RECIPE)
        await asyncio.sleep(0.05)
        assert not factory.links[0].is_connected
        assert driver.status().link is LinkState.DISCONNECTED
        assert EventKind.DISCONNECTED in [event.kind for event in await drain(stream)]
        with pytest.raises(NothingLoadedError):
            await driver.start()

    asyncio.run(scenario())


def test_a_second_load_replaces_the_first() -> None:
    factory = FakeLinkFactory()

    async def scenario() -> None:
        driver = XBloomDriver(factory)
        await driver.load_recipe(RECIPE)
        await driver.load_recipe({**RECIPE, "name": "Second"})
        await driver.start()
        assert [plan.name for plan in factory.links[0].plans] == ["Hakim's usual", "Second"]

    asyncio.run(scenario())


# --- One start for each loaded recipe (#116) ----------------------------------------


class SlowStartLink(FakeLink):
    """A link whose start waits for its answer, as the real one does."""

    async def send_start(self, timeout_s: float) -> None:
        await asyncio.sleep(0.02)
        await super().send_start(timeout_s)


def test_two_starts_at_once_send_one_and_keep_the_running_brew() -> None:
    links: list[FakeLink] = []

    def make(on_notification: NotificationHandler) -> FakeLink:
        links.append(SlowStartLink(LinkScript(), on_notification))
        return links[-1]

    async def scenario() -> None:
        driver = XBloomDriver(make)
        await driver.load_recipe(RECIPE)
        first, second = await asyncio.gather(driver.start(), driver.start(), return_exceptions=True)
        assert first is None
        assert isinstance(second, NothingLoadedError)
        assert links[0].sent == ["load_recipe", "start"]
        assert links[0].is_connected
        assert driver.status().machine_state is MachineState.BUSY

    asyncio.run(scenario())


def test_a_start_during_a_brew_is_refused_and_the_brew_is_still_followed() -> None:
    factory = FakeLinkFactory()

    async def scenario() -> None:
        driver = XBloomDriver(factory)
        await driver.load_recipe(RECIPE)
        await driver.start()
        await driver.load_recipe({**RECIPE, "name": "Second"})
        link = factory.links[0]
        # Were the start sent, the busy machine would refuse it.
        link.script.refuse["start"] = BUSY
        with pytest.raises(MachineRefusedError) as caught:
            await driver.start()
        assert caught.value.reason is CommandRefusal.MACHINE_BUSY
        assert link.sent == ["load_recipe", "start", "load_recipe"]
        assert link.is_connected
        stream = driver.events()
        await link.notify({"cmd": ENJOY})
        assert EventKind.BREW_FINISHED in [event.kind for event in await drain(stream)]

    asyncio.run(scenario())


def test_a_recipe_lost_with_the_link_is_not_started_on_a_new_one() -> None:
    factory = FakeLinkFactory()

    async def scenario() -> None:
        driver = XBloomDriver(factory)
        await driver.load_recipe(RECIPE)
        factory.links[0].drop()
        with pytest.raises(NothingLoadedError):
            await driver.start()
        assert all("start" not in link.sent for link in factory.links)
        assert factory.open_links == []

    asyncio.run(scenario())


# --- Refusals are decoded bit by bit ---------------------------------------------


def test_a_refusal_is_read_bit_by_bit_with_the_water_needed() -> None:
    factory = FakeLinkFactory(LinkScript(refuse={"load_recipe": NO_WATER | NOT_ON_HOME}))

    async def scenario() -> None:
        driver = XBloomDriver(factory)
        with pytest.raises(MachineRefusedError) as caught:
            await driver.load_recipe(RECIPE)
        err = caught.value
        assert err.command == "load_recipe"
        assert err.code == 0x000840
        assert err.reason is CommandRefusal.NO_WATER
        assert err.reasons == (CommandRefusal.NO_WATER, CommandRefusal.NOT_ON_HOME_SCREEN)
        assert err.water_needed_ml == 225.0
        assert "this recipe needs 225 ml" in str(err)
        assert "about 270 ml left" in str(err)
        assert "standby screen" in str(err)
        # Nothing waits for start, so the link is let go.
        assert not factory.links[0].is_connected

    asyncio.run(scenario())


LOW = {"cmd": 40521, "fw_version": "V12.0D.530", "water_enough": 0}
ENOUGH = {**LOW, "water_enough": 1}


@pytest.mark.parametrize("how", ["silent", "unexplained"])
def test_a_recipe_not_taken_with_a_low_tank_is_about_water(how: str) -> None:
    script = LinkScript(machine_info=LOW)
    getattr(script, how).add("load_recipe")
    factory = FakeLinkFactory(script)

    async def scenario() -> None:
        with pytest.raises(MachineRefusedError) as caught:
            await XBloomDriver(factory).load_recipe(RECIPE)
        assert caught.value.reasons == (CommandRefusal.NO_WATER,)
        assert caught.value.water_needed_ml == 225.0
        assert factory.links[0].sent == ["load_recipe"]  # never re-sent

    asyncio.run(scenario())


def test_without_a_low_reading_water_is_not_blamed() -> None:
    async def load(script: LinkScript) -> None:
        await XBloomDriver(FakeLinkFactory(script)).load_recipe(RECIPE)

    for info in (ENOUGH, None):
        with pytest.raises(MachineNoReplyError):
            asyncio.run(load(LinkScript(machine_info=info, silent={"load_recipe"})))
        with pytest.raises(MachineRefusedError, match="without saying why") as caught:
            asyncio.run(load(LinkScript(machine_info=info, unexplained={"load_recipe"})))
        assert caught.value.reasons == (CommandRefusal.COMMAND_ERROR,)


def test_a_silent_start_may_have_brewed_so_a_low_tank_changes_nothing() -> None:
    factory = FakeLinkFactory(LinkScript(machine_info=LOW, silent={"start"}))

    async def scenario() -> None:
        driver = XBloomDriver(factory)
        await driver.load_recipe(RECIPE)
        with pytest.raises(MachineNoReplyError):
            await driver.start()

    asyncio.run(scenario())


def test_a_link_that_dropped_during_the_load_is_not_about_water() -> None:
    class Dropping(FakeLink):
        async def send_recipe(self, plan: BrewPlan, timeout_s: float) -> None:
            self.drop()
            raise LinkNoReplyError("bypass+dose")

    async def scenario() -> None:
        driver = XBloomDriver(lambda heard: Dropping(LinkScript(machine_info=LOW), heard))
        with pytest.raises(MachineNoReplyError):
            await driver.load_recipe(RECIPE)

    asyncio.run(scenario())


def test_off_the_standby_screen_asks_to_go_back_to_standby() -> None:
    factory = FakeLinkFactory(LinkScript(refuse={"start": NOT_ON_HOME}))

    async def scenario() -> None:
        driver = XBloomDriver(factory)
        await driver.load_recipe(RECIPE)
        with pytest.raises(MachineRefusedError) as caught:
            await driver.start()
        assert caught.value.reasons == (CommandRefusal.NOT_ON_HOME_SCREEN,)
        assert caught.value.water_needed_ml is None
        assert str(caught.value) == (
            "The xBloom Studio isn't on its standby screen. Go back to standby and try again."
        )
        # The recipe is still loaded, so the person can go to standby and start it.
        assert factory.links[0].is_connected

    asyncio.run(scenario())


def test_a_refusal_with_no_known_bit_reads_as_busy() -> None:
    factory = FakeLinkFactory(LinkScript(refuse={"stop": 0}))

    async def scenario() -> None:
        driver = XBloomDriver(factory)
        with pytest.raises(MachineRefusedError) as caught:
            await driver.stop()
        assert caught.value.reason is CommandRefusal.MACHINE_BUSY

    asyncio.run(scenario())


def test_a_water_refusal_marks_the_tank_low() -> None:
    factory = FakeLinkFactory(LinkScript(refuse={"load_recipe": NO_WATER}))

    async def scenario() -> None:
        driver = XBloomDriver(factory)
        heard: list[bool] = []
        driver.hear_water(heard.append)
        await driver.connect()
        with pytest.raises(MachineRefusedError):
            await driver.load_recipe(RECIPE)
        assert driver.status().water_low is True
        assert True not in heard  # it isn't the switch's own reading, so no refill follows it

    asyncio.run(scenario())


# --- Never a retry (NFR-04) ---------------------------------------------------------


@pytest.mark.parametrize("command", ["load_recipe", "start", "stop"])
def test_an_unanswered_command_is_reported_and_never_resent(command: str) -> None:
    factory = FakeLinkFactory(LinkScript(silent={command}))

    async def scenario() -> None:
        driver = XBloomDriver(factory)
        if command != "load_recipe":
            await driver.load_recipe(RECIPE)
        send = {
            "load_recipe": lambda: driver.load_recipe(RECIPE),
            "start": driver.start,
            "stop": driver.stop,
        }[command]
        with pytest.raises(MachineNoReplyError) as caught:
            await send()
        assert caught.value.command == command
        assert "Check the machine before trying again" in str(caught.value)
        sent = [name for link in factory.links for name in link.sent]
        assert sent.count(command) == 1

    asyncio.run(scenario())


def test_an_unanswered_start_keeps_no_recipe_for_a_second_start() -> None:
    factory = FakeLinkFactory(LinkScript(silent={"start"}))

    async def scenario() -> None:
        driver = XBloomDriver(factory)
        await driver.load_recipe(RECIPE)
        with pytest.raises(MachineNoReplyError):
            await driver.start()
        with pytest.raises(NothingLoadedError):
            await driver.start()
        assert factory.links[0].sent == ["load_recipe", "start"]
        assert not factory.links[0].is_connected

    asyncio.run(scenario())


def test_a_refused_command_is_not_resent() -> None:
    factory = FakeLinkFactory(LinkScript(refuse={"start": BUSY}))

    async def scenario() -> None:
        driver = XBloomDriver(factory)
        await driver.load_recipe(RECIPE)
        with pytest.raises(MachineRefusedError):
            await driver.start()
        assert factory.links[0].sent == ["load_recipe", "start"]

    asyncio.run(scenario())


# --- The brew ------------------------------------------------------------------------


async def notify_all(factory: FakeLinkFactory, *notes: Mapping[str, object]) -> None:
    for note in notes:
        await factory.links[-1].notify(note)


def test_a_brew_streams_events_and_lets_the_link_go_when_it_ends() -> None:
    factory = FakeLinkFactory()

    async def scenario() -> None:
        driver = XBloomDriver(factory)
        stream = driver.events()
        await driver.load_recipe(RECIPE)
        await driver.start()
        await notify_all(
            factory,
            {"cmd": 40523, "water_ml": 0.0},
            {"cmd": 40507},
            {"cmd": 40510, "pour_index": 0},
            {"cmd": 40523, "water_ml": 30.0},
            {"cmd": 20501, "weight_g": 28.5},
            {"cmd": 8108, "temperature_c": 80},
            {"cmd": 40512},
        )
        kinds = [event.kind for event in brew_events(await drain(stream))]
        assert kinds == [
            EventKind.CONNECTED,
            EventKind.FIRMWARE,
            EventKind.WATER,
            EventKind.TIME_LEFT,
            EventKind.GRINDER_RAN,
            EventKind.WATERING_STARTED,
            EventKind.POUR,
            EventKind.WATER,
            EventKind.TIME_LEFT,
            EventKind.WEIGHT,
            EventKind.BREW_FINISHED,
            EventKind.DISCONNECTED,
        ]
        assert driver.status().link is LinkState.DISCONNECTED

    asyncio.run(scenario())


def test_temperature_is_only_ever_the_recipes_target() -> None:
    factory = FakeLinkFactory()

    async def scenario() -> None:
        driver = XBloomDriver(factory)
        stream = driver.events()
        await driver.load_recipe(RECIPE)
        await driver.start()
        await notify_all(factory, {"cmd": 8108, "temperature_c": 80})
        await notify_all(factory, {"cmd": 40510, "pour_index": 0})
        events = brew_events(await drain(stream))
        pours = [event.detail for event in events if event.kind is EventKind.POUR]
        assert pours == [{"pour": 1, "pours": 3, "target_temperature": 93.0}]
        # The knob reading is passed on as a notice only, never as a reading.
        assert all("temperature_c" not in event.detail for event in events)
        assert not hasattr(driver.status(), "temperature")

    asyncio.run(scenario())


def test_stop_works_during_a_brew() -> None:
    factory = FakeLinkFactory()

    async def scenario() -> None:
        driver = XBloomDriver(factory)
        stream = driver.events()
        await driver.load_recipe(RECIPE)
        await driver.start()
        await notify_all(factory, {"cmd": 40510, "pour_index": 1})
        await driver.stop()
        events = brew_events(await drain(stream))
        stopped = [event for event in events if event.kind is EventKind.BREW_STOPPED]
        assert [event.detail for event in stopped] == [{"pour": 2, "by": "finjan"}]
        assert factory.links[0].sent == ["load_recipe", "start", "stop"]
        assert not factory.links[0].is_connected
        assert driver.status().machine_state is None

    asyncio.run(scenario())


def test_a_refused_stop_leaves_the_brew_running() -> None:
    factory = FakeLinkFactory(LinkScript(refuse={"stop": BUSY}))

    async def scenario() -> None:
        driver = XBloomDriver(factory)
        await driver.load_recipe(RECIPE)
        await driver.start()
        with pytest.raises(MachineRefusedError):
            await driver.stop()
        assert driver.status().machine_state is MachineState.BUSY
        assert factory.links[0].is_connected

    asyncio.run(scenario())


def test_a_dropped_link_ends_the_brew_it_can_no_longer_hear() -> None:
    factory = FakeLinkFactory()

    async def scenario() -> None:
        driver = XBloomDriver(factory)
        stream = driver.events()
        await driver.load_recipe(RECIPE)
        await driver.start()
        factory.links[0].drop()
        assert driver.status().link is LinkState.DISCONNECTED
        assert EventKind.LINK_LOST in [event.kind for event in await drain(stream)]
        with pytest.raises(NothingLoadedError):
            await driver.start()

    asyncio.run(scenario())


def test_a_dropped_link_also_drops_a_waiting_recipe() -> None:
    factory = FakeLinkFactory()

    async def scenario() -> None:
        driver = XBloomDriver(factory)
        await driver.load_recipe(RECIPE)
        factory.links[0].drop()
        driver.status()
        with pytest.raises(NothingLoadedError):
            await driver.start()

    asyncio.run(scenario())


# --- The low-water switch ------------------------------------------------------------


def test_the_low_water_switch_sets_the_status_and_sends_an_event() -> None:
    factory = FakeLinkFactory(
        LinkScript(machine_info={"cmd": 40521, "fw_version": "V12.0D.500", "water_enough": 1})
    )

    async def scenario() -> None:
        driver = XBloomDriver(factory)
        stream = driver.events()
        status = await driver.connect()
        assert status.water_low is False
        await factory.links[0].notify({"cmd": 40522, "water_enough": 0})
        await factory.links[0].notify({"cmd": 40522, "water_enough": 0})
        assert driver.status().water_low is True
        levels = [e.detail for e in await drain(stream) if e.kind is EventKind.WATER_LEVEL]
        assert levels == [{"low": True}]

    asyncio.run(scenario())


def test_an_unknown_water_reading_leaves_the_status_unknown() -> None:
    factory = FakeLinkFactory()

    async def scenario() -> None:
        driver = XBloomDriver(factory)
        status = await driver.connect()
        assert status.water_low is None
        await factory.links[0].notify({"cmd": 40522, "water_enough": 7})
        assert driver.status().water_low is None

    asyncio.run(scenario())


def test_disconnect_keeps_the_link_while_a_brew_runs() -> None:
    factory = FakeLinkFactory()

    async def scenario() -> None:
        driver = XBloomDriver(factory)
        await driver.connect()
        await driver.load_recipe(RECIPE)
        await driver.start()
        await driver.disconnect()
        assert factory.links[0].is_connected
        await factory.links[0].notify({"cmd": 40512})
        assert not factory.links[0].is_connected

    asyncio.run(scenario())
