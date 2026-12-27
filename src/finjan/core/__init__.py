"""Core actions and rules.

Every business rule (the ready check, the machine limits and so on) is
written once, here. The API and the MCP server call these actions; they never
reach the driver themselves.
"""
