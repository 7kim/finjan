# 0034: A cup is rated from 1 to 5 in one tap after a finished brew, for the brew's own profile, and a skip sends nothing

- Status: Accepted; the 1 to 5 scale, which brews the screens ask about, the mean per recipe and changing a score are working defaults for Hakim to confirm.
- Date: 27 Dec 2026
- Ticket: #55. Spec: FR-29 (US-19), FR-15, FR-49

## Decision

- **A score from 1 to 5, in one tap.** After a finished brew, the result screen on the Pi and the iPhone app's progress screen show five buttons, 1 to 5, with "Didn't like it" under 1 and "Loved it" under 5, and a Skip button. One tap on a score saves it. The tapped score fills in at once and the line under it says "Saving your rating…", then "Thanks. You gave this cup 4 out of 5. Tap another score to change it." or, when it wasn't saved, "Finjan couldn't save your rating. Tap a score to try again."
- **Skip sends nothing.** It only hides the scores. Done, Back and the next brew work whether the cup was rated, skipped or neither, so a rating never holds up a brew (FR-29). Nothing is stored for a skip, so the hub has no "unrated" state to clear.
- **The rating is the brew's own profile's (FR-49).** It counts for whoever the brew belongs to, whichever surface rated it, so a brew from #32's name tap on the Pi is rated for the person who tapped. The guest keeps no ratings (Q-03, decision 0017), and the screens don't ask after a guest's brew.
- **Core.** `finjan.core.ratings` has `rate_brew` (score, checks, save), `get_rating` and `profile_ratings`. `Hub.rate_brew(brew_id, score, source=)` and `Hub.rate_brew_from_phone(secret, brew_id, score, source=)` are the two doors; each writes one `cup_rated` activity log entry for the brew's profile, with `score N` as its detail (decision 0018). A phone that tries another profile's brew gets `not_your_brew`, logged as a failed rating for the phone's own profile.
- **Which brews can be rated.** One the machine started and that has ended, however it ended: finished, stopped, failed during the brew or interrupted (#40), since each may have left a cup. A brew that never started, or is still running, is `brew_not_rateable` (409). The screens offer the scores only after a finished brew.
- **A second score replaces the first.** One rating per brew (`cup_ratings.brew_id` is unique), so a mistap is fixed with another tap.
- **The rating sort (decision 0031) now has data.** A recipe's `rating` in a profile's list is the mean of that profile's own scores for its cups of that recipe, rounded to one decimal place. `Hub._sorted_recipes` passes `profile_ratings` to `profile_recipe_stats`, as 0031 planned; the sort itself is unchanged. "No cup ratings yet, so this list is in name order." still shows for a profile that has rated none.
- **API.** `PUT /api/v1/brews/{brew_id}/rating` (`rateBrew`) with `{"score": 1..5}`, for the Pi and later the MCP server. `PUT /api/v1/phone/brews/{brew_id}/rating` (`rateBrewFromThisPhone`), over the tailnet only, takes the profile from the `finjan_phone` cookie (decision 0026) and refuses another profile's brew. Both answer with the `CupRating` (`brew_id`, `profile`, `recipe_id`, `score`, `rated_at`) and need the `Finjan-Surface` header. A score outside 1 to 5 is `invalid_request` (422) at the API; core refuses it too, as `rating_out_of_range`, for callers that don't go through the API's models. `docs/api/openapi.json` is regenerated.
- **Storage.** Migration 0020 adds `cup_ratings`: `brew_id` (unique, to `brews.id`), `profile` (to `profiles.id`, indexed), `account_recipe_id`, `score` and `rated_at` (UTC). Its `down_revision` is 0014, the newest migration on main when this branch was cut. The table isn't in the restore test's only-growing list (decision 0028), because a changed score is an update, not a new row.
- **Arabic and English (decision 0029).** Every word of the panel is in the catalog under `rating.*`, and the three new error codes have `hub.*` words in both languages. The score buttons show Western digits in both languages, and their spoken labels read "4 out of 5" or "4 من 5".
- **Each surface has its own small module**, `pi_screen/rating.js` and `iphone_app/rating.js`, the same apart from the route, so the screen scripts only offer, redraw and hide it.

## Working defaults (spec gaps)

FR-29 says only "After each brew, the person can give a quick score in one tap, or skip. A skipped rating doesn't block the next brew." These are the choices this ticket made:

- **The scale is 1 to 5**, whole numbers. The spec gives no scale; five is quick to read on the Pi and the iPhone and leaves room for "fine" in the middle. Stage 5's dial-in mode (FR-20), blind test (FR-22) and suggestions (FR-34) can read the same scores.
- **The screens ask only after a finished brew.** The API also takes a stopped, failed-during-brew or interrupted brew, so a later screen (history, #56) can rate those cups too.
- **A recipe's rating is the mean of its rated cups**, so one bad cup doesn't sink a recipe brewed well many times.
- **A score can be changed by tapping another**, on the same screen. There is no way to remove a rating yet, and no rating from brew history yet.
- **Skip is not remembered.** If Hakim wants an unrated cup asked about again later, for example from history, that is a new ticket.
- **Brew history doesn't show the rating yet.** Insights (#56) can read `cup_ratings` when it needs to.

## Why

- A score per brew, not per recipe, keeps what actually happened, and the mean per recipe follows from it; later features (FR-20, FR-34) need each cup's score.
- Tying the rating to the brew's own profile means no surface has to say whose cup it was, so a phone can't rate for someone else, and the Pi needs nothing new for #32's name tap.
- A skip that sends nothing can't fail, so it can't block anything.

## Tests

- `tests/test_cup_ratings.py`: who a rating belongs to, which brews can be rated, the guest, scores out of range, replacing a score, each profile's mean of its own cups only, the rating sort for two profiles, the log entry and a refused one, a phone rating only its own cups; through the API on the simulated xBloom Studio, rating a cup from the Pi, skipping the next and brewing a third, then sorting by rating; and the iPhone's usual, rated through the phone route.
- `tests/test_api_contract.py`: 12 cases for the two new routes and every status they document.
- `tests/screen/rating.test.mjs` and `tests/iphone_app/rating.test.mjs`: the scores show after a finished brew only, one tap sends one score and shows at once, a second tap changes it, Skip sends nothing and the next brew starts, an unsaved rating says so, and Arabic.
- `tests/test_restore.py`: the older-backup test also drops `cup_ratings`, the table this migration adds.
- All values are fake. Nothing reaches xBloom or a machine.

## What follows

- #56 (insights) and #95 (what should I brew?) read each profile's ratings.
- #93 (dial-in mode) and #102 (blind taste test) ask for a rating after each test cup with the same scores.
- #32's Pi brew flow rates for the person who tapped their name with no change, since the rating follows the brew.
