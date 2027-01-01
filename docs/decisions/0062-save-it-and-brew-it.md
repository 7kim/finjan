# 0062: "Save it and brew it" is one card that stops at the first failure

- Status: Accepted; not tried with a real AI, xBloom account or machine yet. The brew's card now waits for its own Confirm, with no check after it: [0085](0085-one-confirm.md).
- Date: 30 Dec 2026
- Ticket: #76. Spec: FR-18
- Source: issue #76, decision records 0057 (the cards) and 0060 (recipes from taste).

## Decision

- **The save card gets `then_brew`**, not a tool of its own. The card lists the four steps: save, write to xBloom, ready check, brew.
- **Confirm saves and syncs at once.** Only when the recipe is written to the person's xBloom account and read back does the hub make the brew's card. Without that card nothing can brew.
- **The brew's card is the ordinary one**, so the ready check comes next on the phone and can't be skipped, and the brew is logged as Gahwaji's.
- **A failed sync leaves the recipe saved in Finjan**, with Undo, and the next sync tries again. The card says that nothing was brewed.
- **A sync that wrote but couldn't read back counts as failed**, because a changed recipe could otherwise brew its old settings.

## Known limits

- Once the recipe is in xBloom, Undo can't take it back. Finjan never deletes from an xBloom account.
- Someone who leaves the ready check finds the brew waiting on its card for 15 minutes.

## Tests

- `tests/test_save_and_brew.py`: the full run on the simulator, a sync that fails in three ways, a failed save and a changed recipe.
- `tests/iphone_app/chat.test.mjs`: the steps on the card, the brew's card after it, and the failed sync.
