"""A fake Bluetooth link, so driver tests need no machine and no adapter."""

from collections.abc import Mapping
from dataclasses import dataclass, field

from finjan.driver.link import BleLink, NotificationHandler

TESTED_INFO: Mapping[str, object] = {"cmd": 40521, "fw_version": "V12.0D.500", "model": "J15"}


@dataclass
class LinkScript:
    """How the next link behaves."""

    open_error: BaseException | None = None
    machine_info: Mapping[str, object] | None = field(default_factory=lambda: dict(TESTED_INFO))
    info_error: BaseException | None = None
    close_error: BaseException | None = None


class FakeLink:
    """Behaves like the Bluetooth link, as its script says."""

    def __init__(self, script: LinkScript, on_notification: NotificationHandler) -> None:
        self.script = script
        self.on_notification = on_notification
        self.opened = 0
        self.closed = 0
        self.info_reads = 0
        self._connected = False

    async def open(self) -> None:
        self.opened += 1
        if self.script.open_error is not None:
            raise self.script.open_error
        self._connected = True

    async def close(self) -> None:
        self.closed += 1
        self._connected = False
        if self.script.close_error is not None:
            raise self.script.close_error

    @property
    def is_connected(self) -> bool:
        return self._connected

    async def read_machine_info(self, timeout_s: float) -> Mapping[str, object] | None:
        self.info_reads += 1
        if self.script.info_error is not None:
            raise self.script.info_error
        return self.script.machine_info

    def drop(self) -> None:
        """The link drops, as when the machine is switched off."""
        self._connected = False

    async def notify(self, decoded: Mapping[str, object]) -> None:
        """The machine sends a notification."""
        await self.on_notification(decoded)


class FakeLinkFactory:
    """Makes fake links from a list of scripts, then from the default script."""

    def __init__(self, *scripts: LinkScript) -> None:
        self.scripts = list(scripts)
        self.links: list[FakeLink] = []

    def __call__(self, on_notification: NotificationHandler) -> BleLink:
        script = self.scripts.pop(0) if self.scripts else LinkScript()
        link = FakeLink(script, on_notification)
        self.links.append(link)
        return link

    @property
    def open_links(self) -> list[FakeLink]:
        return [link for link in self.links if link.is_connected]
