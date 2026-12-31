# 0084: The screensaver names a coffee, in one of three modes, with the clock on the machine

- Status: Accepted. Not tried on the Pi yet.
- Date: 1 Jan 2027
- Asked for by Hakim after #225. Changes decision 0072, where the clock and the beans left stood under the name.

## Decision

- **The clock is lights on the drawn machine**, above its knobs, 8 mm wide on the 5-inch screen. Hakim chose the place and the size on a preview.
- **A coffee stands under the name**, for five minutes, then fades to the next.
- **Three modes, one choice for everyone**, on the iPhone's home: our bag and examples (where it starts), our bag only, or example coffees only. With both, the bag comes every other time. With no bag in use, or an empty one, both shows only examples, and our bag only shows no coffee.
- **Only the bag says "In the machine".** The examples are Omar's 12, and never do.
- **The colour is the coffee's own**, from Omar's kit, on its name and a soft light at the diamond. A bag has the artwork's gold.
- **First Roast shows the coffee the touch interrupted.** The animation at the browser's start still picks its own example, as the hub may not have answered yet (decision 0071).
- **A bag can have a variety and a process**, as typed, both optional. A bag already added gets them with **Variety and process**. An origin or variety that is already in the bag's name isn't said twice.
- **The beans left moved** to the bottom line, beside the next brew, so they never seem to be the example's.

## Known limits

- The beans in the clips look the same for every coffee, because they are part of the film.
- The clock is too small to read from across the room.

## Tests

- `tests/screen/splash.test.mjs`: the modes, the words and the label. `tests/screen/screen.test.mjs`: First Roast has the same coffee. `tests/test_screensaver.py`: the choice, the bag and the migration.
