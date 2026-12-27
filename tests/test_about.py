"""The first trivial core action, and the xbloom-py pin."""

import finjan
from finjan.core.about import hub_info
from finjan.driver.library import xbloom_py_version

# Changing this is an update of xbloom-py, which happens on purpose after a
# test on the machine (R-12, docs/decisions/0003-xbloom-py-pinned-library.md).
PINNED_XBLOOM_PY = "0.8.0"


def test_hub_info_reports_versions() -> None:
    info = hub_info()
    assert info.hub_version == finjan.__version__
    assert info.xbloom_py_version == PINNED_XBLOOM_PY


def test_installed_xbloom_py_is_the_pinned_version() -> None:
    assert xbloom_py_version() == PINNED_XBLOOM_PY
