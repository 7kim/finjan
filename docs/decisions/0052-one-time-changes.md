# 0052: One cup can change the dose and ratio, and the hub scales every pour

- Status: Accepted; the taste of a scaled cup is still to be tried on the machine.
- Date: 30 Dec 2026
- Ticket: #171, with #59 (FR-10)
- Source: issue #171 with the defaults agreed on 28 Dec 2026.

## Decision

- **Dose and ratio only.** Grind, temperatures, flow, pauses and patterns stay as saved. A dose goes up or down by 1 g and a ratio by 0.5, the machine's own steps.
- **The hub does the maths**, so the Pi, the iPhone and any later screen get one answer. A brew request carries the two numbers, never a recipe, and the hub scales its own saved copy.
- **Every pour scales by the same factor, in whole ml.** The total is dose times ratio, cut to whole ml. The ml lost in cutting each pour go back to the pours that lost most, so no pour is 1 ml or more from its exact share. The screens show each rounded pour with its exact amount.
- **A bypass scales by the same factor.** It is outside the ratio, but keeping it whole would change how strong the cup is.
- **The limits check runs twice**: in the preview, where the reason shows and Brew once and Save as new are off, and again before sending, like any brew.
- **Brew once is an ordinary brew.** It has the same ready check, queue, low-water warning and rating. The brew keeps the settings it was sent with and a mark, so beans, water, caffeine and cost follow what was really brewed.
- **Save as new is an ordinary made recipe** (#42, #43). The iPhone opens the editor on the new settings. The Pi has no keyboard, so it names the recipe after its dose and ratio.
- **A bag with less left than the recipe needs** offers the recipe at the whole grams left, at its own ratio. It isn't offered when that is outside the limits, or for xPods and tea, which take no beans from a bag.
- **The iPhone can now brew any recipe of its own person**, through this screen (`POST /phone/brews`). Whose it is still comes from the phone alone. **Brew my usual** stays the one-tap way.
- **Guests aren't offered it.** They keep nothing, so there is nothing to save or compare.

## Known limits

- A changed request waiting in the queue is lost if the hub restarts, like every waiting request.
- A retry with the same `Idempotency-Key` gives back the first request, even if it names another dose or ratio. The screens make a new key for each tap.
- The offer uses Finjan's count of the grams left, which can differ from the real bag.

## Tests

- `tests/test_one_time.py`: scaling and rounding at every whole dose from 5 to 18 g and every ratio from 1:5 to 1:25, and brews, the queue, the bag and the tank through the real brew action on the simulator.
- `tests/iphone_app/adjust.test.mjs`: the screen, the limits, Brew once, Save as new and the nearly empty bag.
