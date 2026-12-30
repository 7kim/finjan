# 0051: The water left in the tank is an estimate, from what a person filled and what each brew planned

- Status: Accepted; the 946 ml tank and the 270 ml cap are still to be measured on the machine.
- Date: 30 Dec 2026
- Ticket: #166. Spec: extends NFR-23 (decision 0039)
- Source: issue #166 with the defaults agreed on 28 Dec 2026, and xBloom's specifications.

## Decision

- **A person says what is in the tank**: filled to the top, an amount added, or the amount it holds now. The first is one tap. The iPhone takes any amount; the Pi has no keyboard, so it offers 100, 250 and 500 ml, and each tap adds again.
- **Each brew started since takes its recipe's water**, every pour and the bypass. It is worked out on each read from brew history, so no brew counts twice and one that never started counts for nothing.
- **A full tank is 946 ml** (32 oz), from [xBloom's product page](https://xbloom.com/pages/xbloom-studio). The estimate never goes above that or below 0.
- **Unknown until someone says.** Water added to a tank nobody has measured counts as all there is, so the estimate is low rather than high.
- **A brew that ended early** (stopped, failed or interrupted) counts its whole plan, and the estimate says it is less certain until the next refill or correction.
- **The low-water switch caps it at 270 ml.** The hub sees the switch when it connects for a brew, when the machine refuses one, and while one runs. The cap is saved, because the machine's reading is gone once the hub lets the link go. A trip during a brew is applied when that brew ends.
- **The low-water warning (#39) is unchanged.** It goes by the switch alone, never by this estimate.
- **Where it shows:** the Pi's idle screen, each person's page and the confirm screen, and the iPhone's **Water tank**. With a recipe, it says how many whole cups are left.
- **Shared by everyone**, and each refill and correction goes to the activity log with the amounts before and after.

## Known limits

- Water used without Finjan (the machine's own knob, a rinse, emptying the tank) isn't seen. Correct the amount by hand.
- A machine plumbed into a water line doesn't need this.
- After the switch trips during a brew, the rest of that brew's pours aren't taken off the 270 ml.

## Tests

- `tests/test_tank.py`: refills, corrections, countdown, brews that ended early or never started, the low-water cap and the log, through the real brew action on the simulator.
- `tests/iphone_app/tank.test.mjs` and `tests/screen/screen.test.mjs`: the words, the whole cups and the form.
