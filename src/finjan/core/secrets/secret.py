"""One secret value that never prints itself."""

import hmac
from typing import NoReturn, final

REDACTED = "[redacted]"


@final
class Secret:
    """A password, key or token.

    ``str``, ``repr``, f-strings and ``%`` formatting all give
    ``[redacted]``. JSON and pickle refuse it. Call :meth:`reveal` only at the
    moment the value is handed to the machine or the AI provider.
    """

    __slots__ = ("_value",)

    _value: str

    def __init__(self, value: str) -> None:
        if not value:
            msg = "a secret can't be empty"
            raise ValueError(msg)
        object.__setattr__(self, "_value", value)

    def reveal(self) -> str:
        """Return the real value. Never log, return or show what this gives."""
        return self._value

    def __setattr__(self, name: str, value: object) -> NoReturn:
        msg = "a Secret can't be changed"
        raise AttributeError(msg)

    def __str__(self) -> str:
        return REDACTED

    def __repr__(self) -> str:
        return f"Secret({REDACTED!r})"

    def __format__(self, format_spec: str) -> str:
        return REDACTED

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Secret):
            return NotImplemented
        return hmac.compare_digest(self._value.encode(), other._value.encode())

    def __hash__(self) -> int:
        return hash(self._value)

    def __reduce__(self) -> NoReturn:
        msg = "a Secret can't be pickled"
        raise TypeError(msg)
