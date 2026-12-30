# 0055: Gahwaji answers from one person's own data, can't act, and the hub keeps no chat

- Status: Accepted; not tried with a real AI yet.
- Date: 30 Dec 2026
- Ticket: #69. Spec: FR-37
- Source: issue #69, decision records 0044 and 0054 (one AI for the hub).

## Decision

- **"Ask Gahwaji" on the iPhone's home screen opens a chat**, for either profile, in Arabic or English, right to left in Arabic. The Pi has no chat.
- **Every question goes with the person's own data**: their recipes, their newest 50 brews, their ratings, and their totals for a week, a month and three months. The shared beans, waters and tank go too. The hub adds all this from the phone's sign-in, so nobody can ask for someone else's.
- **All of it is sent, rather than letting the AI look things up.** A household's data is small, one request is quicker, and tools belong to #70.
- **Gahwaji can't act.** It is given no tools, and is told to say so and name the button that does the job. So a recipe or bean name that tries to give it orders can only change its words.
- **The hub keeps and logs none of the chat.** The phone holds it while the app is open and sends it again with each question. "New chat", signing out and closing the app forget it. What Gahwaji does, once it can act, goes in the activity log (#70).
- **Names and xBloom logins are not sent.** The page says which companies can get the questions, and what Google may do with them on Gemini's free tier.
- **The hub waits up to 60 seconds for an answer**, and a failed question goes back in the box with the reason.

## The brewing notes

The ticket suggests reusing xbloom-agent's brewing method notes. That project has no license, so nothing may be copied into this public repository (0005). The short notes in `core/ai/chat.py` were written for Finjan from general coffee knowledge.

## Known limits

- An AI can still be wrong about the data or about coffee.
- Only the last 21 turns are sent, so Gahwaji forgets the start of a long chat.
- The answer shows all at once, not word by word.
- Every question uses the hub's one key, and sends the data again.

## Tests

- `tests/test_chat.py`: what the AI is told, that it is one person's only, and each failure, with fake answers.
- `tests/iphone_app/chat.test.mjs`: the chat screen.
