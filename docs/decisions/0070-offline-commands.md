# 0070: The Pi answers a few fixed commands itself

- Status: Accepted
- Date: 31 Dec 2026
- Ticket: #90. Spec: FR-45, NFR-06
- Source: issue #90, and decision records 0024 (the ready check), 0036 (stop), 0055 (the chat) and 0057 (the cards).

## Decision

- **Four commands, in English and Arabic:** brew my usual, brew and a recipe's name, stop, and what's next.
- **The Pi always answers them, AI or not.** Waiting for an AI to fail can take a minute, which is too long for "stop". It also makes them instant and free, and there is one path to test.
- **A brew is the same card as Gahwaji's**, with the same Confirm and ready check. The log names the iPhone, because no AI took part.
- **Stop needs no card.** The person typed it, and stopping is the safe way. It stops only their own running brew.
- **A recipe's name has to match in full and fit one recipe.** Case, accents, Arabic vowel marks and punctuation don't count. Anything else goes to the AI: Finjan never guesses what to brew.
- **When no AI answers any other question**, Gahwaji says why, that it is offline, and which commands work.

## Known limits

- The phone still has to reach the Pi. Finjan's phone app comes over Tailscale; with the internet down, whether it connects depends on Tailscale, and the Pi's own screen brews without it.
- What's next is the brew queue. The morning schedule joins it in #65.
- Stop doesn't cancel a waiting brew. Its own screen does.

## Tests

- `tests/test_offline_commands.py`: the phrases, a brew, a stop and the queue with an AI that can't be reached, and that the AI is never asked.
- `tests/iphone_app/chat.test.mjs`: the words in both languages.
