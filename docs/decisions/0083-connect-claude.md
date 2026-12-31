# 0083: Each person connects Claude on a computer from their own phone, with one line to type

- Status: Accepted. Tried with Claude Code on the simulated machine, not on the real Pi yet.
- Date: 1 Jan 2027
- Ticket: #247. Builds on decisions 0026 (phone sign-in) and 0080 (the MCP server).

## Decision

- **The phone app makes the code**, for its own person only. It works as one made on the Pi: once, for 10 minutes, and it ends any code still open.
- **One short line**, as a phone often can't paste to a computer: `curl -s http://<the Pi>/connect | bash -s <code>`. The hub serves the script at `/connect`, over the tailnet only.
- **The computer swaps the code for its own secret** and gives it to Claude Code. The phone never sees that secret, and the code is never in an address, so it isn't in the hub's log.
- **The address in the script is the one the computer asked for**, and only letters, digits, dots, hyphens and a port are let in, so nothing in it can run in the shell.
- **The hub remembers which links are computers** (`phones.ai`). A person sees and removes only their own. The Pi's Phones page tells them from phones.
- **The MCP server stays on the Pi**, not on Vercel or in another repo: only the Pi reaches the machine, and it holds the data. A server elsewhere would need the Pi open to the internet.

## Known limits

- The Claude app on a phone and claude.ai can't reach the tailnet, so they can't connect.
- The line needs `bash`: Mac, Linux, or WSL on Windows. It connects Claude Code only; Codex is by hand (`docs/setup.md`).
- Computers connected before this show as phones until they connect again.

## Tests

- `tests/test_phones.py`: whose computers a person sees and removes, and the script's address. `tests/iphone_app/connect.test.mjs`: the page.
