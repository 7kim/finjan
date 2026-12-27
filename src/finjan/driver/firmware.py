"""Firmware awareness (NFR-07): log the machine's firmware and warn on an untested one."""

import logging

TESTED_FIRMWARE = "V12.0D.500"
"""The firmware xbloom-py and the other reused tools were tested on (spec, NFR-07)."""

log = logging.getLogger("finjan.driver.firmware")


def is_tested_firmware(version: str) -> bool:
    """True when ``version`` is the firmware Finjan was tested on."""
    return version.strip() == TESTED_FIRMWARE


def check_firmware(version: str | None) -> bool | None:
    """Log the firmware version and warn when it isn't the tested one.

    Returns True for the tested firmware, False for any other, and None when
    the machine did not report a version.
    """
    if version is None:
        log.warning(
            "The xBloom Studio did not report its firmware version, so Finjan can't check it is %s",
            TESTED_FIRMWARE,
        )
        return None
    version = version.strip()
    log.info("xBloom Studio firmware: %s", version)
    if is_tested_firmware(version):
        return True
    log.warning(
        "The xBloom Studio runs firmware %s, but Finjan was tested on %s. "
        "Brews may be refused or behave differently.",
        version,
        TESTED_FIRMWARE,
    )
    return False
