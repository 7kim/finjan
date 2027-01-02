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
from finjan.core.secrets.setup import secrets_text, write_new_secrets_file
from finjan.core.storage import create_db_engine
from tests.fake_hub import FAKE_EMAIL, FAKE_PASSWORD, seeded_hub


def main() -> None:
    port = int(sys.argv[1])
    with tempfile.TemporaryDirectory() as folder:
        engine = create_db_engine(Path(folder) / "finjan.sqlite3")
        secrets = Path(folder) / "secrets.toml"  # the keys and logins a test saves
        write_new_secrets_file(secrets, secrets_text(FAKE_EMAIL, FAKE_PASSWORD))
        hub = seeded_hub(engine, secrets_path=secrets).hub
        app = create_app(hub, run_background=False)
        uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")


if __name__ == "__main__":
    main()
