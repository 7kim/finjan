# 0061: Gahwaji's taste notes belong to one person

- Status: Accepted; not tried with a real AI yet.
- Date: 30 Dec 2026
- Ticket: #74. Spec: FR-41
- Source: issue #74, decision records 0055 (the chat) and 0057 (the cards).

## Decision

- **A note is one short line about one person's taste**, in the `taste_notes` table with their profile. Up to 50 notes of 200 characters, because every chat is told them all.
- **Gahwaji saves one only from a card its person confirmed**, with Undo, like everything else it does. Nothing is remembered silently.
- **Only that person's own chats are told their notes.** The profile comes from the phone, never from the AI or the request.
- **They see and delete notes under the chat.** Reading and deleting need their own signed-in phone, so neither the Pi's screen nor the other person can.
- **Deleting removes the row.** The activity log keeps only the note's number, because the Pi's log page shows everyone's entries.

## Known limits

- A note can't be edited: delete it and tell Gahwaji again.
- The conversation still open on the phone can mention a deleted note until New chat, and older backups hold it until they are replaced.
- The note's words go to the AI in use with each question, as the chat's privacy line says.

## Tests

- `tests/test_taste_memory.py`: two people with different tastes, each told and shown only their own; a deleted note is gone.
- `tests/iphone_app/taste.test.mjs`: the list, Delete, and another person on the same phone.
