"""Write or check the OpenAPI document kept in the repo (NFR-25).

Usage::

    python -m finjan.api.openapi docs/api/openapi.json          # write it
    python -m finjan.api.openapi --check docs/api/openapi.json  # exit 1 if it is out of date

``make openapi`` writes it. A test fails when the file and the code differ.
"""

import json
import sys
from pathlib import Path
from typing import Any

from finjan.api.app import openapi_document

DOCUMENT_PATH = Path("docs") / "api" / "openapi.json"
"""Where the document lives, from the repo root."""


def render(document: dict[str, Any]) -> str:
    """The document as the repo keeps it: two-space JSON with a final newline."""
    return json.dumps(document, indent=2, ensure_ascii=False) + "\n"


def main(argv: list[str] | None = None) -> int:
    """Write the document, or with ``--check`` say whether the file is up to date."""
    args = sys.argv[1:] if argv is None else argv
    check = "--check" in args
    paths = [arg for arg in args if arg != "--check"]
    path = Path(paths[0]) if paths else DOCUMENT_PATH
    text = render(openapi_document())
    if check:
        if not path.is_file() or path.read_text(encoding="utf-8") != text:
            print(f"{path} is out of date. Run `make openapi`.", file=sys.stderr)
            return 1
        print(f"{path} is up to date.")
        return 0
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    print(f"Wrote {path}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
