"""Update one xBloom login in the existing private TOML file."""

import os
import tempfile
import tomllib
from collections.abc import Callable
from pathlib import Path
from typing import Any

from finjan.core.secrets.edit import secrets_edit_lock
from finjan.core.secrets.loader import _parse, _read_checked
from finjan.core.secrets.model import XBloomLogin
from finjan.core.secrets.setup import toml_string


def _replace(path: Path, text: str) -> None:
    temporary: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent, delete=False
        ) as handle:
            temporary = Path(handle.name)
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def _toml(document: dict[str, Any]) -> str:
    """A checked secrets document as TOML text: the logins first, then the other tables."""
    logins = document.get("xbloom", {})
    tables = [(f"xbloom.{name}", values) for name, values in logins.items()]
    tables.extend((name, values) for name, values in document.items() if name != "xbloom")
    return "\n".join(
        f"[{name}]\n" + "".join(f"{key} = {toml_string(value)}\n" for key, value in values.items())
        for name, values in tables
    )


def save_xbloom_login(
    path: Path, slot: str, login: XBloomLogin, *, after_replace: Callable[[], object]
) -> None:
    """Replace the private file, restoring its previous contents if linking fails."""
    with secrets_edit_lock(path):
        previous = _read_checked(path)
        document = tomllib.loads(previous)
        document.setdefault("xbloom", {})[slot] = {
            "email": login.email,
            "password": login.password.reveal(),
        }
        _parse(document, path)
        _replace(path, _toml(document))
        try:
            after_replace()
        except Exception:
            _replace(path, previous)
            raise
