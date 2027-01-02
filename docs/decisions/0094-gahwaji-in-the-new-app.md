# 0094: Gahwaji in the new phone app: the chat kept above the tabs, and a brew card that leads to the live brew

- Status: Accepted
- Date: 3 Jan 2027
- Ticket: #259. Adds to decisions 0086 and 0091. Keeps the rules of 0066, 0070, 0075 and 0085.
- Source: issue #259 and the design in `docs/design/`, approved by Hakim on 1 Jan 2027.

## Decision

- **An empty chat shows the design's six buttons**, and the three skills the design leaves out, **New recipe**, **Machine care** and **Fix a problem**, as smaller ones under them. Once a chat runs, **Show the skills** brings all nine back. **Schedule** isn't there until #65, as it does nothing today.
- **Make my coffee asks for the usual at once**, as in the design. It is one of the Pi's own commands, so it works with no AI. **Fix the taste** asks what was wrong, with one tap for each fault the coach knows. The other skills keep today's sentence with its blanks.
- **The chat is kept in memory above the tabs**, so looking at a recipe doesn't lose it. New chat, signing out and another person's sign-in forget it, and an answer that comes after that is dropped.
- **A brew card's Confirm starts the brew** and opens the live screen (decision 0085), so the card says what has to be in place. Going back leads to the chat. A card brews once: **Brew anyway** after a low-water warning asks for the same cup anew.
- **Every setting is on the card**, in smaller words than the coffee and the water. The design shows four lines, but Confirm is a yes to all of it.
- **The design's small lines on what Gahwaji looked at are left out**, as the hub doesn't know which of the facts it sent the AI used.
- **Each line keeps its own direction**, so an Arabic line and an English one in the same answer both read right.
- **With the keyboard up, the chat takes only the room over it.** Safari lays its keyboard over the page and says so only through `visualViewport`.
- **Dial in a bean and My report have their own pages here**, as their buttons lead to them and need no AI. #260 and #261 add the other ways to them.
- **Both apps share the words.** The chat's, the dial-in's and the report's lines moved from today's app to `chat_lines.js`, `dial_in_lines.js` and `report_lines.js` in `src/finjan/api/i18n/`.

## Tests

- `web/tests/gahwaji.test.tsx`: what goes to the hub, a late answer, no AI, one save for two taps, Undo, and a brew on low water.
- `web/tests/browser/gahwaji.spec.ts`: on a real hub with a fake AI, a question, a brew card confirmed, one stopped, one undone, no AI, the keyboard, and a whole dial-in, at every iPhone width. The keyboard is simulated: it was not tried on a real iPhone.
