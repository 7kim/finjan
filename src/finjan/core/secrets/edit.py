"""Serialize edits to the hub's private secrets file."""

import fcntl
import os
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from finjan.core.secrets.loader import _check_file_info, _check_outside_code_folder


@contextmanager
def secrets_edit_lock(path: Path) -> Iterator[None]:
    """Lock a separate inode so atomic replacement keeps every writer serialized."""
    _check_outside_code_folder(path)
    fd = os.open(
        path.with_name(f".{path.name}.lock"),
        os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK,
        0o600,
    )
    try:
        _check_file_info(os.fstat(fd), path)
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)
