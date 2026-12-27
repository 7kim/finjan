"""Shared xBloom recipes, read from xBloom's public share page with xbloom-py (#45, FR-14).

xbloom-py's :class:`~xbloom.client.XBloomClient` reads one recipe by its share
id from the same page a share link opens, with no sign-in. This module turns
its answer into an :class:`AccountRecipe`, exactly as the recipe sync does
(:func:`finjan.driver.xbloom_account.account_recipe`), so a shared recipe and
a synced one come to core in one shape.

Tests never reach xBloom: :class:`XBloomSharedRecipes` takes its HTTP session
from a factory, and the tests pass one that answers with recorded or made-up
responses.
"""

import asyncio
from http import HTTPStatus

import aiohttp
from xbloom.client import XBloomClient
from xbloom.exceptions import XBloomAPIError, XBloomError

from finjan.driver.account import AccountRecipe
from finjan.driver.shared import NoSharedRecipeError, ShareLinkUnavailableError
from finjan.driver.xbloom_account import DEFAULT_TIMEOUT_S, SessionFactory, account_recipe

_GONE = {HTTPStatus.NOT_FOUND, HTTPStatus.GONE}


def _default_session(timeout_s: float) -> SessionFactory:
    def make() -> aiohttp.ClientSession:
        return aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=timeout_s))

    return make


class XBloomSharedRecipes:
    """:class:`~finjan.driver.shared.SharedRecipes` on xbloom-py's share client."""

    def __init__(
        self,
        *,
        timeout_s: float = DEFAULT_TIMEOUT_S,
        session_factory: SessionFactory | None = None,
    ) -> None:
        self._timeout_s = timeout_s
        self._session_factory = session_factory or _default_session(timeout_s)

    async def fetch_shared(self, share_id: str) -> AccountRecipe:
        """Read the recipe a share id names, then close the connection."""
        try:
            async with self._session_factory() as http, asyncio.timeout(self._timeout_s):
                raw = await XBloomClient(http).get_recipe_by_share_id(share_id)
        except XBloomAPIError:
            # xBloom answered, and said it has no such recipe.
            msg = "xBloom has no recipe at this link. It may have been removed, or cut short."
            raise NoSharedRecipeError(msg) from None
        except aiohttp.ClientResponseError as error:
            if error.status in _GONE:
                msg = "xBloom has no recipe at this link. It may have been removed, or cut short."
                raise NoSharedRecipeError(msg) from None
            msg = f"xBloom couldn't read the link just now (HTTP {error.status})."
            raise ShareLinkUnavailableError(msg) from None
        except TimeoutError:
            msg = f"xBloom didn't answer within {self._timeout_s:g} seconds."
            raise ShareLinkUnavailableError(msg) from None
        except (XBloomError, aiohttp.ClientError, OSError) as error:
            msg = f"xBloom couldn't be reached ({type(error).__name__}: {error})."
            raise ShareLinkUnavailableError(msg) from None
        except (KeyError, TypeError, ValueError) as error:
            msg = f"xBloom gave an answer Finjan can't read ({type(error).__name__}: {error})."
            raise ShareLinkUnavailableError(msg) from None
        return account_recipe(raw)
