"""The refusal codes match the pinned xbloom-py, so the simulator refuses like the machine."""

import pytest
from xbloom import spec

from finjan.driver.interface import BrewErrorReason, CommandRefusal, MachineRefusedError
from finjan.driver.refusals import REFUSAL_BITS, REFUSAL_CODES, refusal_code, refusal_for


def test_the_table_matches_xbloom_py() -> None:
    assert [(bit, reason.value) for bit, reason in REFUSAL_BITS] == list(spec.REFUSAL_BITS)


WITH_A_CODE = [reason for reason in CommandRefusal if reason is not CommandRefusal.COMMAND_ERROR]
"""The machine gives no code with a command error (#224)."""


def test_every_reason_xbloom_py_knows_is_a_command_refusal() -> None:
    assert {reason for _, reason in spec.REFUSAL_BITS} == {r.value for r in WITH_A_CODE}


def test_each_reason_has_a_code_that_reads_back_as_it() -> None:
    assert set(REFUSAL_CODES) == set(WITH_A_CODE)
    for reason, code in REFUSAL_CODES.items():
        assert refusal_for(code) is reason
        assert spec.refusal_for(code) == reason.value


@pytest.mark.parametrize(
    "code",
    [0x000040, 0x400040, 0x000800 | 0x800000, 0x001000, 0x100000, 0x300000, 0x000100, 0xFFFFFF],
)
def test_refusal_for_reads_bits_in_the_same_order_as_xbloom_py(code: int) -> None:
    reason = refusal_for(code)
    assert reason is not None
    assert reason.value == spec.refusal_for(code)


def test_a_field_with_no_known_bit_is_no_refusal() -> None:
    assert refusal_for(0) is None
    assert refusal_for(0x000001) is None
    assert spec.refusal_for(0x000001) is None


def test_refusal_code_ors_the_reasons_together() -> None:
    code = refusal_code(CommandRefusal.RECIPE_REJECTED, CommandRefusal.NO_WATER)
    assert code == 0x400040
    # Water comes first in the reading order, as on the machine.
    assert refusal_for(code) is CommandRefusal.NO_WATER
    assert refusal_code() == 0


def test_brew_error_reasons_are_the_machine_faults() -> None:
    assert {status for status, _ in spec.FAULTS.values()} == {r.value for r in BrewErrorReason}


@pytest.mark.parametrize("reason", WITH_A_CODE)
def test_every_refusal_has_a_plain_message(reason: CommandRefusal) -> None:
    error = MachineRefusedError("start", reason, REFUSAL_CODES[reason])
    assert error.command == "start"
    assert error.reason is reason
    assert error.code == REFUSAL_CODES[reason]
    assert str(error).startswith("The xBloom Studio")
