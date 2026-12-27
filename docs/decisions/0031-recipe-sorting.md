# 0031: Recipe lists sort in core by each profile's own favourites, brews and ratings, and each surface keeps its last sort

- Status: Accepted; the sort orders, what counts as a brew and where the choice is kept are working defaults for Hakim to confirm.
- Date: 27 Dec 2026
- Ticket: #46. Spec: FR-15 (US-13), FR-49

## Decision

- **One sort, in core.** `finjan.core.recipes.sort` orders a profile's local recipes. `sort_recipes` is a plain function of the recipes and that profile's own stats; `profile_recipe_stats` reads them from the database. The hub's `recipes(sort)` and `profile_recipes(profile_id, sort)` use them, so the Pi, the iPhone and later the MCP server get the same order for the same data.
- **Five orders**, as the API's `sort` query names them:
  - `name`: by name. Still the default, so every list that asks for no sort is as before.
  - `favourite`: the profile's favourites first, then the rest, each group by name.
  - `rating`: highest rated first, then recipes with no rating, by name.
  - `recent`: last brewed first, then recipes the profile never brewed, by name.
  - `most_used`: brewed most often first. A tie goes to the one brewed last, then by name.
  - Every order ends by name, then by the recipe's id in the xBloom account, so it is the same on every call.
- **Each profile's own data only (FR-49).** A profile's sort reads its own favourites (`profile_favourites`), its own brews (`brews.profile`) and, later, its own ratings. Another profile's, the guest's included, never move a recipe in its list. The guest keeps no list to sort (`profile_keeps_nothing`, decision 0017).
- **What counts as a brew:** one whose start the machine acknowledged (`started_at` set), however it ended: finished, stopped, failed during the brew or interrupted by a restart. A brew that failed before the machine started it (busy, not ready, a refusal) wasn't a use, so it doesn't count.
- **Ratings arrive in stage 3** (#55, FR-29). Until then every rating is `null`, the rating sort keeps name order, and the list says so. `profile_recipe_stats` already takes the profile's ratings, so #55 only has to pass them in.
- **A list says when it fell back to name order.** `sort_note` is a plain line when the profile has nothing yet for the sort: "No cup ratings yet, so this list is in name order.", "No brews yet, …" or "No favourites yet, …". `null` otherwise, and for an empty list.
- **API.** `GET /api/v1/recipes` (Hakim's stage 1 list) and `GET /api/v1/profiles/{profile_id}/recipes` take `?sort=` and answer with `sort` and `sort_note`. Each recipe in a list now also has `favourite`, `brews`, `last_brewed_at` and `rating`, from the list's profile. An unknown sort is `invalid_request` (422). These are reads, so they write no activity log entry and need no `Finjan-Surface` header (decision 0018).
- **The Pi touchscreen** has a row of sort buttons over the recipe list (Name, Favourites, Rating, Recent, Most used), at least 64 px, the chosen one filled in. It shows the hub's order with recipes that can't brew still last, and each recipe's line adds "Favourite" and, for the recent and most-used sorts, how many times it was brewed. It lists Hakim's recipes, as before; picking a person on the Pi is #32.
- **The iPhone app** has a "Your recipes" panel on its home screen with the same buttons. It lists only the phone's own profile's recipes, by the profile id the hub gave when the phone opened (decision 0026), so there is still no profile picker. It only reads; brewing from the phone is #34.
- **Arabic and English (decision 0029).** The button labels, each recipe's line and the notes are in the catalog (`sort.*`, `recipe.*`, `app.recipes_*`). In English the screens show the hub's `sort_note` as written; in Arabic they show `sort.note.<sort>`, the same way the screens show the hub's other messages by code.
- **The chosen sort is kept on each surface**, in the browser's local storage: one for the Pi screen, one per profile on a phone. Nothing is stored in the hub, so there is no migration.

## Working defaults (spec gaps)

FR-15 says only "Recipes sort by favourite, rating, most recent or most used, per profile." These are the choices this ticket made:

- **Default order: name.** It keeps today's lists unchanged until Hakim picks a default.
- **Favourites by name**, not in the order they were marked, so a long list is easy to scan.
- **Rating with no ratings** keeps name order and says so (the ticket's note).
- **A brew counts once the machine started it**, as above.
- **The guest's brews count for nobody**, until Q-23 (#23) says whose history counts guest brews.
- **The sort is kept per surface, not per profile in the hub.** If Hakim wants his choice to follow him from the Pi to his phone, it moves to a column on `profiles` and a `PUT` route.

## Why

- Sorting in core keeps the rule in one place for every surface (FR-48, NFR-24), and a pure function is easy to test with two profiles' data.
- Counting only started brews means a busy machine or a missed ready check doesn't make a recipe look used.
- Keeping the sort in the browser needs no database change and no change route, and each Pi screen or phone opens where it was left.

## Tests

- `tests/test_recipe_sort.py`: two profiles with the same recipe ids and their own favourites and brews each see their own order for every sort; stopped and interrupted brews count, failed-before-start brews don't; the guest's brews count for nobody; rating order once ratings exist; ties; a note for each sort with nothing to go on; through the API, the new fields, an unknown sort and the guest.
- `tests/test_api_contract.py`: `?sort=` on both list routes against the document, and the new 422.
- `tests/screen/*.test.mjs` and `tests/iphone_app/*.test.mjs`: the sort buttons, the hub's order with recipes that can't brew last, each recipe's line, the note, and the kept choice; the phone asks only for its own profile's list.
- All values are fake. Nothing reaches xBloom or a machine.

## What follows

- #55 (cup ratings) passes each profile's ratings to `profile_recipe_stats`; the rating sort then works with no other change.
- #32 (Pi brew flow) shows the person's own list on the Pi with `GET /profiles/{profile_id}/recipes?sort=`.
- #34 (brew my usual from the iPhone) can brew from the phone's list.
