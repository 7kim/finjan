# 0080: Claude and Codex get the AI tools over MCP, with a preview and a separate confirm

- Status: Accepted; tried with Claude Code on the simulated machine. Codex isn't tried yet.
- Date: 1 Jan 2027
- Ticket: #79. Spec: FR-52, NFR-24, NFR-26
- Source: issue #79, decision records 0024 (the ready check), 0026 (phone sign-in), 0056 (the AI tools) and 0057 (the cards); the MCP Python SDK's documentation, read on 1 Jan 2027.

## Decision

- **The hub serves MCP itself, at `/mcp`**, with the official SDK, so the protocol's versions stay the SDK's work. It answers the newest version, 2026-07-28, and the older ones. Each request stands alone and gets plain JSON, so a hub restart ends no session.
- **The tools are the ones in `core/ai/tools.py`.** Nothing is written twice, and the schedule tool joins by itself with #65.
- **A tool that brews or saves only makes a card** (0057) and returns it as a preview. `confirm` is another call, and the only one that changes anything, so one call can't start a brew. It does what the card says, once.
- **A brew's `confirm` also takes what the person said is in place**, and starts only with all four. The check can't be skipped here, nor a low-water warning passed (0024).
- **A computer signs in like a phone** (0026): with a code from the Pi, for a secret it sends as a bearer token. So a link belongs to one person, and the Pi can sign it out.
- **Only over the tailnet, and never from a web page.** A request with an `Origin` header is refused.
- **The link says which AI it is** in `Finjan-AI`, and Claude is the default. The log names it on every change.

## Known limits

- The hub can't see who said yes. A misled AI could call `confirm` by itself, with a made-up ready answer. The tool is marked as destructive so that the client asks its person first; keep that on.
- The Pi lists a computer as one more phone, with no name, and reads aren't logged. Both are #80.
- There is no schedule tool until #65, and no Undo, Stop or iced cup here. The app and the Pi have them.
- Claude on the web or a phone can't reach the tailnet.

## Tests

- `tests/test_mcp.py`: the SDK's own client against the real app: the schemas, preview and confirm, one person's link and another's, wrong input, and who gets in.
