"""Gahwaji's chat, and the cards a person confirms before anything happens (#71, FR-40).

The AI's request to brew or save something ends its turn and becomes a card. The hub keeps
what the card says, so Confirm does exactly what the person saw. There is no other way from
an AI to a change: :func:`~finjan.core.ai.tools.run_tool` and the hub's brew refuse one that
no person confirmed.

Cards live in memory for a quarter of an hour. A restart forgets them, and nothing is lost:
the person asks again.
"""

import asyncio
import contextlib
import secrets
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Literal, cast

from pydantic import TypeAdapter

from finjan.core.activity import ActivitySource, Surface
from finjan.core.ai.chat import CHAT_TIMEOUT_S, chat_instructions
from finjan.core.ai.offline import Command, command_in
from finjan.core.ai.provider import AiCall, AiMessage, AiTool
from finjan.core.ai.tools import (
    TOOLS,
    AddBeansInput,
    AdjustRecipeInput,
    BrewInput,
    RememberTasteInput,
    Result,
    SaveRecipeInput,
    ToolCaller,
    check_input,
    coached,
    one_time_change,
    run_tool,
)
from finjan.core.beans import BagDraft
from finjan.core.beans.model import check_draft
from finjan.core.brewing.brew import BrewNotRunningError
from finjan.core.errors import (
    AiUnavailableError,
    CardClosedError,
    CoreError,
    FieldProblem,
    NoUsualError,
    ToolInputInvalidError,
    UndoTooLateError,
)
from finjan.core.hub import BrewRequestView, Hub, QueueView
from finjan.core.made_recipes import MadeRecipe, XBloomState
from finjan.core.profiles import Profile
from finjan.core.ready import ReadyAnswer
from finjan.core.recipes import Recipe, RecipeSource, check_before_save
from finjan.core.recipes.coach import Adjustment
from finjan.core.recipes.scale import OneTimeChange
from finjan.core.taste import TasteNoteNotFoundError

CARD_LASTS = timedelta(minutes=15)
"""How long a card can be confirmed, and then undone."""
WRITE_AFTER_S = 60.0
"""How long a new recipe stays only in Finjan, so Undo can still take it back whole."""
TRIES = 2
"""A card the hub would refuse goes back to the AI once, to put right or explain."""

OFFERED = tuple(
    AiTool(tool.name, tool.description, tool.schema) for tool in TOOLS.values() if tool.changes
)
"""The chat already tells the AI all that the reading tools would."""


CardAction = Literal["brew", "save_recipe", "add_beans", "remember_taste"]
"""The tools that change something."""


@dataclass
class Card:
    """One thing Gahwaji would do, as the person sees it, and what became of it."""

    id: str
    profile: str
    source: ActivitySource
    tool: CardAction
    given: Mapping[str, Any]
    """What the AI asked for, run as it stands on Confirm."""
    expires_at: datetime
    recipe_id: str | None = None
    """The recipe to brew."""
    recipe: Recipe | None = None
    """What would be brewed, or saved."""
    change: OneTimeChange | None = None
    """Set when the brew has another dose and ratio for this one cup."""
    changes: MadeRecipe | None = None
    """The recipe that would be changed, as it was when the card was made."""
    adjusts: Adjustment | None = None
    """The one setting the coach would change in it, or in a copy of it (#92)."""
    bag: BagDraft | None = None
    note: str | None = None
    """What would be remembered."""
    then_brew: bool = False
    """A recipe to brew once it is saved and in xBloom (#76)."""
    next: "Card | None" = None
    """The brew's own card, once it is."""
    key: str | None = None
    """The one Confirm this card took. Another one is refused."""
    result: Result | None = None


@dataclass(frozen=True)
class ChatReply:
    text: str
    card: Card | None = None
    did: Literal["stopped", "nothing_to_stop", "next"] | None = None
    """What the Pi answered by itself (#90). The app has the words for it."""
    queue: QueueView | None = None
    """With ``next``: who is brewing and who waits."""


@dataclass(frozen=True)
class Confirmed:
    """What Confirm did."""

    brew: BrewRequestView | None = None
    can_undo: bool = False
    next: Card | None = None
    """The brew a "save it and brew it" card goes on with, once the recipe is in xBloom."""


class Gahwaji:
    """The assistant, on top of the hub."""

    def __init__(self, hub: Hub) -> None:
        self._hub = hub
        self._cards: dict[str, Card] = {}
        self._writes: set[asyncio.Task[object]] = set()

    async def chat(self, secret: str | None, messages: Sequence[AiMessage]) -> ChatReply:
        """Answer the person this phone belongs to (#69, FR-37), with a card for an action.

        The AI in use is told this person's own data and what the household shares. Finjan
        keeps none of the conversation.

        A fixed command, such as "brew my usual", is answered here with no AI (#90), so it
        works offline. Only "stop" changes something: the person typed it, and it can't wait.

        Raises:
            NoUsualError, RecipeNotBrewableError, BrewNotStoppedError: A command that can't be.
            AiNotConnectedError: No AI has a key saved.
            AiKeyRefusedError, AiLimitReachedError, AiUnavailableError: The AI didn't answer.
        """
        _, profile = self._hub.this_phone(secret)
        recipes = self._hub.profile_recipes(profile.id).recipes
        names = {recipe.account_recipe_id: recipe.name for recipe in recipes}
        command = command_in(messages[-1].text, names)
        if command is not None:
            return await self._do(command, secret, profile)
        ai, provider = self._hub.ai_in_use()
        system = chat_instructions(self._hub.chat_facts(profile.id))
        source = ActivitySource(Surface.GAHWAJI, ai)
        talk = list(messages)
        try:
            async with asyncio.timeout(CHAT_TIMEOUT_S):
                for _ in range(TRIES):
                    reply = await provider.reply(talk, system=system, tools=OFFERED)
                    if reply.call is None:
                        return ChatReply(reply.text)
                    try:
                        card = self.propose(profile.id, source, reply.call)
                    except CoreError as error:
                        why = "; ".join((error.message, *error.details))
                        talk += [
                            AiMessage("assistant", reply.text or "[Finjan card: asked for]"),
                            AiMessage(
                                "user",
                                f"[Finjan card: not shown, the hub would refuse it. {why}] Put it "
                                "right and ask for it again, or tell the person why it can't be "
                                "done.",
                            ),
                        ]
                    else:
                        return ChatReply(reply.text, card)
        except TimeoutError:
            pass
        raise AiUnavailableError

    async def _do(self, command: Command, secret: str | None, profile: Profile) -> ChatReply:
        """Answer a fixed command. No AI takes part, so the log names the iPhone alone."""
        source = ActivitySource(Surface.IPHONE)
        if command.do == "next":
            return ChatReply("", did="next", queue=self._hub.brew_queue())
        if command.do == "stop":
            running = self._hub.brew_queue().running
            if running is None or running.brew is None or running.request.profile != profile.id:
                return ChatReply("", did="nothing_to_stop")
            try:
                await self._hub.stop_brew_from_this_phone(secret, running.brew.id, source=source)
            except BrewNotRunningError:  # it ended by itself just now
                return ChatReply("", did="nothing_to_stop")
            return ChatReply("", did="stopped")
        recipe_id = command.recipe_id
        if recipe_id is None:
            usual = self._hub.usual_recipe(profile.id)
            if usual is None:
                raise NoUsualError(profile.name)
            recipe_id = usual.account_recipe_id
        call = AiCall("brew", {"recipe_id": recipe_id})
        return ChatReply("", self.propose(profile.id, source, call))

    def propose(self, profile: str, source: ActivitySource, call: AiCall) -> Card:
        """A card for what was asked, once the hub's own checks would take it."""
        tool, given = check_input(call.tool, call.given)
        adjusts = None
        if isinstance(given, AdjustRecipeInput):
            # From here it is an ordinary save of exactly the recipe on the card, with its Undo.
            save, adjusts = coached(self._hub, profile, given)
            call = AiCall("save_recipe", TypeAdapter(SaveRecipeInput).dump_python(save))
            tool, given = check_input(call.tool, call.given)
        now = self._hub.now()
        card = Card(
            id=secrets.token_urlsafe(16),
            profile=profile,
            source=source,
            tool=cast("CardAction", tool.name),
            given=call.given,
            expires_at=now + CARD_LASTS,
            adjusts=adjusts,
        )
        match given:
            case BrewInput():
                found = self._hub.one_time_recipe(
                    profile, given.recipe_id, given.dose_g, given.ratio
                )
                if found.problems:
                    raise ToolInputInvalidError([FieldProblem("recipe", p) for p in found.problems])
                card.recipe_id, card.recipe = given.recipe_id, found.recipe
                card.change = one_time_change(given)
            case SaveRecipeInput():
                card.recipe = check_before_save(given.recipe, RecipeSource.AI).recipe
                card.then_brew = given.then_brew
                if given.made_id is not None:
                    card.changes = self._hub.made_recipe(profile, given.made_id)
            case AddBeansInput():
                card.bag = check_draft(given.bag, now.date())
            case RememberTasteInput():
                card.note = self._hub.check_taste_note(profile, given.note)
            case _:
                raise ToolInputInvalidError([FieldProblem("tool", "it is told this already")])
        self._cards = {kept.id: kept for kept in self._cards.values() if kept.expires_at > now}
        self._cards[card.id] = card
        return card

    def _card(self, secret: str | None, card_id: str) -> Card:
        """This phone's person's own open card. Anyone else's reads as closed."""
        _, profile = self._hub.this_phone(secret)
        card = self._cards.get(card_id)
        if card is None or card.profile != profile.id or card.expires_at <= self._hub.now():
            raise CardClosedError
        return card

    async def confirm(
        self,
        secret: str | None,
        card_id: str,
        key: str | None = None,
        ready: ReadyAnswer | None = None,
    ) -> Confirmed:
        """Do what the card says, because its person tapped Confirm.

        ``ready`` is the person's ready check answer, for a brew. A repeat with the same
        ``key`` gives the same answer and does nothing new, and so does one with no key once
        a Confirm was taken. A Confirm the hub refused leaves
        the card open, so the person can put the cup in and try again.

        Raises:
            CardClosedError: The card is gone, used, or its recipe changed since.
            And everything the tool's hub action raises.
        """
        card = self._card(secret, card_id)
        key = key or card.key or secrets.token_urlsafe(16)
        if card.key not in {None, key}:
            raise CardClosedError
        if card.result is not None and card.tool != "brew":
            return await self._go_on(card) if card.then_brew else Confirmed(can_undo=True)
        if card.changes is not None:
            now = self._hub.made_recipe(card.profile, card.changes.id)
            if now.changed_at != card.changes.changed_at:
                raise CardClosedError
        card.key = key
        caller = ToolCaller(card.profile, card.source, key, ready, confirmed=True)
        try:
            result = await run_tool(self._hub, caller, card.tool, card.given)
        except CoreError:
            # Only a refusal frees the card. After anything else the brew may have started.
            if card.result is None:
                card.key = None
            raise
        card.result = result
        card.expires_at = self._hub.now() + CARD_LASTS
        if card.tool == "brew":
            return Confirmed(brew=self._hub.brew_request(result["request_id"]))
        if card.then_brew:
            return await self._go_on(card)
        if card.tool == "save_recipe":
            self._write_to_xbloom(card.profile, 0 if card.changes else WRITE_AFTER_S)
        return Confirmed(can_undo=True)

    async def _go_on(self, card: Card) -> Confirmed:
        """Write the saved recipe to xBloom, and only then offer its brew (#76).

        The brew is a card of its own, so it takes the same ready check, which can't be
        skipped. When the sync fails there is no such card, and nothing can brew.
        """
        assert card.result is not None  # noqa: S101 - only a saved recipe gets here
        if card.next is None:
            synced = await self._hub.write_to_xbloom(card.profile)
            copy = self._hub.made_recipe(card.profile, card.result["made_id"]).xbloom
            # A sync that wrote but didn't read back could leave the old settings to brew.
            if synced is None or not synced.ok or copy.state is not XBloomState.WRITTEN:
                return Confirmed(can_undo=True)
            if card.next is None:  # a repeated tap may have waited for the same sync
                call = AiCall("brew", {"recipe_id": copy.account_recipe_id})
                try:
                    card.next = self.propose(card.profile, card.source, call)
                except CoreError:
                    return Confirmed(can_undo=card.changes is not None)
        return Confirmed(next=card.next)

    async def undo(self, secret: str | None, card_id: str, *, source: ActivitySource) -> None:
        """Take back what a confirmed card saved. A brew is stopped, never undone.

        ``source`` is the person's own tap, so the log says that they undid it.

        Raises:
            CardClosedError: Nothing to undo there.
            UndoTooLateError: It was used, changed or written to xBloom since.
        """
        card = self._card(secret, card_id)
        if card.result is None or card.tool == "brew":
            raise CardClosedError
        if card.tool == "add_beans":
            self._hub.undo_bean_bag(card.result["bag_id"], card.profile, source=source)
        elif card.tool == "remember_taste":
            with contextlib.suppress(TasteNoteNotFoundError):  # deleted from the list already
                self._hub.delete_taste_note(card.profile, card.result["note_id"], source=source)
        elif card.changes is None:
            self._hub.undo_made_recipe(card.profile, card.result["made_id"], source=source)
        else:
            made = self._hub.made_recipe(card.profile, card.changes.id)
            if made.version != card.result["version"]:
                raise UndoTooLateError
            self._hub.restore_recipe_version(
                card.profile, made.id, card.changes.version, source=source
            )
            self._write_to_xbloom(card.profile, 0)
        del self._cards[card.id]

    def _write_to_xbloom(self, profile: str, after_s: float) -> None:
        """Write the save to xBloom, as after a button's save. The sync timer is the backstop."""

        async def write() -> None:
            await asyncio.sleep(after_s)
            await self._hub.write_to_xbloom(profile)

        task = asyncio.create_task(write())
        self._writes.add(task)
        task.add_done_callback(self._writes.discard)
