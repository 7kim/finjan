"""Facts about the pinned xbloom-py library the driver builds on."""

from importlib.metadata import version

XBLOOM_PY_DISTRIBUTION = "xbloom-py"


def xbloom_py_version() -> str:
    """Return the installed xbloom-py version.

    The version is pinned in ``pyproject.toml`` and checked by a test, so an
    update is always a deliberate change (R-12).
    """
    return version(XBLOOM_PY_DISTRIBUTION)
