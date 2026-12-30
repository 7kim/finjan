"""Print secrets as ``[redacted]`` in every log line (NFR-10).

The hub swaps in a log record factory, which runs for every record from every
logger, xbloom-py and other libraries included. It formats the message, the
traceback and the stack once, replaces every secret value with
``[redacted]``, and hands the record on with nothing left to format.
"""

import logging
import threading
from collections.abc import Iterable
from typing import Any

from finjan.core.secrets.model import Secrets
from finjan.core.secrets.secret import REDACTED, Secret

_lock = threading.Lock()
_original_factory: Any = None
_values: tuple[str, ...] = ()


def redact(text: str, secrets: Iterable[Secret] | None = None) -> str:
    """Replace every secret value in ``text`` with ``[redacted]``.

    With no ``secrets``, use the ones given to :func:`install_log_redaction`.
    """
    values = _sorted_values(secrets) if secrets is not None else _values
    for value in values:
        text = text.replace(value, REDACTED)
    return text


def install_log_redaction(secrets: Secrets) -> None:
    """Redact every value in ``secrets`` from all log records from now on.

    Calling it again replaces the values; it never stacks.
    """
    global _original_factory, _values  # noqa: PLW0603
    with _lock:
        _values = _sorted_values(
            [*secrets.all_secrets(), *(Secret(login.email) for login in secrets.xbloom.values())]
        )
        if _original_factory is None:
            _original_factory = logging.getLogRecordFactory()
            logging.setLogRecordFactory(_redacting_factory)


def uninstall_log_redaction() -> None:
    """Put the original record factory back. For tests."""
    global _original_factory, _values  # noqa: PLW0603
    with _lock:
        if _original_factory is not None:
            logging.setLogRecordFactory(_original_factory)
        _original_factory = None
        _values = ()


def _sorted_values(secrets: Iterable[Secret]) -> tuple[str, ...]:
    # Longest first, so a secret that contains another is replaced whole.
    return tuple(sorted({s.reveal() for s in secrets}, key=len, reverse=True))


def _redacting_factory(*args: Any, **kwargs: Any) -> logging.LogRecord:  # noqa: ANN401
    record: logging.LogRecord = _original_factory(*args, **kwargs)
    if not _values:
        return record
    try:
        message = record.getMessage()
    except (TypeError, ValueError):
        # A broken format string would make logging print the raw arguments
        # later. Keep only the redacted template instead.
        message = str(record.msg)
    record.msg = redact(message)
    record.args = None
    if record.exc_info and not record.exc_text:
        record.exc_text = redact(logging.Formatter().formatException(record.exc_info))
    if record.stack_info:
        record.stack_info = redact(record.stack_info)
    return record
