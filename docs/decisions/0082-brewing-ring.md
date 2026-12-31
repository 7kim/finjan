# 0082: A brew shows as a ring that fills with water, and no firmware warning

- Status: Accepted. Not tried on the real machine yet.
- Date: 1 Jan 2027
- Ticket: #245. Changes the look of decision 0036 and the warning of decision 0020 (NFR-07).
- Source: the owner's request after brewing with it, and what the machine's own screen shows (decision 0081).

## Decision

- **A ring in place of a list.** Each pour is an arc as long as its water, and it fills as the machine pours. The middle says how much has poured, out of how much: `96 of 150 ml`. Before the first pour an arc turns around the ring.
- **A few words say what the machine is doing**: Grinding your beans, Getting ready, Pouring, Letting the coffee rest, Almost ready. They come from what the machine reports: the grinder stopped, a pour started, and the water poured against the recipe's pours. Under them is the pour, then the time left and the target temperature.
- **The recipe is the one sent**, so a cup with another dose or ice has its own arcs. The live status has it as `pours_ml`, with `grinding`.
- **The same rules as before**: no numbers when the machine or the hub goes silent, none for a blind test, and Stop as in 0036.
- **While the ring is up, what repeats it is hidden**: the Pi's clock, and "Brewing" on the person's own progress screen.
- **No firmware warning on any screen.** The owner's machine runs a newer firmware than the one Finjan was first tested on, brews well, and can't sensibly be changed. The hub still logs it, and the API still gives `firmware_warning`.

## Known limits

- A pause made at the machine still reads as Pouring, because the status has no pause.

## Tests

- `tests/i18n/live.test.mjs`: the arcs, the words and what hides them. `tests/test_live_brew.py`: the pours and the grinder.
