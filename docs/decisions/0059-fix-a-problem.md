# 0059: Gahwaji explains a failed brew from its record and the log around it

- Status: Accepted; not tried with a real AI yet.
- Date: 30 Dec 2026
- Ticket: #73. Spec: FR-39
- Source: issue #73, decision records 0016 (brew history), 0018 (the activity log), 0055 (the chat) and 0058 (the skill buttons).

## Decision

- **No new tool.** Gahwaji is told a person's brews with every question (0055). Each failed one now also carries why it failed, the machine's own reasons, the water it needed and whether Finjan or the person stopped it.
- **The log goes with the newest problem**, 10 minutes before and after it. A problem is a brew that failed, was interrupted or was stopped by Finjan, or a brew that was refused before it reached history. A person's own Stop isn't one.
- **Only the person's own entries go**, and only those about brewing with their detail, because others can hold a name.
- **The prompt says what each kind of failure means and the next step**, so the AI explains Finjan's own finding and doesn't guess a cause.
- **Nothing changes.** Another brew still needs a card and Confirm (0057), and Gahwaji doesn't offer one until asked.

## Known limits

- If the other person's brew or phone caused the problem, Gahwaji sees only what this person's record says.
- For an older problem than the newest it has the brew's record, but not the log around it.

## Tests

- `tests/test_fix_a_problem.py`: not on standby, low water, a whole-bean stop and a held connection on the simulator, each with what Gahwaji is told. A real AI's wording isn't tested.
