# 0087: The water left counts itself, from the machine's low-water switch

- Status: Accepted; the 946 ml tank and the 270 ml left at low are still to be measured on the machine.
- Date: 2 Jan 2027
- Ticket: #252. Replaces decision 0051. Extends NFR-23 (decision 0039).
- Source: issue #252, approved by Hakim on 1 Jan 2027.

## Decision

- **Nobody types an amount.** The xBloom Studio has no water gauge, only a low-water switch. When it goes from low to enough, someone filled the tank, so it counts as full: 946 ml.
- **A refusal for lack of water counts as low too.** The machine itself says it is short, so the next enough is a refill.
- **Every brew, filter rinse and water test started since takes its water off.** It is worked out on each read from brew history, so nothing counts twice.
- **A brew that ended early takes what the machine says it poured**, kept in `brews.poured_ml`. Its whole plan counts when the machine hadn't said, and after a dropped link or a restart, because it may have poured on.
- **While the switch reads low, every screen says "Low, fill the tank"**, with no number. The estimate never says low by itself: while the switch reads enough it stops at 270 ml and about 1 cup.
- **Before the first refill is seen it says OK.** An amount someone typed before this stays until then.
- **The last reading is saved** in the `tank` row, so a refill is noticed after a restart or a closed link. The driver gives the hub every reading: on each connect, which a touch on the Pi makes, and while the link is open.
- **It shows whole cups of the person's usual**, or of 240 ml for someone with none, the guest and the Pi's first screen.
- **The buttons and `PUT /tank` are gone**, and so is the Pi's Water tank page, which only held them. `GET /tank` takes a `profile_id`. Old refills in the activity log still show.
- **The warning before a brew is unchanged.** It goes by the switch alone (decision 0039).
- **Gahwaji and the MCP tools** read the same estimate, named an estimate.

## Known limits

- A top-up before it says low isn't seen, so the estimate is too low until the next refill.
- A refill after low counts as full, even if it wasn't.
- Water used without Finjan isn't seen.
- Every change from low to enough counts as a refill. If the real switch flickers, or lifting the tank out trips it, the tank reads full too early. To check in the developer test.
- Before the hub has heard the switch at all it says OK too.
- If the tank is filled while a brew runs, the rest of that brew's water isn't taken off.

## Tests

- `tests/test_tank.py`: low then enough, the countdown, a restart between them, both drivers, a touch on the Pi, brews that ended early, each person's cups, what the AIs read, and an amount saved before this.
- `tests/iphone_app/tank.test.mjs` and `tests/screen/screen.test.mjs`: the words in both languages, and that there is nothing to tap.
