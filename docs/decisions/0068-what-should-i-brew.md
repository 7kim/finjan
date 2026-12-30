# 0068: The hub answers "What should I brew?", with no AI

- Status: Accepted; the weights are a working default, to be tuned with real ratings.
- Date: 31 Dec 2026
- Ticket: #95. Spec: FR-34
- Source: issue #95, and decision records 0034 (ratings), 0043 (beans), 0053 (the cut-off) and 0058 (the skills).

## Decision

- **Up to three of the person's own recipes**, best first, each with why. Only recipes that can brew count.
- **Their own mean rating decides.** One with no rating counts as 3. A habit adds 0.5, and the usual or a favourite adds 0.25. One rated below 3 is offered only when there is nothing better.
- **The time of day comes from their own cups.** Two or more cups of a recipe started within 2 hours of now make a habit. Finjan has no fixed idea of a morning or an evening coffee.
- **A recipe that takes beans needs a bag with enough left for its dose.** The bag in use comes first, then the oldest that isn't still resting. With no bag ever added, Finjan can't know, so beans are left out of it.
- **After their caffeine cut-off, only tea and recipes with a decaf bag** are picked. With neither, Finjan says so. The cut-off still stops no brew: the recipe list is unchanged.
- **A pick brews through the usual ready check.** When it needs another bag, the button says "Use Guji and brew", and puts that bag in use first. If that fails, nothing opens, so a cup is never counted from the wrong beans.
- **One answer everywhere.** The iPhone's button, Gahwaji's skill and what Gahwaji is told in the chat are the same picks, so it works with no AI key.

## Known limits

- A rating belongs to a recipe, whatever beans it was brewed with.
- Beans are shared, so using another bag makes it the bag in use for everyone.
- Finjan doesn't count xPods or tea, so it can't tell whether there are any. After the cut-off no xPod is picked, since Finjan can't tell a decaf one.
- It isn't on the Pi's screen yet.

## Tests

- `tests/test_picks.py`: the order, the habit, the beans, the cut-off, and each person's own.
- `tests/iphone_app/picks.test.mjs`: the screen, and the bag put in use first.
