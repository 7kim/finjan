"""Save or remove one AI key in the existing private TOML file (#67)."""

import tomllib
from pathlib import Path

from finjan.core.secrets.edit import secrets_edit_lock
from finjan.core.secrets.loader import _parse, _read_checked
from finjan.core.secrets.secret import Secret
from finjan.core.secrets.xbloom import _replace, _toml


def save_ai_key(path: Path, name: str, key: Secret | None) -> None:
    """Set ``name`` in the ``[ai]`` table, or take it out when ``key`` is None."""
    with secrets_edit_lock(path):
        document = tomllib.loads(_read_checked(path))
        table = document.setdefault("ai", {})
        if key is None:
            table.pop(name, None)
        else:
            table[name] = key.reveal()
        _parse(document, path)
        _replace(path, _toml(document))
