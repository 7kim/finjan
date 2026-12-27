"""The driver logs the firmware on connect and warns when it isn't V12.0D.500 (NFR-07)."""

import asyncio
import logging

import pytest

from finjan.driver.firmware import TESTED_FIRMWARE, check_firmware, is_tested_firmware
from finjan.driver.xbloom_driver import XBloomDriver
from tests.fake_link import FakeLinkFactory, LinkScript

FIRMWARE_LOGGER = "finjan.driver.firmware"


def test_the_tested_firmware_is_v12_0d_500() -> None:
    assert TESTED_FIRMWARE == "V12.0D.500"


@pytest.mark.parametrize(
    ("version", "tested"),
    [("V12.0D.500", True), (" V12.0D.500 ", True), ("V12.0D.410", False), ("V13.0A.100", False)],
)
def test_is_tested_firmware(version: str, tested: bool) -> None:
    assert is_tested_firmware(version) is tested


def test_the_tested_firmware_is_logged_without_a_warning(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.INFO, logger=FIRMWARE_LOGGER):
        assert check_firmware("V12.0D.500") is True
    assert "V12.0D.500" in caplog.text
    assert not [r for r in caplog.records if r.levelno >= logging.WARNING]


def test_other_firmware_is_logged_with_a_warning(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.INFO, logger=FIRMWARE_LOGGER):
        assert check_firmware("V12.0D.410") is False
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 1
    assert "V12.0D.410" in warnings[0].getMessage()
    assert "V12.0D.500" in warnings[0].getMessage()


def test_a_missing_version_is_warned_about(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.WARNING, logger=FIRMWARE_LOGGER):
        assert check_firmware(None) is None
    assert "did not report its firmware" in caplog.text


def test_connect_warns_about_untested_firmware(caplog: pytest.LogCaptureFixture) -> None:
    factory = FakeLinkFactory(LinkScript(machine_info={"cmd": 40521, "fw_version": "V12.0D.410"}))

    async def scenario() -> None:
        driver = XBloomDriver(factory)
        with caplog.at_level(logging.INFO, logger=FIRMWARE_LOGGER):
            status = await driver.connect()
        assert status.firmware_version == "V12.0D.410"
        assert status.firmware_tested is False

    asyncio.run(scenario())
    assert "Finjan was tested on V12.0D.500" in caplog.text


@pytest.mark.parametrize(
    "script",
    [
        LinkScript(machine_info=None),  # no status reply in time
        LinkScript(machine_info={"cmd": 40521}),  # a reply without a version
        LinkScript(machine_info={"cmd": 40521, "fw_version": 12}),  # not a string
        LinkScript(info_error=RuntimeError("handshake failed")),
    ],
)
def test_connect_survives_an_unread_firmware(script: LinkScript) -> None:
    factory = FakeLinkFactory(script)

    async def scenario() -> None:
        driver = XBloomDriver(factory)
        status = await driver.connect()
        assert status.firmware_version is None
        assert status.firmware_tested is None
        assert len(factory.open_links) == 1  # the link stays usable

    asyncio.run(scenario())


def test_the_firmware_is_read_once_per_link() -> None:
    factory = FakeLinkFactory()

    async def scenario() -> None:
        driver = XBloomDriver(factory)
        await driver.connect()
        async with driver.session():
            pass
        await driver.disconnect()
        async with driver.session():
            pass

    asyncio.run(scenario())
    assert [link.info_reads for link in factory.links] == [1, 1]
