# 0076: Supplies are counted by people, and only shown

- Status: Accepted; the items, low levels and rules are the defaults proposed on #169, for Hakim to confirm.
- Date: 31 Dec 2026
- Ticket: #169
- Source: issue #169, and decision records 0018 (activity log), 0043 (beans) and 0050 (care reminders).

## Decision

- **Three supplies, shared by everyone:** paper filters, grinder cleaning tablets and descaler. Tablets and descaler are counted in cleanings, so one cleaning always takes 1.
- **A brew alone never takes a filter.** Stock goes down when a person taps **Used one**, or marks a care task done with its supply: descaling takes a descaler, and cleaning the grinder with tablets takes tablets. **Done today** takes nothing.
- **Never twice.** A new count is sent with the count the screen showed, and saved only while that is still the count. A tap sent twice, or two people at once, gets `supply_changed` and the count as it is now. A care task takes its supply once for a day.
- **Never below 0.** The API and the database both refuse it.
- **Low** is at the low level or fewer: 10 filters, 1 of the others, and each can be changed. A supply nobody has counted is never low.
- **The shopping list** holds what is low. A person can put any of the three on it, take one off or clear it. That lasts until more is added, and then the list follows the low level again. Nothing is ordered.
- **Only shown.** Low supplies show on the iPhone and on the Pi's idle screen. They are not part of the ready check and never stop a brew.
- **One write**, `PUT /supplies/{item}`, changes the count, the low level or the place on the list. Each change goes to the activity log with who made it.
- **Counts are typed on the iPhone**, because the Pi has no keyboard. It all works with no internet.

## Known limits

- The list holds only the three supplies, not free text.
- A second descaling on the same day doesn't take a second descaler; **Used one** does.

## Tests

- `tests/test_supplies.py`: low levels, the shopping list, one use sent twice, care tasks, a brew with no filters and the log.
- `tests/iphone_app/supplies.test.mjs`, `tests/iphone_app/care.test.mjs` and `tests/screen/screen.test.mjs`: the panel, the form, a changed count and the idle line.
- `tests/test_api_contract.py`: both operations and their errors against the running API.
