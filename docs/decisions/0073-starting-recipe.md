# 0073: A new bag starts from a cup you liked, or from a small table

- Status: Accepted; the numbers are general brewing practice, to be tuned by tasting.
- Date: 31 Dec 2026
- Ticket: #94. Spec: FR-21
- Source: issue #94, and decision records 0034 (ratings), 0043 (beans) and 0066 (dial-in).

## Decision

- **The person's own cups come first.** Of their finished cups rated 4 or 5, the nearest one is the start: the same beans, or else the same country, or else the same roast. Then the better score, then the later cup. What was really brewed is used, with any change for that one cup.
- **A cup of another roast is moved.** From one roast to the next, darker is 4 coarser and 2 or 4 degrees cooler.
- **With no such cup, Finjan has its own start**: 15 g in the Omni at 1:16 in three pours. The roast decides the grind (56, 60 or 64) and the heat (94, 92 or 88 °C). Beans from Ethiopia, Kenya, Rwanda or Burundi get 1:17, and from Brazil, Indonesia, India or Vietnam 1:15.
- **The roast is new on each bag**, chosen on this screen: light, medium or dark. Until then it counts as medium. A blend of several countries counts as no country.
- **The country is read from the origin and the name**, in English or Arabic, from a short list of countries and regions.
- **Finjan works it out, not an AI**, so it needs no key.
- **It is always inside the machine's limits.** Each move stops at a limit, and a liked cup that no longer passes the check is left out.
- **It only suggests.** The person adds it to their own recipes, or changes it in the editor first. Then dial-in mode finds the best grind.
- Decaf starts only from decaf cups, and the other way round.

## Known limits

- Processing, such as washed or natural, isn't on a bag, so it changes nothing.
- It is on the iPhone only, and Gahwaji doesn't offer it yet.

## Tests

- `tests/test_first_recipe.py`: the origins, the roasts, every start against the limits, whose cup is used, and that nothing is saved.
- `tests/iphone_app/first_recipe.test.mjs`: the screen.
