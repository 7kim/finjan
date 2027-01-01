# 0057: What Gahwaji would do is a card, and only a person's Confirm does it

- Status: Accepted; not tried with a real AI yet. A brew card's Confirm now starts the brew: [0085](0085-one-confirm.md).
- Date: 30 Dec 2026
- Ticket: #71. Spec: FR-40, NFR-02, NFR-03
- Source: issue #71, decision records 0024 (the ready check), 0055 (the chat) and 0056 (the AI tools); Google's `generateContent` reference and Anthropic's tool use docs, read on 30 Dec 2026.

## Decision

- **The AI is offered only the tools that change something.** The chat already tells it what the reading tools would. Its first tool call ends its turn, and nothing is sent back to it, so there is no tool loop with either company.
- **The hub keeps the card.** The phone sends back only the card's id, and Confirm runs exactly what the hub showed. The card belongs to one person, takes one Confirm, and ends after 15 minutes or when the hub restarts.
- **The hub refuses the rest.** `run_tool` and `Hub.start_brew` refuse anything through an AI that no person confirmed (`confirm_needed`), also on `POST /brews`. No setting skips it.
- **A brew's Confirm opens the same ready check as every brew.** It can't be skipped there (0024). A refused Confirm leaves the card open.
- **The card is checked before it is shown**, with the hub's own checks. What the hub would refuse goes back to the AI once, to put right or explain.
- **A card for a recipe changed since is refused**, so Confirm never writes over a newer edit.
- **Undo works for 15 minutes.** An edited recipe gets its earlier version back, as a new version. A new recipe or bag is removed, but only if nothing used, changed or wrote it to xBloom since (`undo_too_late`). A brew is stopped, never undone.
- **A new recipe waits a minute before it is written to xBloom.** Finjan never deletes from a person's xBloom account, so after that Undo is refused. The timed sync can write it sooner.
- **A new question closes a card nobody confirmed**, and Gahwaji is told what became of each card.

## Known limits

- Undo for schedules comes with the schedule tool in #65.
- The MCP server (#79) has to ask for its own Confirm; until then its brews are refused.
- A new recipe is lost to Undo, not to a crash: it is saved at once, and the next sync writes it if the hub restarts in that minute.

## Tests

- `tests/test_cards.py`: nothing changes without Confirm, an unconfirmed brew is refused by the hub, Undo restores a save, and nothing used since is taken back.
- `tests/test_ai.py`: what each company is sent, and that a cut-off call is dropped.
- `tests/iphone_app/chat.test.mjs`: the card's words, Confirm, Stop and Undo.
