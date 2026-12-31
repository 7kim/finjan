"""The MCP server (FR-52, #79): Claude and Codex use Finjan from a computer on the tailnet.

It calls ``finjan.core`` only (NFR-24, NFR-26). See ``docs/decisions/0080-mcp-server.md``.
"""

from finjan.mcp.server import MCP_PATH, add_mcp

__all__ = ["MCP_PATH", "add_mcp"]
