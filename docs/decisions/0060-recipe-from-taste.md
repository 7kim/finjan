# 0060: Gahwaji makes a recipe from a taste, and knows the limits before it does

- Status: Accepted; not tried with a real AI yet.
- Date: 30 Dec 2026
- Ticket: #75. Spec: FR-17
- Source: issue #75, `src/finjan/core/recipes/limits.toml`, decision record 0057 (the cards). The starting recipe and the brewing notes are general brewing practice, not measured on Hakim's machine.

## Decision

- **A taste gives an ordinary save card** (0057), with the grind, temperatures, ratio and pours. There is no second kind of card or tool.
- **The AI is told the machine's limits**, written from the same `limits.toml` as the check, so a change after #7 reaches both.
- **The hub still checks every recipe before it is shown.** One outside the limits goes back to the AI once with the reason, and is never a card.
- **Gahwaji starts from the person's best rated recipe**, or from 15 g at 1:16, and says what it chose for the taste.

## Known limits

- The tests show that no card breaks a limit. Whether a real AI's recipe tastes as described can only be judged by brewing it.

## Tests

- `tests/test_recipe_from_taste.py`: ten descriptions, each first answered with a recipe that breaks another limit, and every card passes.
