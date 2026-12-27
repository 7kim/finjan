"""xBloom share links (#45, FR-14): reading the link, and what the driver gives core.

A friend shares an xBloom recipe as a link, or as a QR code that holds the
link. The link names the recipe by a share id in its ``id`` parameter, such as
``https://share-h5.xbloom.com/?id=7G6KCNhtht2+zWbf9U7Vnw==``. This module finds
that id in whatever a person pasted or a QR code held, with no network call and
no import of xbloom-py, so core can use it. The real reader of a shared recipe
is :class:`finjan.driver.xbloom_share.XBloomSharedRecipes`; tests use a fake.

The field takes a whole share message, a bare link or a bare share id, as
ha-xbloom's recipe field does (spec section 10).
"""

import re
from typing import Protocol
from urllib.parse import unquote, urlsplit

from finjan.driver.account import AccountRecipe

SHARE_DOMAIN = "xbloom.com"
"""A share link's host is this domain or one under it, such as ``share-h5.xbloom.com``."""
MAX_TEXT = 2000
"""The longest text Finjan reads a share link from."""

_LINK = re.compile(r"https?://[^\s<>\"']+", re.IGNORECASE)
_SHARE_ID = re.compile(r"[A-Za-z0-9+/=_-]{8,200}")
# What a share message may put right after a link, which isn't part of it.
_TRAILING = ".,;:!?)]}>"
_NOT_A_SHARE_LINK = (
    "That isn't an xBloom share link. Share the recipe from the xBloom app, then try again."
)


class ShareLinkError(Exception):
    """A shared recipe couldn't be read. ``str(error)`` is a message for a person."""


class BadShareLinkError(ShareLinkError):
    """The text isn't an xBloom share link, or the link names no recipe."""


class NoSharedRecipeError(ShareLinkError):
    """xBloom has no recipe at this link: removed, or the link is cut short."""


class ShareLinkUnavailableError(ShareLinkError):
    """xBloom couldn't be reached, or gave an answer Finjan can't read."""


def _id_in(part: str) -> str | None:
    """The ``id`` parameter of a query string, kept exactly: a ``+`` stays a ``+``."""
    for pair in part.split("&"):
        key, _, value = pair.partition("=")
        if key == "id" and value:
            return unquote(value)
    return None


def _from_link(link: str) -> str:
    try:
        parts = urlsplit(link.rstrip(_TRAILING))
    except ValueError:
        raise BadShareLinkError("That link can't be read. Copy it again from xBloom.") from None
    host = (parts.hostname or "").lower()
    if host != SHARE_DOMAIN and not host.endswith(f".{SHARE_DOMAIN}"):
        msg = (
            "That isn't an xBloom share link. Share the recipe from the xBloom app, then try again."
        )
        raise BadShareLinkError(msg)
    # The share page may keep its id in the query, or after the # as a page route does.
    _, _, routed = parts.fragment.partition("?")
    share_id = _id_in(parts.query) or _id_in(routed)
    if share_id is None:
        msg = "This xBloom link names no recipe. Copy the whole link again from xBloom."
        raise BadShareLinkError(msg)
    return share_id


def share_id_from_text(text: str) -> str:
    """The share id in a share message, a share link or a bare share id.

    Raises :class:`BadShareLinkError` with a plain message when there is none.
    """
    text = text.strip()
    if not text:
        raise BadShareLinkError("Paste an xBloom share link, or scan its QR code.")
    if len(text) > MAX_TEXT:
        raise BadShareLinkError("That is too long to be an xBloom share link.")
    found = _LINK.search(text)
    share_id = _from_link(found.group(0)) if found else text
    if not _SHARE_ID.fullmatch(share_id):
        msg = (
            "This xBloom link's recipe id can't be read. Copy the whole link again from xBloom."
            if found
            else _NOT_A_SHARE_LINK
        )
        raise BadShareLinkError(msg)
    return share_id


class SharedRecipes(Protocol):
    """Where a shared recipe is read from: xBloom's share page, or a fake in tests."""

    async def fetch_shared(self, share_id: str) -> AccountRecipe:
        """The recipe a share id names, under Finjan's names. Not yet checked.

        Raises :class:`NoSharedRecipeError` or :class:`ShareLinkUnavailableError`.
        """
        ...
