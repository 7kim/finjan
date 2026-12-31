# 0075: The weekly report is the last full week, counted when it is opened

- Status: Accepted; Monday to Sunday is a working default for Hakim to confirm. Sending it waits for notifications (#66).
- Date: 31 Dec 2026
- Ticket: #96. Spec: FR-32
- Source: issue #96, and decision records 0034 (ratings), 0048 (insights) and 0049 (caffeine and cost).

## Decision

- **A week is Monday to Sunday**, from midnight to midnight in the Pi's own time zone. The report shows the last one that ended, so a new one is there each Monday. **Your coffee** still shows the last 7 days, today included.
- **It is one more period of the insights**, `last_week` on `GET /profiles/{profile_id}/insights`, counted by the same rules. Nothing is stored and nothing runs on a schedule, so a Pi that was off on Monday misses nothing, and a cup rated late still counts.
- **It says** the cups, the favourite recipe, each bean, the average rating and the estimated caffeine and cost. The favourite is the recipe brewed most; a tie goes to the better rated one.
- **It needs no AI.** Gahwaji is told the same totals, so both give the same answer.
- **My report** opens it, in Gahwaji's skills and under **Your coffee** on the iPhone.
- **Only that profile's own cups (FR-49).** The guest has none.

## Not built yet

Sending it once a week needs the notification channel (#66), so #96 stays open for that part. Only the last full week can be opened.

## Tests

- `tests/test_insights.py`: a seeded week for two people, both sides of midnight in Dubai at each end.
- `tests/iphone_app/report.test.mjs`: the lines, a tie, no cups, no ratings, no hub and a slow answer.
- `tests/test_api_contract.py`: the period against the running API.
