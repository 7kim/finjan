"""A hub to open the phone app on: a simulated machine, made-up data, a temporary database.

The browser test starts it (``web/playwright.config.ts``). To look at the app by hand::

    uv run python -m tests.phone_hub 8000

Requests from this computer count as the Pi's own, so a test makes its own sign-in code. A
test that is a phone says so with ``X-Forwarded-For``, which uvicorn trusts from this computer.
"""

import sys
import tempfile
from pathlib import Path

import uvicorn

from finjan.api.app import create_app
from finjan.core.storage import create_db_engine
from tests.fake_hub import seeded_hub


def main() -> None:
    port = int(sys.argv[1])
    with tempfile.TemporaryDirectory() as folder:
        engine = create_db_engine(Path(folder) / "finjan.sqlite3")
        app = create_app(seeded_hub(engine).hub, run_background=False)
        uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")


if __name__ == "__main__":
    main()
