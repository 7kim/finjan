"""Finjan hub.

Four layers (NFR-24):

- ``finjan.driver``: all xBloom code. The one owner of the Bluetooth link.
- ``finjan.core``: actions and rules. The only layer that calls the driver.
- ``finjan.api``: the HTTP API. Calls core only.
- ``finjan.mcp``: the MCP server. Calls core only.

``finjan.main`` is the entry point above the layers (``finjan-hub``): it puts
them together and holds no rules. The layer check in ``pyproject.toml``
(``lint-imports``) enforces all of this.
"""

__version__ = "0.1.0"
