# 0058: Gahwaji's skills are buttons that open a sentence with blanks

- Status: Accepted; Schedule and My report wait for their tickets.
- Date: 30 Dec 2026
- Ticket: #72. Spec: FR-39
- Source: issue #72, decision records 0055 (the chat) and 0057 (the cards).

## Decision

- **A skill is only a sentence.** Filled in, it is sent as an ordinary question, so the hub and the AI need nothing new, and a card still asks before anything happens.
- **The sentences live with the app's other words**, in English and Arabic, with each blank where that language wants it.
- **Every blank must be filled**, and each one shows an example.
- **Pressing a skill hides the buttons.** "Show the skills" brings them back. The box to type in is always there.
- **Dial in a bean opens its own screen** (0066), so it works with no AI. So does **What should I brew?** (0068).
- **Schedule (#65) and My report (#96) say they are coming** and can't be pressed. Schedule isn't named in #72, but there is no schedule to make yet.

## Known limits

- Fix a problem and Machine care get general help and the person's own brews. Gahwaji doesn't see why a brew failed until #73, or the care reminders.

## Tests

- `tests/iphone_app/chat.test.mjs`: the buttons, each sentence's blanks in both languages, and a filled sentence sent as the question.
