"""The real link's Bluetooth frames: what goes to the machine and what comes back (#11).

There is no Bluetooth here: a fake stands in for bleak's client under
xbloom-py's, so the frames are exactly the bytes the machine would get. The
frames sent are pinned below. They are xbloom-py 0.8.0's own brew frames, which
its authors matched against captures of the machine's app; the replies and
notifications are built in the machine's frame layout (``58 02 07``, command
code, length, status byte, payload, CRC16-Kermit). The real brew on the
machine (#11's last test, Hakim's) checks them against the machine itself.
"""

import asyncio
import struct
from collections.abc import Callable, Mapping

import pytest

from finjan.driver.brew_events import BrewTracker
from finjan.driver.interface import EventKind
from finjan.driver.link import (
    COMMAND_ERROR,
    START_FRAME,
    STOP_FRAME,
    LinkNoReplyError,
    LinkRefusedError,
    XBloomLink,
    load_frames,
)
from finjan.driver.recipe import plan_recipe
from tests.sim_helpers import RECIPE

# The frames for tests/sim_helpers.RECIPE: 15 g, grind 30 at 100 rpm, Omni,
# pours of 45, 90 and 90 ml at 93 C and 3 ml/s, with 30 s and 10 s pauses.
BYPASS_DOSE = "580101a61f180000000100000000000000000f00000050fd"
SET_CUP = "580101a81f14000000010000dc420000b44221a1"
RECIPE_FRAME = "580101411f2700000001182d5d0200e200641e5a5d0200f600001e5a5d02000000001e1e960078"
EXECUTE = "580101421f0c000000017fcf"
BREW_STOP = "580101479e0c00000001553e"


def crc16_kermit(data: bytes) -> int:
    crc = 0
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = (crc >> 1) ^ 0x8408 if crc & 1 else crc >> 1
    return crc


def machine_frame(code: int, payload: bytes = b"") -> bytes:
    """A frame the machine sends, in its layout."""
    body = bytes([0x58, 0x02, 0x07]) + struct.pack("<HI", code, 12 + len(payload)) + b"\xc1"
    body += payload
    return body + struct.pack("<H", crc16_kermit(body))


def accepted(code: int) -> bytes:
    return machine_frame(code, bytes(4))


def refused(code: int, field: int) -> bytes:
    """A refusal: a 16-byte payload with the 24-bit field at bytes 12-14."""
    return machine_frame(code, bytes(12) + field.to_bytes(3, "big") + b"\x00")


Answer = Callable[[int], bytes | None]


class FakeBleakClient:
    """Stands in for bleak's client: records writes, answers with the machine's frames."""

    def __init__(self, answer: Answer = accepted) -> None:
        self.answer = answer
        self.written: list[bytes] = []
        self.services = None
        self.is_connected = True
        self._callback: Callable[[object, bytes], None] | None = None

    async def start_notify(self, _uuid: str, callback: Callable[[object, bytes], None]) -> None:
        self._callback = callback

    async def write_gatt_char(self, _uuid: str, data: bytes, response: bool = False) -> None:
        self.written.append(bytes(data))
        reply = self.answer(data[3] | (data[4] << 8))
        if reply is not None:
            asyncio.get_running_loop().call_soon(self.send, reply)

    async def disconnect(self) -> None:
        self.is_connected = False

    def send(self, data: bytes) -> None:
        """The machine sends a notification."""
        assert self._callback is not None, "nothing subscribed"
        self._callback(None, data)


class Heard:
    def __init__(self) -> None:
        self.notes: list[Mapping[str, object]] = []

    async def __call__(self, decoded: Mapping[str, object]) -> None:
        self.notes.append(decoded)


def link_with(fake: FakeBleakClient) -> tuple[XBloomLink, Heard]:
    heard = Heard()
    link = XBloomLink("XBLOOM TEST", heard)
    link._client._client = fake  # type: ignore[assignment]  # in place of Bluetooth
    return link, heard


def hexes(frames: list[bytes]) -> list[str]:
    return [frame.hex() for frame in frames]


PLAN = plan_recipe(RECIPE)


def test_the_frames_match_the_pinned_examples() -> None:
    assert [(step, frame.hex()) for step, frame in load_frames(PLAN)] == [
        ("bypass+dose", BYPASS_DOSE),
        ("set_cup", SET_CUP),
        ("recipe", RECIPE_FRAME),
    ]
    assert START_FRAME.hex() == EXECUTE
    assert STOP_FRAME.hex() == BREW_STOP


def test_loading_sends_each_frame_once_after_the_last_was_accepted() -> None:
    fake = FakeBleakClient()
    link, _ = link_with(fake)
    asyncio.run(link.send_recipe(PLAN, timeout_s=1.0))
    assert hexes(fake.written) == [BYPASS_DOSE, SET_CUP, RECIPE_FRAME]


def test_start_and_stop_are_one_frame_each() -> None:
    fake = FakeBleakClient()
    link, _ = link_with(fake)

    async def scenario() -> None:
        await link.send_start(timeout_s=1.0)
        await link.send_stop(timeout_s=1.0)

    asyncio.run(scenario())
    assert hexes(fake.written) == [EXECUTE, BREW_STOP]


def test_a_refusal_carries_the_raw_field_and_nothing_more_is_sent() -> None:
    fake = FakeBleakClient(lambda code: refused(code, 0x000840) if code == 8104 else accepted(code))
    link, _ = link_with(fake)
    with pytest.raises(LinkRefusedError) as caught:
        asyncio.run(link.send_recipe(PLAN, timeout_s=1.0))
    assert caught.value.step == "set_cup"
    assert caught.value.code == 0x000840
    assert hexes(fake.written) == [BYPASS_DOSE, SET_CUP]


def test_a_refused_start_is_sent_once() -> None:
    fake = FakeBleakClient(lambda code: refused(code, 0x800000))
    link, _ = link_with(fake)
    with pytest.raises(LinkRefusedError) as caught:
        asyncio.run(link.send_start(timeout_s=1.0))
    assert caught.value.code == 0x800000
    assert hexes(fake.written) == [EXECUTE]


def test_an_unanswered_frame_is_never_resent() -> None:
    fake = FakeBleakClient(lambda _code: None)
    link, _ = link_with(fake)
    with pytest.raises(LinkNoReplyError) as caught:
        asyncio.run(link.send_start(timeout_s=0.05))
    assert caught.value.step == "execute"
    assert hexes(fake.written) == [EXECUTE]


def test_an_unanswered_frame_logs_what_the_machine_said(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr("finjan.driver.link.LATE_REPLY_S", 0.05)
    link, _ = link_with(FakeBleakClient(lambda _code: None))

    async def scene() -> None:
        link._client.note_reply(machine_frame(40521))  # the status reply, with the serial number
        link._client.note_reply(machine_frame(8023))
        with pytest.raises(LinkNoReplyError):
            await link.send_start(timeout_s=0.02)
        link._client.note_reply(machine_frame(8002))  # late
        await asyncio.sleep(0.1)

    asyncio.run(scene())
    [line] = [r.getMessage() for r in caplog.records if "No answer to" in r.getMessage()]
    assert "'execute'" in line
    before, late = line.split("send: ")[1].split(", ")
    assert before == f"-0.0 8023 {machine_frame(8023).hex()}"
    assert late.startswith("+")
    assert late.endswith(f" 8002 {machine_frame(8002).hex()}")
    assert "40521" not in line


def test_an_unanswered_recipe_frame_stops_the_load() -> None:
    fake = FakeBleakClient(lambda code: None if code == 8001 else accepted(code))
    link, _ = link_with(fake)
    with pytest.raises(LinkNoReplyError, match="recipe"):
        asyncio.run(link.send_recipe(PLAN, timeout_s=0.05))
    assert hexes(fake.written) == [BYPASS_DOSE, SET_CUP, RECIPE_FRAME]


def test_an_error_answer_is_a_refusal_without_a_reason() -> None:
    fake = FakeBleakClient(lambda _code: machine_frame(COMMAND_ERROR))
    link, _ = link_with(fake)
    with pytest.raises(LinkRefusedError) as caught:
        asyncio.run(link.send_recipe(PLAN, timeout_s=0.05))
    assert (caught.value.step, caught.value.unexplained) == ("bypass+dose", True)
    assert hexes(fake.written) == [BYPASS_DOSE]
    # An old error isn't taken for the answer to the next command.
    fake.answer = lambda _code: None
    with pytest.raises(LinkNoReplyError):
        asyncio.run(link.send_start(timeout_s=0.05))


def test_a_refusal_with_an_unreadable_field_reads_as_zero() -> None:
    def answer(code: int) -> bytes:
        # A known bit, then a second reply with no field that overwrites the kept one.
        return refused(code, 0x000040)

    fake = FakeBleakClient(answer)
    link, _ = link_with(fake)
    original = link._client.note_reply

    def forget_after(frame: bytes) -> None:
        original(frame)
        link._client.replies.clear()

    link._client.note_reply = forget_after  # type: ignore[method-assign]
    with pytest.raises(LinkRefusedError) as caught:
        asyncio.run(link.send_stop(timeout_s=1.0))
    assert caught.value.code == 0


def test_brew_notifications_decode_into_brew_events() -> None:
    fake = FakeBleakClient()
    link, heard = link_with(fake)
    brew = BrewTracker()

    async def scenario() -> None:
        await link.send_start(timeout_s=1.0)
        brew.begin(PLAN)
        for frame in (
            machine_frame(40507),
            machine_frame(40510, struct.pack("<I", 0)),
            machine_frame(40523, struct.pack("<f", 30000.0)),
            machine_frame(20501, struct.pack("<f", 28.5)),
            machine_frame(40512),
        ):
            fake.send(frame)
        await asyncio.sleep(0.05)

    asyncio.run(scenario())
    notes = [note for note in heard.notes if note["cmd"] != 8002]
    assert notes == [
        {"cmd": 40507},
        {"cmd": 40510, "pour_index": 0},
        {"cmd": 40523, "water_ml": 30.0},
        {"cmd": 20501, "weight_g": 28.5},
        {"cmd": 40512},
    ]
    events = [event for note in notes for event in brew.feed(note)]
    assert [event.kind for event in events] == [
        EventKind.GRINDER_RAN,
        EventKind.WATERING_STARTED,
        EventKind.POUR,
        EventKind.WATER,
        EventKind.TIME_LEFT,
        EventKind.WEIGHT,
        EventKind.BREW_FINISHED,
    ]


def test_the_low_water_switch_decodes_from_its_frame() -> None:
    fake = FakeBleakClient()
    link, heard = link_with(fake)

    async def scenario() -> None:
        await link.send_stop(timeout_s=1.0)
        fake.send(machine_frame(40522, struct.pack("<I", 0)))
        await asyncio.sleep(0.05)

    asyncio.run(scenario())
    assert {"cmd": 40522, "water_enough": 0} in heard.notes
