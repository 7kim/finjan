# 0056: One set of AI tools in core, each calling its button's hub action

- Status: Accepted; the schedule tool waits for #65, which has no schedule to wrap yet.
- Date: 30 Dec 2026
- Ticket: #70. Spec: FR-38
- Source: issue #70, decision records 0018 (the activity log) and 0024 (the ready check).

## Decision

- **`core/ai/tools.py` holds every tool**: `read_recipes`, `read_history`, `read_beans`, `read_log`, `brew`, `save_recipe` and `add_beans`. The chat (#71), voice and the MCP server (#79) all use `run_tool`.
- **A tool only calls the `Hub` action its button calls.** So the machine limits, the ready check, the queue and the log apply without being written twice, and an AI can't do what a button can't.
- **The AI fills in a tool's input and nothing else.** The surface gives the rest in `ToolCaller`: whose data it is, which AI asked, the idempotency key and what the person said is in place. No tool's input has a field for any of these.
- **A brew with no answer from the person doesn't start** (`not_ready`). Skipping the check stays refused from every AI surface (0024).
- **Every caller must name its AI**, so each change is in the log with it. Reads aren't logged, as for every read (0018).
- **Tools that brew or save are marked `changes`**, so #71 and #79 know which need a person's Confirm.
- **Each input is a typed core type**, checked with Pydantic, which also writes the JSON Schema. Unknown fields are refused. `recipe` and `bag` are the types the buttons already save.
- **The read tools give the parts of what the chat is told** (0055), so an AI sees the same data either way. Recipes now carry their ids there, so a tool can name one.

## Not in use yet

Nothing calls the tools yet: the chat still only answers. #71 connects them with its Confirm card, so Gahwaji can't start a brew from a misunderstanding.

## Known limits

- There is no schedule tool until #65 builds the schedule.
- Only a brew is safe to repeat with the same key. Saving a recipe or a bag twice makes two, as tapping its button twice does.
- `read_log` gives the person's own entries, though the Pi's log page shows everyone's.

## Tests

- `tests/test_ai_tools.py`: each changing tool writes the same log entry as its button, plus the AI; the ready check and limits hold; wrong input runs nothing; one person's reads never hold the other's.
