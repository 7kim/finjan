# 0077: A filter rinse is its own short brew, and the coffee is another

- Status: Accepted; the settings are the defaults proposed on #160, for Hakim to confirm. The whole sequence is not tried on the real machine yet. There are no ticks any more: Confirm waits until the rinse ends ([0085](0085-one-confirm.md)).
- Date: 31 Dec 2026
- Ticket: #160
- Source: issue #160, the water-only test on the real machine (firmware V12.0D.530), and decision records 0022 (live brew), 0024 (ready check), 0039 (low-water warning) and 0074 (blind test).

## Decision

- **A rinse is one water-only recipe** (grind 0, one spiral pour at 92 °C and 3.0 ml/s) of 45, 60 or 75 ml, built in the hub and checked against the machine's limits like any other. It goes through the one brew pipeline, so stop, the live view, lost links and the early-water guard work as they do for a coffee.
- **Off until a person turns it on**, for themselves, on their iPhone. It is offered on the ready check for a recipe that uses a paper filter (Omni or another dripper), never for an xPod or tea.
- **Two taps, never one.** The first says the filter is empty and starts the rinse. The coffee is a separate request: when the rinse ends, the ready check's ticks are cleared, and the person empties the cup, ticks again and taps **Brew**. The hub has no "rinse, then brew" order, so a rinse that failed or was stopped can't start a coffee.
- **It never waits in the queue.** While the machine isn't free it is `rinse_not_now`: by the time its turn came, the filter might hold coffee.
- **Only a person can start one**, on the Pi or their iPhone. An AI or the schedule can't.
- **It is no cup.** Its row in `brews` has an id such as `rinse-60-omni`, and `IS_A_CUP` leaves those out of history, ratings, insights, caffeine, picks, recipe order and care counts. It takes no beans. The saved recipe, its dose, ratio and pours never change.
- **Its water counts.** The tank estimate takes it, and the low-water warning adds it to the coffee that follows.

## Known limits

- One temperature, 92 °C. The water-only brews that finished on the real machine used room temperature water and 45 ml.
- It isn't offered when a queued brew's turn comes, because that brew already holds the machine, or for a blind test's cups.
- Guests have no settings, so they have no rinse.

## Tests

- `tests/test_rinse.py`: every rinse against the limits, what counts it and what doesn't, on and off, who can start it, the queue, a retry, a stop, low water and the coffee after it.
- `tests/iphone_app/rinse.test.mjs`: the panel on both pages, and the setting.
- `tests/test_api_contract.py`: the three operations and their errors against the running API.
