# 0079: An iced cup is the same recipe with ice in place of some of the water

- Status: Accepted; the settings are the defaults proposed on #174, for Hakim to confirm. The taste, and whether the cup fits, are still to be tried on the machine.
- Date: 31 Dec 2026
- Ticket: #174
- Source: issue #174 and its triage note, and decision records 0041 (writing to xBloom), 0052 (one-time changes), 0074 (blind test).

## Decision

- **It is part of changing a recipe for one cup**, whose button is now **Change or make iced**. A share of the water becomes ice, at the same dose. It starts at 40% and moves by 5%, from 10% to 60%.
- **The cup ends with as much liquid as the hot one.** The machine's ratio moves in steps of 0.5, so the hot water is the nearest it can make, and the ice is exactly the water that is missing, 1 ml as 1 g. The dose and grind stay, and every pour scales by the same factor (0052).
- **Nothing is cut to fit.** Outside the machine's limits, such as under 1:5, the reason shows and it can't be brewed or saved.
- **A person adds the ice.** The ready check's cup line becomes "A cup with 98 g of ice under the dripper". The machine only pours the hot water, and the tank only counts that.
- **A saved iced recipe keeps its ice** in Finjan's own copy, `ice_g`. xBloom has no field for it, so each sync puts it back from the recipe made in Finjan. A later change of dose scales the ice too.
- **Melting and taste are called estimates.**
- **Not in a blind test**: putting ice in one cup would give it away.

## Known limits

- In the xBloom app, or from a share link, an iced recipe is only its hot water. Its suggested name ends in "iced" for that reason.
- The ice isn't weighed or checked by the machine.
- Gahwaji sees a recipe's ice and keeps it, but can't ask for a one-time iced cup.

## Tests

- `tests/test_iced.py`: the maths at every dose and share, the limits, a saved iced recipe, a brew, and the blind test.
- `tests/test_write_to_xbloom.py`: the ice after a write and a sync.
- `tests/iphone_app/adjust.test.mjs`: the button, the ready check, Brew once and Save as new.
