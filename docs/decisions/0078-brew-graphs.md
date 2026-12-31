# 0078: A brew's graph keeps only what the machine reported, on the Pi, for 90 days

- Status: Accepted; the settings are the defaults proposed on #172, for Hakim to confirm. Not tried on a real brew yet.
- Date: 31 Dec 2026
- Ticket: #172
- Source: issue #172 and its triage note, the machine's notifications as the driver reads them (`driver/brew_events.py`), and decision records 0022 (live brew), 0064 (taste scores) and 0074 (blind test).

## Decision

- **Two readings are kept**: the weight on the scale, about once a second, and the moment each pour started. The machine reports no flow rate or measured temperature, so there is none.
- **Times are when the hub heard them.** The graph starts at the first pour, so two brews line up whatever their grinding took.
- **Silence is a gap.** After the 5 seconds that make the live status stale, the line stops at the last report and starts again at the next.
- **Nothing is written during a brew.** The live status already hears every reading. It keeps them in memory, and the hub saves them in one row once history has the end. A problem there is logged, and changes nothing else.
- **The recipe is a dashed line**, named "not measured": the water its pours ask for over time, 1 ml as 1 g. The scale weighs the coffee in the cup, so it stays lower, and the screen says why. It gives no verdict on a difference.
- **One other cup can be drawn beside it**, from the person's last 10, with its dose, ratio, grind and rating. A table under the graph has the same pours in words.
- **Only the person's own cups.** Another's is `brew_not_found`, and so is a blind test's until both cups are rated. Guests and filter rinses keep none.
- **90 days, on the Pi only.** Each save drops older readings, and the backup leaves the table empty.

## Known limits

- Brews from before this have no graph, and neither does one the hub was restarted during.
- A restored backup has no graphs. Everything else about the cups is there.
- The recipe's line leaves out a bypass.
- Only the last 10 cups are listed, so older readings can only be read through the API.

## Tests

- `tests/test_brew_graph.py`: a whole brew, a stopped one, a rinse, a blind test, gaps, thinning, the 90 days and a failed save.
- `tests/i18n/brew_graph.test.mjs`: the line and its gaps, the axis, the table, and comparing two cups.
- `tests/test_api_contract.py`: both operations and their errors. `tests/test_backup.py`: the readings stay out of the backup.
