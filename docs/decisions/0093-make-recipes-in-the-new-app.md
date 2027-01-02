# 0093: Making recipes in the new phone app: four numbers first, and every setting behind them

- Status: Accepted
- Date: 3 Jan 2027
- Ticket: #258. Adds to decisions 0086 and 0092. Keeps the rules of 0033, 0040 and 0042.
- Source: issue #258 and the design in `docs/design/`, approved by Hakim on 1 Jan 2027.

## Decision

- **New recipe asks for a name and four numbers**: coffee, ratio, heat and grind, as in the design. They start from today's new recipe, 15 g at 1:16. The water is split in three pours: a sixth to bloom, then two alike. **Change every setting** opens today's pour-by-pour editor on the same page, with the numbers chosen so far.
- **The app holds no limit of the machine** (decision 0033). The hub checks each save and names the fields; each problem shows beside its field, and the first one gets the focus, as it may be off the screen. What is left shows over the button.
- **What was typed is kept for that place in the history**, in memory, so coming back from **History** finds it again. Restoring a version takes its place, as the editor then shows the restored one. Change this cup (decision 0092) uses the same.
- **Only a recipe made in Finjan can be edited.** Its page has **Edit this recipe**. The other recipes are the xBloom app's own: **Change this cup** saves a changed copy.
- **A recipe made here shows at once**, under **Recipes you made** on the Recipes tab, with where it stands on its way to the xBloom app. It moves to the list once its sync has run, as it can brew only then. After an edit, its page says that the change is still on its way, and shows the recipe as it would brew now.
- **A shared link or QR code shows the recipe first** (decision 0042). One outside the limits opens in the editor with each problem already beside its field. The camera opens from **Scan a QR code**, and the phone sends the hub only the picture's grey levels.
- **Both apps share the editor's rules.** `editor_logic.js` and `shared_logic.js` moved from today's app to `src/finjan/api/i18n/recipe_editor.js` and `shared_recipe.js`, unchanged, so the two apps can't disagree while both exist.

## Tests

- `web/tests/recipes.test.tsx`: the four numbers, each problem beside its field, what was typed after History, and the shared preview.
- `web/tests/browser/make.spec.ts`: on a real hub, make a recipe, break a limit, edit, restore, and add one from a link and from a QR picture, at every iPhone width. The codes and links are made up.
