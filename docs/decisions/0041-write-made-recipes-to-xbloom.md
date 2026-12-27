# 0041: Recipes made in Finjan are written to the maker's own xBloom account by that profile's sync, and a failed write waits for the next one

- Status: Accepted; when the write runs, who wins when both apps change a recipe, a recipe deleted in the xBloom app, and the iPhone's status line are working defaults for Hakim to confirm. To check on both iPhones and in both xBloom apps.
- Date: 27 Dec 2026
- Ticket: #44. Spec: FR-13, US-11, FR-12, NFR-14, NFR-16. Builds on #41 (decision 0019) and #42 (decision 0033).

## Decision

- **The sync writes, then reads.** Each sync run of a profile (decision 0010, one per profile since decision 0019) first writes that profile's waiting recipes made in Finjan to the profile's own xBloom account, then pulls the account as before. So the same run brings each written recipe back as a synced copy, and it is on that profile's brew list and can be the usual, with no change to the brew path (decision 0033's "brewing them" gap closes here).
- **It goes to the maker's account only.** The write signs in with the login of the profile that made the recipe (`[xbloom.<name>]` in the Pi-only secrets file, NFR-10). Hakim's recipes go to Hakim's account and the brother's to his; nothing is ever written to the other one.
- **A save starts the write at once.** After `POST` or `PUT` on `/api/v1/profiles/{profile_id}/made-recipes`, the hub runs that profile's sync once the answer has gone back (`Hub.write_to_xbloom`), so the recipe reaches the person's xBloom app within seconds rather than at the 30-minute timer. The save's answer says `waiting`; reading the recipe again shows `written`. A sync already running for that profile finishes first, and the write follows it.
- **What waits.** Every save counts (`saves` on `made_recipes`: 1 when made, one more per change). A recipe waits while the save last written (`xbloom_written_save`) isn't its newest. A new recipe is added to the account; a recipe already written is changed in place by its id there (`xbloom_recipe_id`), so the xBloom app shows one recipe, not a copy per change. A recipe made before this migration counts as saved once and not yet written, so the next sync writes it.
- **A failed write.** The recipe stays in Finjan as it was. The failure is logged as a warning (recipe, profile, xBloom's reason, never the password), kept on the recipe (`xbloom_write_error`, `xbloom_write_failed_at`), counted on the sync run (`write_failed`), and the recipe is tried again at the profile's next sync, on the timer or on demand. One recipe failing doesn't stop the others in the same run, and a failed write doesn't stop the pull. A new save clears the old failure, because it was about the save before.
- **A change during a write.** If a recipe is saved again while its write is on the way, the write's account id is kept, but the recipe still waits, so the next run writes the newer save over the same recipe.
- **The driver.** `XBloomAccount.write_recipes` signs in once per run and uses xbloom-py 0.8.0's own `create_recipe` and `update_recipe` (the pinned `cloud` extra, decision 0003); no new library. `cloud_recipe` turns Finjan's recipe into xbloom-py's shape and is the exact opposite of the reader (`account_recipe`): a test sends a recipe through xbloom-py's body builder and back through its parser and gets the same recipe. Core only sees `RecipeWriter`, `RecipeToWrite` and `WriteOutcome` under Finjan's names, so the layer check still keeps xbloom-py in the driver.
- **API.** Each made recipe has `xbloom`: `state` (`written`, `waiting`, `failed` or `no_account`), `account_recipe_id`, `written_at`, `error` and `failed_at`. The sync answer has `written` and `write_failed`. `recipe_sync_runs` has the same two counts. Migration 0027 adds the columns, after 0019.
- **The iPhone.** Each recipe in "Recipes you made" has one more line: "In your xBloom app", "Going to your xBloom app at the next sync", "Not in your xBloom app yet. Finjan tries again at the next sync." or "Not in an xBloom app: this profile has no xBloom account linked.", in English and Arabic (#31).

## Working defaults (spec gaps)

FR-13 says what is written and where; it doesn't say when, or what happens when both apps change a recipe. These are the defaults taken, for Hakim to confirm or change:

- **When it is written.** At once after each save, and again at every sync (every 30 minutes, decision 0010, and Sync recipes) until it is in. The spec sets no time.
- **Finjan's save wins.** A recipe made in Finjan is changed in Finjan. If it is also changed in the xBloom app, the synced copy on the brew list follows the xBloom app until the next save in Finjan, which writes Finjan's version over it. Finjan's own copy (the one the editor opens) isn't changed by the xBloom app. Reading the xBloom app's changes back into the editor would be a later change.
- **Deleted in the xBloom app.** Finjan doesn't put it back by itself. The next sync marks the synced copy as gone (decision 0010, the copy stays brewable), and the next save of that recipe in Finjan adds it to the account again as a new recipe.
- **Deleted in Finjan.** There is still no delete (decision 0033), so nothing is ever removed from an xBloom account.
- **Synced recipes are still changed in the xBloom app.** The editor still only changes recipes made in Finjan (decision 0033). Editing a synced recipe in Finjan and writing it back would be a later ticket.
- **No account linked.** The recipe waits, shown as `no_account`, and is written by the first sync after the profile's login is linked. The guest keeps no recipes (decision 0017), so has nothing to write.
- **No activity log entry for the write.** The save already has one (`recipe_made`, `recipe_changed`, decision 0018); the write's outcome is on the recipe, in the hub's log and on the sync run.

## Why

- Writing inside the profile's own sync reuses its sign-in, its lock (so a write and a pull of the same account never overlap) and its timer, and gives the retry for free: "tried again on the next sync" is literally the next run.
- Counting saves, not comparing times, means two saves in the same instant can't hide one from the write.
- Keeping the account id even when the recipe changed mid-write means a recipe is never added twice.

## Tests

- `tests/test_write_to_xbloom.py`: a new recipe goes to the maker's account and comes back brewable on that profile's list; a change is written over the same recipe, with no second copy; a written recipe isn't written again; each profile's recipe goes to its own account; a refused sign-in and an unreachable xBloom keep the recipe, log it (without the password), show `failed`, and the next sync writes it; one recipe refused doesn't stop another; a save after a failure clears it; a failed pull still counts the writes; a change during a write keeps the id and waits; a recipe deleted in the xBloom app is added again at its next change; a profile with no account waits until linked; every setting comes back the same through Finjan's account shape; on the iPhone, a save shows `waiting`, then `written`, and is on the brew list; a failed write shows on the recipe; the sync answer counts writes; a broken sync never fails a save; migration 0027 up and down.
- The real driver against canned answers: it adds a new recipe and changes a known one, with the right endpoints and ids; what it sends reads back through xbloom-py's own parser as the same recipe, with bypass, the grinder off, room temperature and boiling point; one refused recipe, no id, no connection and a hang each fail alone; a refused or unreachable sign-in writes nothing; nothing to write signs in to nothing; a value xBloom has no code for fails that recipe.
- `tests/iphone_app/editor.test.mjs`: each state's line in English and Arabic, after a language switch, and no line when the hub says nothing.
- `tests/test_restore.py`: the older backup is now made by taking a copy of the live database down to 0013 with the migrations themselves, so it keeps working as migrations are added (0027 adds columns, which dropping tables by hand missed).
- Every login and answer is fake. Nothing reaches xBloom, Hakim's account or his brother's.

## What follows

- **For Hakim, on both iPhones:** make a recipe in Finjan on your iPhone, then open your xBloom app and find it under My Recipes. Change its dose in Finjan, and check the xBloom app shows the change on the same recipe, not a copy. Have your brother do the same on his iPhone, and check his recipe is only in his xBloom app, not yours. Then check that the recipe is on the Pi's list for each of you and brews.
- **To check against the real service:** that xBloom takes Finjan's recipes as the xBloom app makes them (name, dripper, pours, temperature codes, bypass); xbloom-py's create and update calls were read, not tried on a live account here.
- #43 keeps every version (each save would still be written, newest first); #45 adds recipes from a QR code or a link, which this would write to the account too if they are kept as made recipes.
