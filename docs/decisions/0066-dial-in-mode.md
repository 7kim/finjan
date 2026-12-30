# 0066: A bean is dialled in with three cups that differ only in grind

- Status: Accepted; not tried with real beans yet, and the size of the grind step is to be tuned by tasting.
- Date: 31 Dec 2026
- Ticket: #93. Spec: FR-20
- Source: issue #93, decision records 0034 (ratings), 0052 (one cup's changes), 0057 (the cards) and 0064 (taste scores). The step and its direction are general brewing practice, not measured on Hakim's machine.

## Decision

- **Only the grind changes**, by 4. The first cup is the chosen recipe as saved, so a better cup is down to the grind.
- **Each rating decides the next cup.** The second goes finer, or coarser when the first tasted more bitter than acidic. The third goes on the same way if the second was better, and else to the other side of the first. At the end of the grinder's range it goes the other way.
- **Finjan plans the cups, not an AI.** It works with no AI key, and Gahwaji's skill button opens the same screen.
- **Each cup is an ordinary brew**, shown as a card first, with the same ready check, queue, bean count and rating. The hub picks the grind, so no request can name one.
- **The next cup waits for a rating**, given after the brew or on the dial-in screen. A cup that failed or was stopped is brewed again.
- **It is tied to the bag in use when it started.** With another bag in use, the next cup is refused.
- **The best rated cup becomes a new recipe named after the beans**, once the person confirms. On a tie, the earlier cup wins. The starting recipe stays as it is.
- **The cups are found in the history**, by person, bag, recipe, dose, ratio and grind. Only the plan is kept (`dial_ins`, migration 0039), so a restart loses nothing. The plan also keeps which recipe came from which bag.

## Known limits

- Each person has one dial-in open at a time, on the iPhone only.
- Test cups count in the starting recipe's average rating, as every cup changed for once does.
- My cups doesn't show the grind of each cup. The dial-in screen does while it is open.

## Tests

- `tests/test_dial_in.py`: how the next grind is chosen, a whole dial-in on the simulator, and what is refused.
- `tests/iphone_app/dial_in.test.mjs`: the screen, from start to saved recipe.
