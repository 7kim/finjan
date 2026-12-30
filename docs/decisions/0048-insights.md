# 0048: Each person sees their own cups by recipe and by bean, counted from the brews themselves

- Status: Accepted; what "type" means, the rolling 7, 30 and 90 days, what counts as a cup and showing it on the iPhone only are working defaults for Hakim to confirm. To check with a real week of brews (#60).
- Date: 30 Dec 2026
- Ticket: #56. Spec: FR-28
- Source: issue #56, and decision records 0018 (activity log), 0031 (what counts as a brew), 0034 (ratings), 0043 (beans) and 0047 (water).

## Decision

- **"Type" is the recipe, and the bean**, as the ticket's note asks. The spec doesn't say which. Drink style isn't recorded, so it isn't offered.
- **A recipe is one recipe** by its id, with the name its newest cup had. **A bean is a name**, whatever the case of its letters, so two bags of one coffee count together. Cups that took no beans (tea, an xPod, or no bag in use) are one group, **No bag noted**.
- **A cup counts once the machine started the brew**, however it ended. This is the recipe sort's rule (decision 0031), so both show the same count.
- **A week, a month and 3 months** are the last 7, 30 and 90 days, today included, from midnight in the Pi's own time zone.
- **Each group shows the mean of its cups' ratings**, when any was rated.
- **By water:** any water, or one this person has brewed with. Removed waters are included, because their brews are still there.
- **Only that profile's own cups (FR-49).** The guest keeps none.
- **`GET /profiles/{profile_id}/insights`** with `period` and `water_id`. It only reads, so it writes nothing to the log. Nothing new is stored, so there is no migration.
- **On the iPhone's home**, a **Your coffee** panel for the phone's own person.

## How it matches the activity log

Each cup has one `brew_requested` entry with its brew. The log also has requests that never became a cup, such as one the ready check refused; those keep their error code. A brew that waited in the queue is logged as `done` when it was asked for, so if it fails at its turn the log says `done` and there is no cup. The brew itself, which the entry names, says how it ended.

## Tests

- `tests/test_insights.py`: a week of brews for two people on the simulated xBloom Studio against the log, by recipe; groups, ratings and waters; the guest; both sides of midnight in Dubai for each period.
- `tests/iphone_app/insights.test.mjs`: the panel on a fake page, a slow answer dropped, no cups, no hub and the guest.
- `tests/test_api_contract.py`: the operation and its errors against the running API.
