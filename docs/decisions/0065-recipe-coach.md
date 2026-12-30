# 0065: A taste complaint gets one small change, and Finjan makes it, not the AI

- Status: Accepted; not tried with a real AI yet, and how far each step moves a cup is to be tuned by tasting.
- Date: 31 Dec 2026
- Ticket: #92. Spec: FR-19
- Source: issue #92, decision records 0040 (versions), 0057 (the cards), 0060 (the brewing notes) and 0064 (the taste scores). Which way each setting moves is general brewing practice, not measured on Hakim's machine.

## Decision

- **The AI says what was wrong, which one setting to change and how far.** Finjan works out the recipe. So a card can't hide a second change, and "too sour" can never make a cup more sour.
- **Four complaints:** sour, bitter, weak and strong. The AI puts the person's words, in Arabic or English, into one of them.
- **Small steps:** at most 8 on the grind, 4 °C, or 2 on the ratio. A new ratio keeps the dose and scales every pour. A new temperature moves every pour that has one in degrees.
- **It is an ordinary save card**, with the one change as its first line, the limits check, Confirm and Undo. A change the limits stop goes back to the AI once, to choose another setting.
- **A recipe made in Finjan gets a new version.** One that is only in the person's xBloom account can't be edited in Finjan (0041), so it stays as it is and the change is saved beside it, such as "House omni 2".
- **It starts from what was brewed.** If the xBloom app changed its copy of a Finjan recipe, the coach changes that copy's settings.
- **Gahwaji is told the taste scores**, only the ones the person gave, and the chat's privacy line says so.
- **Fix the taste** is a ninth skill button (0058).

## Known limits

- The recent brews name their recipe but not its settings then, so Gahwaji judges the last change by the ratings, scores and what the person says.
- The tests show that each complaint gives one valid change. Whether it tastes better can only be judged by brewing it.

## Tests

- `tests/test_recipe_coach.py`: every complaint with every setting changes only that one and passes the limits; a new version only on Confirm, with Undo; an xBloom recipe stays as it is.
- `tests/iphone_app/chat.test.mjs`: the change in words, in both languages.
