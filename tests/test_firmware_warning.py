"""The firmware warning every surface shows (NFR-07, #20), written once in core."""

from finjan.core.machine import MachineStatus, firmware_warning
from finjan.driver.firmware import TESTED_FIRMWARE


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
