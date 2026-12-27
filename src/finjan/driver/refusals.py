"""The machine's refusal codes, read the way the machine's app reads them.

A refused command is answered with its own command code, like an accepted
one; what differs is a 24-bit error field in the reply. The firmware ORs
conditions into that field, so it is read bit by bit, in the order below, and
the first known bit names the reason.

The simulator raises these same codes, so a test that passes against it sees
what the real machine would send. ``tests/test_simulator_refusals.py`` checks
the table still matches the pinned xbloom-py.
"""

from finjan.driver.interface import CommandRefusal

# From xbloom-py (https://github.com/Alshekhi/xbloom-py), release 0.8.0 on PyPI, xbloom/spec.py REFUSAL_BITS, changed  # noqa: E501
REFUSAL_BITS: tuple[tuple[int, CommandRefusal], ...] = (
    (0x000040, CommandRefusal.NO_WATER),
    (0x000800, CommandRefusal.NOT_ON_HOME_SCREEN),
    (0x001000, CommandRefusal.NOT_ON_HOME_SCREEN),
    (0x100000, CommandRefusal.NOT_READY),
    (0x200000, CommandRefusal.RESTORE_INCOMPLETE),
    (0x400000, CommandRefusal.RECIPE_REJECTED),
    *(
        (code, CommandRefusal.MACHINE_BUSY)
        for code in (
            0x000100,
            0x000200,
            0x000400,
            0x004000,
            0x010000,
            0x020000,
            0x040000,
            0x080000,
            0x800000,
        )
    ),
)
"""Each known bit of the refusal field and the reason it carries, in reading order."""

REFUSAL_CODES: dict[CommandRefusal, int] = {
    CommandRefusal.NO_WATER: 0x000040,
    CommandRefusal.NOT_ON_HOME_SCREEN: 0x000800,
    CommandRefusal.NOT_READY: 0x100000,
    CommandRefusal.RESTORE_INCOMPLETE: 0x200000,
    CommandRefusal.RECIPE_REJECTED: 0x400000,
    # The firmware's "not in a state that accepts this command", the one busy
    # code xbloom-py has evidence for.
    CommandRefusal.MACHINE_BUSY: 0x800000,
}
"""The bit the simulator sets for each reason."""


def refusal_for(code: int) -> CommandRefusal | None:
    """The reason a refusal field carries, or None when no known bit is set."""
    for bit, reason in REFUSAL_BITS:
        if code & bit:
            return reason
    return None


def refusals_for(code: int) -> tuple[CommandRefusal, ...]:
    """Every reason the field carries, read bit by bit in the app's order, once each.

    The first is :func:`refusal_for`'s reason. The firmware ORs conditions into
    the field, so a machine short of water and off its standby screen sends
    both (NFR-22, NFR-23), and both are shown.
    """
    found = (reason for bit, reason in REFUSAL_BITS if code & bit)
    return tuple(dict.fromkeys(found))


def refusal_code(*reasons: CommandRefusal) -> int:
    """The refusal field the machine sends when all ``reasons`` hold at once."""
    code = 0
    for reason in reasons:
        code |= REFUSAL_CODES[reason]
    return code
