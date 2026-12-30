# 0050: Care reminders are worked out from brew history and a last done date

- Status: Accepted; the four defaults come from ticket #58 and stay proposals until #5 is answered. Overdue after a week, a 3 day snooze and what counts as ground beans are working defaults for Hakim to confirm.
- Date: 30 Dec 2026
- Ticket: #58 (with #170 merged in). Spec: FR-07
- Source: issue #58 and its comments, and decision records 0037 (idle screen) and 0043 (beans).

## Decision

| Task | Due again |
|---|---|
| Brush the grinder | 7 days after the last time, once the grinder has run since |
| Clean the grinder with tablets | After 1,000 g of beans |
| Descale the machine | After 300 brews or 3 calendar months, whichever comes first |
| Clean the water tank | After 3 calendar months |

- **Every number can be changed** on the iPhone. A monthly descaling reminder is descaling set to 1 month.
- **Counts come from brew history on each read.** There is no counter to drift. Marking a task done saves the date, and only brews after it count.
- **A brew counts once it started.** Its dose counts as ground beans when the recipe grinds and takes beans from the hopper, so xPods, tea and grind 0 don't count.
- **States:** up to date, due, overdue (due for 7 days or more) and unknown. A task nobody has a date for stays unknown, unless its count is reached: then it is due, counted from Finjan's first brew.
- **A typed date** can be today or earlier, back to 2000. Brews on a past date count as before the cleaning.
- **Months are calendar months.** 31 January and one month is the last day of February. Days are the household's, in the Pi's time zone.
- **A snooze is 3 days** on the screens (the API takes 1 to 30). The task stays due, and its reminder comes back. Marking it done ends the snooze.
- **Shared by everyone.** Each done date, correction, snooze and changed number goes to the activity log with who did it. A correction logs the date it replaced.
- **The Pi** shows due tasks on the idle screen, and each person's page has **Machine care**. Dates and numbers are typed on the iPhone, because the Pi has no keyboard.
- **Nothing here talks to the machine.** Finjan never starts a cleaning or descaling.

## Known limits

- Only brews Finjan started are counted. A cup started on the machine's own knob isn't.
- The defaults are the ticket's proposals and weren't checked against xBloom's own care guide.
- There is no phone notification. A due task shows when the app or the Pi screen is looked at.

## Tests

- `tests/test_care.py`: 300 brews, a kilogram of beans, resets, month ends, leap years, corrections, unknown dates, snoozes, combined triggers, the household's day and the log.
- `tests/iphone_app/care.test.mjs` and `tests/screen/screen.test.mjs`: the words, buttons, form and idle line.
