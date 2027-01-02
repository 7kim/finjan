"""A hub with made-up recipes and fakes, for the API tests. Every value is fake.

The recipes go through the real recipe sync, from a fake account that never
reaches xBloom, so the database holds exactly what a real sync would save.
Brews go through the real brew action and queue, on a simulated xBloom Studio.
"""

import asyncio
import json
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import ClassVar, NoReturn

from sqlalchemy import Engine
from sqlalchemy.orm import Session

from finjan.core.about import HubInfo
from finjan.core.activity import ActivitySource, AiName, Surface
from finjan.core.ai import AiCall, AiConnections, AiMessage, AiReply, AiTool, Builders
from finjan.core.brewing.live import STALE_AFTER_S, LiveBrew
from finjan.core.errors import (
    AiKeyRefusedError,
    AiLimitReachedError,
    AiUnavailableError,
    CoreError,
)
from finjan.core.hub import BrewRequestView, Hub, brew_queue
from finjan.core.machine import MachineStatus
from finjan.core.profiles import ProfileSyncs
from finjan.core.ready import ReadyAnswer, ReadyGate, ReadyItem, SaidBy
from finjan.core.secrets import AiKeys, Secret, Secrets, XBloomLogin
from finjan.core.storage import TankRow, migrate
from finjan.core.sync import SyncResult
from finjan.driver.account import AccountPour, AccountRecipe, AccountUnavailableError
from finjan.driver.shared import NoSharedRecipeError, ShareLinkUnavailableError
from finjan.driver.simulator import SimulatedDriver, SimulatedStudio

FAKE_EMAIL = "hakim@example.invalid"
FAKE_PASSWORD = "fake-xbloom-pass-0001"
SECRETS = Secrets(xbloom={"hakim": XBloomLogin(FAKE_EMAIL, Secret(FAKE_PASSWORD))})
FAKE_INFO = HubInfo(hub_version="0.1.0", xbloom_py_version="0.8.0")
PI = ActivitySource(Surface.PI)
"""Where the tests' actions come from, unless a test says otherwise: the Pi touchscreen."""
FROM_PI = {"Finjan-Surface": "pi"}
"""The header a request from the Pi sends, so the activity log knows where it came from."""
READY = ReadyAnswer(SaidBy.PERSON, frozenset(ReadyItem))
"""A person's ready check answer: beans, filter, water and cup all in place (#28)."""
READY_BODY = {"said_by": "person", "in_place": ["beans", "filter", "water", "cup"]}
"""The same answer as a request body sends it."""

POUR = AccountPour(
    water_ml=240.0,
    temperature=93.0,
    pattern="spiral",
    flow_ml_s=3.0,
    pause_s=0.0,
    agitate_before=False,
    agitate_after=False,
)
BREWABLE = AccountRecipe(
    account_id="r-1",
    name="House omni",
    dripper="omni",
    dose_g=15.0,
    ratio=20.0,
    grind=50.0,
    grinder_speed_rpm=100.0,
    pours=(
        replace(POUR, water_ml=150.0),
        replace(POUR, water_ml=150.0, temperature="boiling point", pause_s=30.0),
    ),
    bypass_water_ml=40.0,
    bypass_temperature="room temperature",
)
NOT_BREWABLE = AccountRecipe(
    account_id="r-2",
    name="Odd one",
    dripper="cup type 9",
    dose_g=float("nan"),
    ratio=16.0,
    grind=12.5,
    grinder_speed_rpm=100.0,
    pours=(replace(POUR, pattern="pattern 7"),),
)


class FakeAccount:
    """Returns its recipes, or raises its error. Never reaches xBloom."""

    def __init__(self, recipes: tuple[AccountRecipe, ...] = (BREWABLE, NOT_BREWABLE)) -> None:
        self.recipes = recipes
        self.error: Exception | None = None

    async def fetch_recipes(self, email: str, password: str) -> list[AccountRecipe]:
        assert (email, password) == (FAKE_EMAIL, FAKE_PASSWORD)
        if self.error is not None:
            raise self.error
        return list(self.recipes)

    def go_offline(self) -> None:
        """Make the next sync fail as if xBloom couldn't be reached."""
        self.error = AccountUnavailableError("xBloom couldn't be reached. Check the internet.")


SHARED_ID = "7G6KCNhtht2+zWbf9U7Vnw=="
"""A made-up share id. :class:`FakeSharedRecipes` has a brewable recipe under it."""
SHARED_LINK = f"https://share-h5.xbloom.com/?id={SHARED_ID}"
"""A made-up xBloom share link, in the shape the xBloom app shares."""
OUTSIDE_ID = "OutsideTheLimits01=="
"""A made-up share id whose recipe is outside the machine's limits."""
UNREADABLE_ID = "CantBeRead0000001=="
"""A made-up share id whose recipe has a setting Finjan can't read."""
GONE_ID = "RemovedFromXBloom1=="
"""A made-up share id xBloom has no recipe for."""
OFFLINE_ID = "XBloomIsOffline001=="
"""A made-up share id for which xBloom can't be reached."""
SHARED = replace(BREWABLE, account_id="901", name="Friend's ring pour")


class FakeSharedRecipes:
    """Shared recipes by share id, from made-up values. Never reaches xBloom."""

    def __init__(self) -> None:
        self.recipes: dict[str, AccountRecipe] = {
            SHARED_ID: SHARED,
            OUTSIDE_ID: replace(SHARED, name="Too strong", dose_g=40.0),
            UNREADABLE_ID: replace(
                SHARED, name="Odd agitation", problems=("pour 1 agitation has the setting 7",)
            ),
        }
        self.asked: list[str] = []

    async def fetch_shared(self, share_id: str) -> AccountRecipe:
        self.asked.append(share_id)
        if share_id == OFFLINE_ID:
            raise ShareLinkUnavailableError("xBloom couldn't be reached (made up).")
        if share_id not in self.recipes:
            raise NoSharedRecipeError("xBloom has no recipe at this link (made up).")
        return self.recipes[share_id]


class FakeMachine:
    """A machine status that the test sets."""

    def __init__(self, status: MachineStatus | None = None) -> None:
        self.status = status or MachineStatus(connected=True, firmware="V12.0D.500", busy=False)

    async def machine_status(self) -> MachineStatus:
        return self.status


class FakeSync:
    """A recipe sync that returns what the test sets, and records the timer."""

    def __init__(self, result: SyncResult) -> None:
        self.result = result
        self.asked: list[str] = []
        self.timer_started = asyncio.Event()
        self.timer_cancelled = False

    async def sync_now(self, profile: str = "hakim") -> SyncResult:
        self.asked.append(profile)
        return self.result

    async def run_on_timer(self) -> NoReturn:
        self.timer_started.set()
        try:
            while True:
                await asyncio.sleep(3600)
        except asyncio.CancelledError:
            self.timer_cancelled = True
            raise


@dataclass
class SeededHub:
    """A hub on a database with one sync done, and the fakes behind it."""

    hub: Hub
    account: FakeAccount
    machine: FakeMachine
    driver: SimulatedDriver
    """The simulated machine the hub brews on. Its status isn't the hub's: that's ``machine``."""
    live: LiveBrew
    """The running brew's live status, on ``driver``'s events (#35)."""
    shares: FakeSharedRecipes
    """The shared recipes the hub reads share links from (#45)."""
    engine: Engine

    @property
    def studio(self) -> SimulatedStudio:
        return self.driver.studio


class FakeAi:
    """An AI that answers any key, but for the few that name the failure they bring (#67).

    A question that names a failure brings it too (#69)."""

    told: ClassVar[list[str | None]] = []
    """The instructions each reply was asked with, the newest last."""

    FAILURES: ClassVar[dict[str, type[CoreError]]] = {
        "fake-refused": AiKeyRefusedError,
        "fake-limit": AiLimitReachedError,
        "fake-down": AiUnavailableError,
    }

    def __init__(self, key: Secret) -> None:
        self.key = key

    async def reply(
        self,
        messages: Sequence[AiMessage],
        *,
        system: str | None = None,
        tools: Sequence[AiTool] = (),
    ) -> AiReply:
        self.told.append(system)
        failure = self.FAILURES.get(self.key.reveal()) or self.FAILURES.get(messages[-1].text)
        if failure is not None:
            raise failure
        said = messages[-1].text
        if tools and said.startswith("{"):
            # A question that is a tool call, as JSON, makes the AI ask for it (#71).
            asked = json.loads(said)
            return AiReply("Here it is.", AiCall(asked["tool"], asked["given"]))
        return AiReply(f"Heard: {said}")


FAKE_AIS: Builders = {AiName.GEMINI: FakeAi, AiName.CLAUDE: FakeAi}


def seeded_hub(
    engine: Engine,
    *,
    stale_after_s: float = STALE_AFTER_S,
    ready: ReadyGate | None = None,
    secrets_path: Path | None = None,
) -> SeededHub:
    """A hub whose database holds one brewable and one not-brewable recipe."""
    migrate(engine)
    account = FakeAccount()
    secrets = replace(SECRETS, xbloom=SECRETS.xbloom.copy(), ai=AiKeys())
    syncer = ProfileSyncs(engine, secrets, account, secrets_path=secrets_path)
    result = asyncio.run(syncer.sync_now())
    assert result.ok, result.error
    machine = FakeMachine()
    shares = FakeSharedRecipes()
    driver = SimulatedDriver()
    live = LiveBrew(driver, stale_after_s=stale_after_s)
    hub = Hub(
        engine=engine,
        sync=syncer,
        machine=machine,
        about=lambda: FAKE_INFO,
        queue=brew_queue(engine, driver, ready=ready),
        live=live,
        shares=shares,
        ai=None if secrets_path is None else AiConnections(secrets, secrets_path, FAKE_AIS),
    )
    return SeededHub(
        hub=hub,
        account=account,
        machine=machine,
        driver=driver,
        live=live,
        shares=shares,
        engine=engine,
    )


def hold_water(seeded: SeededHub, ml: float) -> None:
    """The tank holds ``ml`` now, as if a refill had been seen a few brews ago."""
    with Session(seeded.engine) as session, session.begin():
        session.merge(TankRow(id=1, low=False, ml=ml, at=datetime.now(UTC)))


async def until_asked(hub: Hub, request_id: int, within_s: float = 10) -> None:
    """Wait until a queued brew request's turn has come and it asks for its ready check."""
    async with asyncio.timeout(within_s):
        while hub.brew_request(request_id).ready_check_answer_by is None:
            await asyncio.sleep(0.005)


async def answer_when_asked(
    hub: Hub,
    request_id: int,
    answer: ReadyAnswer = READY,
    source: ActivitySource = PI,
) -> BrewRequestView:
    """Answer a queued brew's ready check once its turn comes, as a person would."""
    await until_asked(hub, request_id)
    return await hub.answer_ready_check(request_id, answer, source=source)
