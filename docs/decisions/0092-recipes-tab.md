# 0092: The Recipes tab in the new phone app: one tap to a recipe, and its own page confirms

- Status: Accepted
- Date: 3 Jan 2027
- Ticket: #257. Adds to decisions 0086 and 0091. Keeps the rules of 0031, 0038, 0052, 0079, 0085, 0089 and 0090.
- Source: issue #257 and the design in `docs/design/`, approved by Hakim on 1 Jan 2027.

## Decision

- **The list has four orders**: Most used, Recent, Rating and Favourites. The order is kept on the phone for each person, in the same place as today's app keeps it. Name order is not in the design, so a phone that had it opens on Most used. Recipes that can't brew come last, and their page says why.
- **The hub's recipe lists now have `dose_g`**, as the design's list shows the coffee. Without it the app would ask the hub once for each recipe.
- **A recipe's own page confirms.** It lists what must be in place and ends in **Confirm and brew**, as in the design, so it needs no second Confirm. The filter rinse and the decaf advice show there too, and the button ignores a tap in its first 0.7 seconds, as on Confirm. After a rinse, the word to empty the cup stays on the way from this page through **Change this cup** to Confirm. The button is at the end of the page, after the list it confirms.
- **Favourite, My usual and On the guest menu** are buttons that stay pressed, each saved as it is tapped. Only the owner's phone has the last one (decision 0090). Tapping My usual again leaves the person with none.
- **Change this cup** asks the hub for the numbers after each tap (decision 0052), and brews or saves only the answer to what is on the screen. It has the steps of today's app: 1 g, 0.5 of ratio, and ice from 10% to 60%, with 40% to start with. The design counts ice in grams; the app keeps the hub's percentage and shows the grams under it. Coming back from Confirm finds the change again.
- **Save as a new recipe** saves at once, with no editor. The name is the recipe's own with "iced" after it when it is, then the next number that is free, such as **House omni 2**. Once it is saved the button waits for another change, so a second tap saves nothing twice.
- **The queue says what was changed.** A brew request has `one_time`: the dose, ratio and ice asked for. A phone that was closed while its iced cup waited now still says how much ice to put in at its turn, and can offer **Brew anyway**, which decision 0091 left out. A dial-in's test cup has a grind of its own, which no screen can ask for, so it says `null`.

## Left for other tickets

- Making, editing and restoring recipes, and bringing one from a link or a QR code: #258. A recipe saved here shows in the list once its sync to xBloom has run. Someone with no xBloom account sees theirs only in today's app until #258.

## Tests

- `web/tests/recipes.test.tsx`: the order and its column, the marks, a changed cup, its name and the limits.
- `web/tests/browser/recipes.spec.ts`: on the simulated machine, sort, sync, mark, change a cup to iced, save it and brew it, at every iPhone width.
- `tests/test_one_time.py` and `tests/test_api_contract.py`: what the queue says about a change.
