# 0081: The water test is one tap and one question, and water shows in ml

- Status: Accepted. Not tried on the real machine yet.
- Date: 1 Jan 2027
- Ticket: #243. Changes the readings of decision 0036.
- Source: the owner's note after brewing on the real machine (firmware V12.0D.530), the machine's own status reply and notifications, xBloom's help page on [settings](https://tbdxsupport.zendesk.com/hc/en-us/articles/25198572238875-Settings), and the reviews at [coffeegeek.co](https://coffeegeek.co/equipment/coffee-machines/pour-over/test-xbloom-studio) and [behance.net](https://behance.net/gallery/198443959/xBloom-Studio).

## What the machine's own screen shows

While it pours: the pour, a timer and the amount of water poured. Its settings choose g, ml or oz for amounts and °C or °F for temperature. The machine tried here is set to ml and °F.

Over Bluetooth it reports both the water poured (40523, in ml) and the weight on the scale (20501, in grams). They are different numbers: the grounds keep about 2 g of water for each gram of coffee.

## Decision

- **While brewing, Finjan shows the water poured, out of all the recipe's water**: `96 of 150 ml`. It is the machine's own reading, not worked out from the weight. With it stay the pour, the time left and the target temperature. The weight is no longer on the live panel; the API still has it as `grams`.
- **What is poured or drunk is in ml; what is dry is in grams.** Beans and ice stay in grams. Coffee in the cup, on the result and the graph, is the scale's reading with 1 g as 1 ml.
- **Temperature stays in °C**, as the recipes are written, whatever the machine is set to.
- **The water test is a built-in brew**: 45 ml at room temperature with grind 0, as the water-only brews that finished on the real machine. **Test water** is on the Pi's first screen, with no name to tap, and in the iPhone's water tank panel.
- **One question, then one screen.** It asks for an empty cup, and **Yes, test it** starts it. That tap is the person's ready check. Then the screen says **Testing the water…** with one button, **Stop**, and ends with **The water works** or the reason it didn't. **Try again** asks the question again.
- **It is no cup.** Its id has the filter rinse's prefix, so everything that leaves a rinse out (decision 0077) leaves it out too, and only the tank counts its water. From the Pi it is the guest's.
- **It never waits in the queue** and only a person can start one, as for a rinse. The tank's estimate doesn't hold it back, because the person just looked. The machine still refuses when its own switch says there is no water.
- **The Pi shows the firmware warning once.** It was at the top of the screen and again under each result.

## Tests

- `tests/test_water_test.py`, `tests/i18n/water_test.test.mjs`, the two operations in `tests/test_api_contract.py`, and the water reading in `tests/test_brew_tracker.py` and `tests/test_live_brew.py`.
