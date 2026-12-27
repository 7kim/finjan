"""The secret scan that runs before every backup (#48, NFR-10, NFR-11).

Nothing is committed unless the scan finds nothing. It looks for two things in
every file about to be committed:

- **Every value in the secrets file**, as it is and as SQL text or JSON would
  write it, so a password that ended up in the database by mistake is caught.
- **Anything shaped like a key or token**: private keys, Tailscale keys, GitHub
  tokens, and Anthropic, OpenAI, Google and AWS keys.

A finding names the file and what kind of secret it looks like, never the
value, so it can be logged and shown safely.
"""

import json
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from finjan.core.secrets import Secret

MIN_SECRET_LENGTH = 6
"""Shorter values aren't looked for, so a short password can't match ordinary data."""

PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("a private key", re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY")),
    ("a Tailscale key", re.compile(r"tskey-[A-Za-z0-9-]{8,}")),
    ("a GitHub token", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_\w{20,})")),
    ("an Anthropic key", re.compile(r"\bsk-ant-[A-Za-z0-9_-]{20,}")),
    ("an OpenAI key", re.compile(r"\bsk-(?!ant-)(?:proj-|svcacct-)?[A-Za-z0-9_-]{20,}")),
    ("a Google API key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}")),
    ("an AWS key", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
)


@dataclass(frozen=True)
class Finding:
    """One thing the scan found. Holds no part of the value."""

    file: str
    kind: str

    def __str__(self) -> str:
        return f"{self.kind} in {self.file}"


def scan(files: Mapping[str, bytes], secrets: Iterable[Secret]) -> list[Finding]:
    """Scan ``files`` for the ``secrets`` and for anything shaped like a key or token."""
    forms = _forms(secrets)
    findings: list[Finding] = []
    for name, data in files.items():
        text = data.decode("utf-8", errors="replace")
        if any(form in text for form in forms):
            findings.append(Finding(file=name, kind="a value from the secrets file"))
        findings.extend(
            Finding(file=name, kind=kind) for kind, pattern in PATTERNS if pattern.search(text)
        )
    return findings


def _forms(secrets: Iterable[Secret]) -> set[str]:
    """Each secret as it is, and as SQL text, JSON and SQL around JSON would write it."""
    forms: set[str] = set()
    for secret in secrets:
        value = secret.reveal()
        if len(value) < MIN_SECRET_LENGTH:
            continue
        as_json = json.dumps(value)[1:-1]
        forms.update({value, value.replace("'", "''"), as_json, as_json.replace("'", "''")})
        # A key over several lines is caught by any one of its long lines.
        forms.update(line for line in value.splitlines() if len(line) >= 2 * MIN_SECRET_LENGTH)
    return forms
