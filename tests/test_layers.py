"""The layer check (NFR-24) passes on the real code and catches violations.

Each case copies the package to a temporary folder, adds one bad import and
runs ``lint-imports`` with the repo's own contracts against the copy.
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
PACKAGE_DIR = REPO_ROOT / "src" / "finjan"
LINT_IMPORTS = Path(sys.executable).parent / "lint-imports"


def run_layer_check(src_dir: Path) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "PYTHONPATH": str(src_dir)}
    return subprocess.run(
        [str(LINT_IMPORTS), "--no-cache", "--config", str(REPO_ROOT / "pyproject.toml")],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.fixture
def package_copy(tmp_path: Path) -> Path:
    src_dir = tmp_path / "src"
    shutil.copytree(PACKAGE_DIR, src_dir / "finjan", ignore=shutil.ignore_patterns("__pycache__"))
    return src_dir


def test_layer_check_passes_on_the_code(package_copy: Path) -> None:
    result = run_layer_check(package_copy)
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize(
    ("layer", "bad_import"),
    [
        ("api", "import finjan.driver"),
        ("api", "from finjan.driver import library"),
        ("mcp", "import finjan.driver.library"),
        ("api", "import finjan.mcp"),
        ("mcp", "import finjan.api"),
        ("driver", "import finjan.core"),
        ("core", "import xbloom"),
        ("api", "import xbloom.spec"),
        ("core", "import bleak"),
        ("api", "from bleak_retry_connector import establish_connection"),
        ("api", "import finjan.core.secrets"),
        ("mcp", "from finjan.core.secrets import load_secrets"),
        ("api", "from finjan.core.secrets.secret import Secret"),
        ("api", "import finjan.main"),
        ("core", "from finjan.main import main"),
        ("driver", "import finjan.main"),
        ("core", "import fastapi"),
        ("core", "from starlette.requests import Request"),
        ("driver", "import uvicorn"),
    ],
)
def test_layer_check_fails_on_bad_import(package_copy: Path, layer: str, bad_import: str) -> None:
    (package_copy / "finjan" / layer / "_bad_import.py").write_text(f"{bad_import}\n")
    result = run_layer_check(package_copy)
    assert result.returncode != 0, result.stdout
    assert "BROKEN" in result.stdout


@pytest.mark.parametrize(
    ("module", "bad_import"),
    [
        ("xbloom_driver.py", "import xbloom.ble"),
        ("interface.py", "import bleak"),
        ("firmware.py", "from xbloom import spec"),
        ("refusals.py", "from xbloom import spec"),
        ("simulator/studio.py", "import xbloom.ble"),
        ("simulator/driver.py", "import bleak"),
    ],
)
def test_only_the_link_module_touches_bluetooth(
    package_copy: Path, module: str, bad_import: str
) -> None:
    target = package_copy / "finjan" / "driver" / module
    target.write_text(f"{bad_import}\n{target.read_text()}")
    result = run_layer_check(package_copy)
    assert result.returncode != 0, result.stdout
    assert "Only the driver's link module touches Bluetooth BROKEN" in result.stdout
