# 0033: Recipes made in Finjan are kept per profile, checked on every save, and failures name their field

- Status: Accepted; what can be edited, brewing them, names and the starting values are working defaults for Hakim to confirm. To check on both iPhones.
- Date: 27 Dec 2026
- Ticket: #42. Spec: FR-13, NFR-01, FR-49, NFR-16

## Decision

- **Their own table.** A recipe made in Finjan is a row in `made_recipes` (migration 0019): the profile that made it, its name, the recipe in Finjan's own shape (the same JSON as `synced_recipes`), and when it was made and last changed. Synced copies stay in `synced_recipes`, which only the sync writes (decision 0010), so a sync can never overwrite a recipe made in Finjan.
- **It belongs to the profile that made it (FR-49).** Only that profile lists, reads or changes it. Another profile's recipe reads as `recipe_not_found`, so a phone can't tell it is there. The guest keeps no recipes (`profile_keeps_nothing`, decision 0017).
- **The limits check runs on every save (NFR-01).** `Hub.make_recipe` and `Hub.change_recipe` call `check_before_save` with the source the request's surface gives (the Pi and the iPhone are `button`, Gahwaji and Alexa `AI`, MCP and the widget `MCP`), and the store takes only the `CheckedRecipe` it returns (decision 0006). A refused recipe saves nothing, and a refused change leaves the saved recipe as it was. The guest is refused before the check.
- **Each failure names its field.** Every `LimitViolation` now carries `field`, as the API body names it: `dose_g`, `ratio`, `grind`, `grinder_speed_rpm`, `pours` (how many), `pours.N.water_ml`, `pours.N.temperature`, `pours.N.flow_ml_s`, `pours.N.pause_s`, `pours.N.pattern`, `pours.N.agitate` (agitation without the spiral pattern), `bypass.water_ml` and `bypass.temperature`, with pours counted from 0. `CoreError` carries them as `fields`, and the error body has `fields: [{field, message}]` next to `details`. A request that doesn't match the models (`invalid_request`) fills `fields` too, from the body's own field names. The body leaves `fields` out when no field is named, so every other error keeps its shape.
- **API.** `GET` and `POST /api/v1/profiles/{profile_id}/made-recipes`, and `GET` and `PUT /api/v1/profiles/{profile_id}/made-recipes/{recipe_id}`. A change replaces the whole recipe. Each save writes one activity log entry, `recipe_made` or `recipe_changed`, with the recipe's id and name as its detail, done or with the code it failed with (decision 0018).
- **Numbers that should be whole.** The body takes grind, grinder speed, pause and degrees as numbers, and the hub turns a whole one into an integer. One that isn't whole (`12.5`) goes to the limits check as it is, which refuses it with its field, rather than failing as a malformed request.
- **The iPhone editor.** Home has a "Recipes you made" panel with this profile's recipes and New recipe. The editor has every setting: name, dripper, dose, ratio, grind, grinder speed, each pour's water, temperature (degrees, room temperature or boiling point), pattern, flow, pause and agitation, pours added and removed, and bypass water. The phone checks only that each field is filled in and is a number (Arabic-Indic digits and the Arabic decimal mark count); the limits are the hub's. A failing value shows under its field: in English the hub's own line, in Arabic Finjan's Arabic words with the hub's line under them, as every screen shows the hub's detail lines (decision 0029). What was typed stays, to fix.
- **The words.** Every new word is in `strings.js` in English and Arabic (#31).

## Working defaults (spec gaps)

- **What can be edited.** The editor makes new recipes and changes recipes made in Finjan. A synced recipe is changed in the xBloom app until #44 writes Finjan's recipes to the maker's account; until then a change on the Pi's copy would be undone by the next sync.
- **Brewing them.** A recipe made in Finjan isn't on the brew list, can't be the usual and can't be brewed yet. The brew path reads synced copies (decision 0010), and #44 puts these recipes in the maker's xBloom account, from where the sync brings them to the brew list. Brewing one straight from `made_recipes` would be a small later change to `recipe_for_brewing`.
- **Names.** Names needn't be unique; the list is by name, then by id. A name is trimmed, 1 to 200 characters.
- **Starting values.** A new recipe starts as 15 g on the Omni dripper at 1:16, grind 60 at 100 RPM, in three spiral pours of 40 ml (a 30 s pause), 100 ml and 100 ml at 93 °C and 3 ml/s. All are inside the limits (which wait on #7), so it saves as it is once it has a name.
- **No versions yet.** A change replaces the recipe. #43 keeps every version.
- **No delete.** The ticket doesn't ask for one.

## Why

- A table of its own keeps the sync's rule (a sync never takes a recipe away and owns its copies) separate from a person's edits, and makes "belongs to the profile that made it" a column, not a convention.
- Naming the field in core means every surface (the iPhone now, Gahwaji and MCP later) can say which setting failed without reading English sentences.
- Leaving `fields` out of errors that have none keeps every existing client and test unchanged.

## Tests

- `tests/test_made_recipes.py`: each limit at both edges saves; one step outside each is refused naming the right field, and nothing is saved; several failures at once; values that aren't settings name their field; a saved recipe reads back as made; a change replaces it and a refused change leaves it; ownership between Hakim and his brother; the guest; the check's source for each surface; one log entry per save; migration 0019 up and down.
- `tests/test_api_contract.py`: a case for each new operation and each status it documents.
- `tests/iphone_app/editor.test.mjs`: starting values, Arabic digits, what is sent, a saved recipe round-trips through the editor, a failing value under its field in English and in Arabic after a switch, a save that can't reach the hub keeps the recipe open, Cancel saves nothing, and pours added and removed.
- All values are fake. Nothing reaches xBloom or a machine (`FINJAN_MACHINE=simulator` is not needed: these routes never touch the driver).

## What follows

- **For Hakim, on both iPhones:** open Finjan from the Home Screen, tap New recipe, save one at the defaults, then change its dose to 19 and save: the dose says it is outside the limits, right under the field. Do the same in Arabic. Check each field fits the screen and the keyboard shows numbers.
- #43 keeps a version on every save, #44 writes the recipe to the maker's xBloom account, and #7 may change the limits, which the check picks up with no change here.
