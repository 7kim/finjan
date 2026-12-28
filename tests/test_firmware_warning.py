"""The firmware warning every surface shows (NFR-07, #20), written once in core."""

import asyncio
from collections.abc import Callable

import pytest

from finjan.core.machine import DriverMachineStatus, MachineStatus, firmware_warning
from finjan.driver.firmware import TESTED_FIRMWARE
from finjan.driver.interface import MachineDriver, MachineHeldError
from finjan.driver.simulator import SimulatedDriver, SimulatedStudio, simulated_link_factory
from finjan.driver.xbloom_driver import XBloomDriver


def test_no_warning_for_the_tested_firmware() -> None:
    assert firmware_warning(TESTED_FIRMWARE) is None
    assert firmware_warning(f" {TESTED_FIRMWARE} ") is None


def test_no_warning_before_the_machine_reports_one() -> None:
    assert firmware_warning(None) is None


def test_another_firmware_names_both_versions() -> None:
    warning = firmware_warning(" V12.0D.410 ")
    assert warning is not None
    assert "V12.0D.410," in warning
    assert TESTED_FIRMWARE in warning


def test_the_machine_status_carries_the_same_warning() -> None:
    status = MachineStatus(connected=True, firmware="V12.0D.410", busy=False)
    assert status.firmware_warning == firmware_warning("V12.0D.410")
    assert (
        MachineStatus(connected=True, firmware=TESTED_FIRMWARE, busy=False).firmware_warning is None
    )


# --- After the link is let go (#132) ------------------------------------------


@pytest.mark.parametrize(
    "make",
    [SimulatedDriver, lambda studio: XBloomDriver(simulated_link_factory(studio))],
    ids=["simulated driver", "real driver"],
)
def test_the_warning_stays_while_the_link_is_down(
    make: Callable[[SimulatedStudio], MachineDriver],
) -> None:
    async def scenario() -> None:
        studio = SimulatedStudio(firmware_version="V12.0D.410")
        driver = make(studio)
        source = DriverMachineStatus(driver)

        async def check(*, connected: bool) -> None:
            status = await source.machine_status()
            assert (status.connected, status.firmware) == (connected, "V12.0D.410")
            assert status.firmware_warning == firmware_warning("V12.0D.410")

        assert (await source.machine_status()).firmware is None  # before the first connect
        await driver.connect()
        await check(connected=True)
        await driver.disconnect()
        await check(connected=False)

        studio.hold_link()
        with pytest.raises(MachineHeldError):
            await driver.connect()
        await check(connected=False)
        studio.release_link()

        await driver.connect()
        studio.drop_link()
        await check(connected=False)

        # The next connect reads it again, so an updated machine stops the warning.
        studio.firmware_version = TESTED_FIRMWARE
        await driver.connect()
        await driver.disconnect()
        status = await source.machine_status()
        assert (status.firmware, status.firmware_warning) == (TESTED_FIRMWARE, None)

    asyncio.run(scenario())
