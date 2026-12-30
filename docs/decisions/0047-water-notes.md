# 0047: A brew is noted with the water in use, from a short list the household edits

- Status: Accepted; one water in use, noting it at the start, shared waters, how a rename and a removal treat past brews, and the iPhone as the place to edit them are working defaults for Hakim to confirm. To check on both iPhones.
- Date: 30 Dec 2026
- Ticket: #54. Spec: FR-26
- Source: issue #54, issue #56 (insights), and decision records 0032 (three taps) and 0043 (bean bags).

## Decision

- **A shared list of waters**, by name only, such as a bottled brand or the filter jug. The machine has one tank, so the list belongs to no profile, like the beans.
- **One water in use.** The first water added becomes the one in use, and a person picks another, or none, in the iPhone's **Water** panel. Asking at each brew would break the three-tap rule.
- **Noted when the machine starts the brew**, next to the dose taken from the bag. With none in use the brew is saved without one. A problem noting it is logged and never stops the brew.
- **Editing the list.** A rename is the same water, so past brews show the new name. A removed water leaves the list, stays with its past brews, and comes back as the same water if its name is added again. Two waters can't share a name, whatever the case of the letters.
- **Two tables**, migration 0032: `waters` and `brew_waters` (one row per noted brew, like `bean_draws`). `brews` itself isn't rebuilt. The restore test counts `brew_waters` as a table that only grows.
- **Endpoints:** `GET` and `POST /waters`, `PUT` and `DELETE /waters/{water_id}`, and `PUT /waters/in-use`. Each brew has `water`, and `GET /brews` and `GET /profiles/{profile_id}/brews` take `water_id`.
- **New error codes:** `water_not_found` (404) and `water_invalid` (422). **The activity log** gets `water_added`, `water_renamed`, `water_removed` and `water_chosen`.

## What "filter insights by water" means until #56

The insights screen is #56, which waits for this ticket and has its own criterion for the water filter. This ticket gives it the data and the filter: a profile's brews by water. No screen shows brew history yet, so no screen has the filter yet.

## Not done

- **Changing the water of a past brew.** If someone forgets to switch, those brews keep the wrong water. It can be added with a screen that lists brews.
- **Choosing the water on the Pi.** It is on the iPhone only.

## Tests

- `tests/test_waters.py`: brews with two waters and with none, on the simulated xBloom Studio, filtered by each for everyone and for one profile; renaming, removing and adding again; refused names; a brew that never started; a failure that doesn't stop a brew; the log; migration 0032 up and down.
- `tests/iphone_app/waters.test.mjs` and `tests/i18n/strings.test.mjs`: the panel, on a fake page, and its words in both languages.
- `tests/test_api_contract.py`: every new operation and its errors against the running API.
