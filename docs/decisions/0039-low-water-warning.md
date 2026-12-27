# 0039: The hub warns before a brew that needs more water than a low tank has left, and the person can brew it anyway

- Status: Accepted; the 270 ml figure, the "more than" rule, where the warning sits in the brew, what counts as the recipe's water and the simulator's two models of a low tank are working defaults, to check on Hakim's xBloom Studio.
- Date: 27 Dec 2026
- Ticket: #39. Spec: NFR-23 (stage 2, the warning), NFR-24, NFR-25, FR-03
- Source: the Finjan product spec (version 2, approved 27 Dec 2026, section 9 "Water left when the tank reads low: about 270 ml" and section 10, xbloom-studio's low-water maths), issues #39 and #32, and decision records 0009, 0011, 0012, 0024 and 0029.

## Decision

- **The hub adds up a recipe's water.** `Recipe.water_ml` is every pour plus the bypass: all the water a brew takes from the tank. The API shows it on every recipe as `water_ml` (`null` when the account's values can't be read).
- **The rule lives once, in core** (`finjan.core.brewing.water`): while the tank's low-water switch reads low, a recipe whose water is more than `LOW_WATER_LEFT_ML` (270 ml) gets the warning. Exactly 270 ml, a tank that doesn't read low, and a tank the hub has no reading for get none.
- **Where it sits in the brew action.** After the limits check and the ready check, the brew opens the link and reads the machine's status, as it already does for the home screen. The water check comes right after the screen check, before the recipe is loaded. So the reading is the machine's own on this connect, never an old one, and nothing reaches the machine when the hub warns.
- **The warning is a brew that didn't start.** It is in history as `failed` with the new failure `low_water_warning`, its plain message and `water_needed_ml`. The request answers 409 with the new error code `low_water_warning`, and the message says what is left and what the brew needs: "The water tank reads low, so it has about 270 ml left, and this brew needs 520 ml. Fill the tank and brew again, or brew it anyway: the machine may run out of water and end the brew part way."
- **The person can still go ahead.** The ready check answer takes `brew_on_low_water: true`: the person saw the warning and wants this one brew anyway. It travels with the answer, so it works for a brew whose turn comes at once and for a queued brew answering at its turn. It skips nothing else: the ready check still has to pass, and an answer an AI decided alone is still refused (decision 0024). An AI may pass on a person's go-ahead, as it may pass on "the cup is in". The log entry's detail says "brew even if the tank reads low".
- **Every surface gets it, because the hub does it.** Any caller of `POST /brews`, `POST /profiles/{id}/brews`, `POST /phone/usual/brews` or `POST /queue/{id}/ready` gets the warning; an MCP client or Gahwaji later will too.
  - The Pi touchscreen and the iPhone app show **Not enough water?** with the hub's message (in Arabic, Finjan's Arabic words with the water the recipe needs), and a **Brew anyway** button. Brew anyway is a new brew request, so it sends a new idempotency key with the same ready check answer plus the go-ahead; the warned request never started. **Back** goes back as for any refusal, to fill the tank and brew again.
  - Every new word is in the catalog in English and Arabic: `title.low_water_warning`, `hub.low_water_warning`, `hub.low_water_warning_ml`, `hub.failure.low_water_warning` and `action.brew_anyway`.
- **The machine status** (`GET /machine`) also shows `water_low`, the switch as last reported, and `water_left_when_low_ml` (270), so a surface can say the tank reads low before anyone taps Brew. The brew still reads the switch again when it starts.
- **The simulator models a low tank two ways** (`SimulatedStudio`):
  - `water_low = True` alone keeps stage 1's model (decisions 0009 and 0012): the machine refuses every brew command while the switch reads low, so going ahead shows the machine's own `low_water` refusal with the water needed.
  - `tank_reads_low(left_ml=270, refuses=False)` trips the switch with that water left, and the machine takes the brew anyway and pours until the tank is empty, then ends the brew as `no_water`. `refuses=True` makes it refuse as above. `fill_tank()` reads full again.
- **No migration.** The failure is stored in the brew's existing text column.

## Working defaults (spec gaps and open decisions)

- **270 ml** is the spec's figure, read from xbloom-py's notes and the reuse list, not measured on Hakim's machine.
- **"More than" 270 ml.** The spec says "a brew that needs more than that", so 270 ml exactly brews with no warning.
- **The recipe's water includes the bypass.** The bypass comes from the same tank. Finjan can't send bypass water yet (decision 0011), so today this only matters for the number shown.
- **The warning comes when the brew starts, not on the recipe list.** The hub holds the machine's link only while it brews, so its last reading of the switch can be old. Reading it on the brew's own connect means a tank filled since the last brew never warns. The machine status's `water_low` is there for a hint, not for the rule.
- **The warning is kept in history** like a ready check that stopped a brew (decision 0024), so the brew's record and its log entry say why it didn't start.
- **The go-ahead is part of the ready check answer**, rather than a field of its own on each brew route, so one field covers every way a brew starts, including a queued brew's turn, and the same who-may-answer rules apply.
- **When the warning stops a queued brew at its turn,** that request is over; the person asks again with Brew anyway, and the new request joins the queue like any other.

## Why

NFR-23's stage 2 part asks Finjan to warn before a brew that needs more water than a low tank has left, on every surface, with the water needed, and to let the person go ahead. Putting the rule in the brew action, after the machine's status is read and before the recipe is sent, means the reading is fresh, the machine is never touched when the hub warns, and every surface, including ones that don't exist yet, gets the same warning (NFR-24). Carrying the go-ahead in the ready check answer reuses the rules that already say who may answer for a brew.

## Tests

- `tests/test_low_water_warning.py`, on the simulated xBloom Studio: a recipe's water is its pours and bypass; the 270 ml edge, a full tank and an unknown tank; a large recipe on a low tank warns with the water needed and sends nothing; a small one doesn't warn and brews; going ahead brews and the tank running out ends it as `no_water`; going ahead on a machine that refuses shows its refusal; a tank filled since the last reading doesn't warn; off the home screen comes first; through the API, the warning with the water needed, history's `low_water_warning`, and Brew anyway reaching the machine; the go-ahead in the log; an AI can't go ahead on its own.
- The existing low-water tests now go ahead past the warning, so the machine's own refusal is still tested (`tests/test_brew_api.py`, `tests/test_pi_screen_flow.py`, `tests/test_api_contract.py`).
- `tests/screen/logic.test.mjs`, `tests/iphone_app/logic.test.mjs` and `tests/i18n/strings.test.mjs`: the warning's title, message and **Brew anyway**, in English and Arabic with the water needed; the go-ahead answer.
- All values are fake. Nothing reaches xBloom, a machine or the Pi.

## What follows

- **For Hakim, on the real xBloom Studio** (none of this is known yet, and the simulator plays both cases):
  1. Run the tank down until the machine says it is low. Pour out and measure what is left, and change `LOW_WATER_LEFT_ML` if it isn't about 270 ml.
  2. With the tank reading low, check the hub sees it: `GET /api/v1/machine` shows `water_low: true` after a connect (the driver reads `water_enough` from the status reply and the 40522 notification; decision 0011).
  3. Brew a recipe under 270 ml with the tank reading low. If the machine refuses it, going ahead can't work on this machine, and the warning should change to "fill the tank first" in a follow-up. If it brews, check it finishes.
  4. Brew a recipe over 270 ml with **Brew anyway**. Check whether the machine refuses it at the start or pours until it runs out, and that history says which. Make the simulator's default match what you saw (`refuses_when_low`).
- #37's idle screen could show "the tank reads low" from `water_low`.
