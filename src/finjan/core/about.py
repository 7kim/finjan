"""A first core action: describe the running hub."""

from dataclasses import dataclass

import finjan
from finjan.driver.library import xbloom_py_version


@dataclass(frozen=True)
class HubInfo:
    """What the hub reports about itself."""

    hub_version: str
    xbloom_py_version: str


def hub_info() -> HubInfo:
    """Return the hub's version and the xbloom-py version it runs on."""
    return HubInfo(hub_version=finjan.__version__, xbloom_py_version=xbloom_py_version())
