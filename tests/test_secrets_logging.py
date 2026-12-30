"""Secrets print as [redacted] in the logs (NFR-10, #13). Every value here is fake."""

import io
import logging
from collections.abc import Iterator

import pytest

from finjan.core.secrets import (
    AiKeys,
    Secret,
    Secrets,
    XBloomLogin,
    install_log_redaction,
    redact,
    uninstall_log_redaction,
)

FAKE_PASSWORD = "fake-xbloom-pass-0001"
FAKE_KEY = "fake-claude-key-0003"

SECRETS = Secrets(
    xbloom={"hakim": XBloomLogin(email="hakim@example.invalid", password=Secret(FAKE_PASSWORD))},
    ai=AiKeys(claude_api_key=Secret(FAKE_KEY)),
)


@pytest.fixture
def log() -> Iterator[tuple[logging.Logger, io.StringIO]]:
    """A logger that writes to a string, with redaction on."""
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(logging.Formatter("%(levelname)s %(message)s"))
    logger = logging.getLogger("finjan.test.redaction")
    logger.addHandler(handler)
    logger.setLevel(logging.DEBUG)
    logger.propagate = False
    install_log_redaction(SECRETS)
    yield logger, stream
    uninstall_log_redaction()
    logger.removeHandler(handler)


def test_logging_a_secret_prints_it_redacted(log: tuple[logging.Logger, io.StringIO]) -> None:
    logger, stream = log
    logger.info("signing in with %s", FAKE_PASSWORD)
    logger.info("key=%(key)s", {"key": FAKE_KEY})
    logger.info(f"oops, an f-string with {FAKE_PASSWORD}")
    output = stream.getvalue()
    assert FAKE_PASSWORD not in output
    assert FAKE_KEY not in output
    assert output.count("[redacted]") == 3


def test_logging_a_secret_object(log: tuple[logging.Logger, io.StringIO]) -> None:
    logger, stream = log
    logger.warning("login %s", SECRETS.xbloom["hakim"])
    logger.warning(Secret(FAKE_KEY))
    output = stream.getvalue()
    assert FAKE_PASSWORD not in output
    assert FAKE_KEY not in output
    assert "hakim@example.invalid" not in output


def test_tracebacks_are_redacted(log: tuple[logging.Logger, io.StringIO]) -> None:
    logger, stream = log
    try:
        raise RuntimeError(f"login failed for password {FAKE_PASSWORD}")
    except RuntimeError:
        logger.exception("sync failed")
    output = stream.getvalue()
    assert "RuntimeError" in output
    assert FAKE_PASSWORD not in output
    assert "[redacted]" in output


def test_stack_info_is_redacted(log: tuple[logging.Logger, io.StringIO]) -> None:
    logger, stream = log
    # The stack shows this source line, which holds the fake value itself.
    logger.info("here", stack_info=True, extra={"note": "fake-xbloom-pass-0001"})
    output = stream.getvalue()
    assert "Stack (most recent call last)" in output
    assert FAKE_PASSWORD not in output
    assert "[redacted]" in output


def test_broken_format_still_redacts(log: tuple[logging.Logger, io.StringIO]) -> None:
    logger, stream = log
    logger.info(f"{FAKE_PASSWORD} %s %s", "only-one")
    output = stream.getvalue()
    assert FAKE_PASSWORD not in output
    assert "only-one" not in output


def test_other_libraries_loggers_are_redacted(log: tuple[logging.Logger, io.StringIO]) -> None:
    _, stream = log
    handler = logging.StreamHandler(stream)
    library = logging.getLogger("xbloom.cloud.fake")
    library.addHandler(handler)
    library.propagate = False
    try:
        library.error("login payload: %s", {"password": FAKE_PASSWORD})
    finally:
        library.removeHandler(handler)
    assert FAKE_PASSWORD not in stream.getvalue()


def test_install_twice_does_not_stack(log: tuple[logging.Logger, io.StringIO]) -> None:
    factory = logging.getLogRecordFactory()
    install_log_redaction(Secrets(ai=AiKeys(gemini_api_key=Secret("fake-gemini-new"))))
    assert logging.getLogRecordFactory() is factory
    logger, stream = log
    logger.info("fake-gemini-new and %s", FAKE_PASSWORD)
    output = stream.getvalue()
    assert "fake-gemini-new" not in output
    # The second install replaces the values, so the old one is no longer known.
    assert FAKE_PASSWORD in output


def test_uninstall_restores_the_factory() -> None:
    before = logging.getLogRecordFactory()
    install_log_redaction(SECRETS)
    assert logging.getLogRecordFactory() is not before
    uninstall_log_redaction()
    assert logging.getLogRecordFactory() is before
    uninstall_log_redaction()  # a second call is harmless
    assert logging.getLogRecordFactory() is before


def test_no_secrets_leaves_records_alone(caplog: pytest.LogCaptureFixture) -> None:
    install_log_redaction(Secrets())
    try:
        with caplog.at_level(logging.INFO):
            logging.getLogger("finjan.test.plain").info("value %s", "kept")
    finally:
        uninstall_log_redaction()
    assert caplog.records[0].args == ("kept",)


def test_redact_text() -> None:
    longer = Secret(FAKE_PASSWORD + "-longer")
    text = f"a {FAKE_PASSWORD}-longer b {FAKE_PASSWORD}"
    assert redact(text, [Secret(FAKE_PASSWORD), longer]) == "a [redacted] b [redacted]"
    assert redact("nothing here", []) == "nothing here"


def test_redact_uses_installed_values() -> None:
    install_log_redaction(SECRETS)
    try:
        assert redact(f"x {FAKE_KEY}") == "x [redacted]"
    finally:
        uninstall_log_redaction()
    assert redact(f"x {FAKE_KEY}") == f"x {FAKE_KEY}"
