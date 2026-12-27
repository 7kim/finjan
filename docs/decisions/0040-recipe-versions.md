# 0040: Every save of a recipe made in Finjan is kept as a version, and a restore saves an earlier one as the newest

- Status: Accepted; which recipes have versions, keeping every version, what "who" means, checking a restore against today's limits, the first version of recipes made before this and where History shows are working defaults for Hakim to confirm. To check on both iPhones.
- Date: 27 Dec 2026
- Ticket: #43. Spec: FR-16 (US-14), NFR-01, FR-49, FR-51, NFR-16

## Decision

- **A table of versions.** `made_recipe_versions` (migration 0026) has one row for each save of a recipe made in Finjan: the recipe's id, the version's number, its name and settings in Finjan's own shape (the same JSON as `made_recipes`), when it was saved, the profile that saved it, the surface and the AI it came from (decision 0018), and, for a restore, the number of the version it restored. `made_recipes` keeps the newest settings, as before, and gains `version`, that newest number.
- **Every save adds the next version (FR-16).** Making a recipe is version 1. Each change that passes the limits check adds version 2, 3 and on, in the same transaction as the change. A refused change adds nothing. Numbers count per recipe.
- **A restore is a new save.** Restoring version N copies its name and settings into a new version with the next number, which names N as `restored_from`, and the recipe now holds it. Nothing is removed or renumbered: the restored version and every version after it stay, so a restore can be undone by restoring again. Restoring the newest version is allowed in the API and simply saves it again; the iPhone doesn't offer it.
- **A restore runs the limits check (NFR-01).** It goes through `check_before_save` with the request's surface, like any save (decision 0033). A version saved before the limits changed (#7) is refused with `recipe_outside_limits`, naming each field, and the recipe is unchanged.
- **Who and when.** Each version records the profile that saved it and where from (the iPhone, the Pi, Gahwaji, MCP...), with the AI where there was one, and the hub's clock. Only the profile that made a recipe can change it (FR-49), so "who" is that profile; the surface says whether it was the person's own buttons or an AI. The iPhone shows the profile's own name.
- **Whose versions.** Only the profile that made the recipe can list, read or restore its versions. Another profile's recipe is `recipe_not_found`, as in decision 0033, and the guest keeps none (`profile_keeps_nothing`). A number the recipe doesn't have is the new error code `recipe_version_not_found` (404), with words in English and Arabic.
- **API.** `GET /api/v1/profiles/{profile_id}/made-recipes/{recipe_id}/versions` (newest first), `GET .../versions/{number}` and `POST .../versions/{number}/restore`, which answers with the recipe as it now is. A made recipe's body now has `version`. A restore writes one activity log entry, `recipe_version_restored`, done or with the code it failed with, its detail naming the recipe and both version numbers.
- **The iPhone.** The editor of a saved recipe has a History button. History lists every version, newest first: its number, name, who saved it, from where and when (in the phone's own time, 24-hour, Western digits), the version it restored, and a short summary (dose, ratio, grind and pours). The newest says "In use now"; each earlier one has "Restore this version". After a restore the list reloads with the new version on top, and "Back to the recipe" opens the editor on the restored settings. Every new word is in `strings.js` in English and Arabic (#31).
- **Backups.** The daily backup carries the new table with the rest (decision 0027), and the restore test counts it among the tables that only grow (decision 0028).

## Working defaults (spec gaps)

- **Which recipes.** Only recipes made in Finjan have versions. A synced recipe is changed in the xBloom app, and the sync owns its copy (decision 0010), so Finjan doesn't keep its history; #44 may revisit this once Finjan writes recipes to the maker's account.
- **How many.** Every version is kept, with no limit and no delete. A version is a few hundred bytes, so years of edits stay small on the Pi.
- **Before this.** A recipe made before migration 0026 gets one version, number 1, from what it holds now, dated by its last save, saved by the profile that made it, with the surface unknown. Its earlier states weren't kept, so they can't come back.
- **Where History shows.** On the iPhone only, in the recipe editor, since the Pi has no editor yet.
- **xBloom.** A restore changes the recipe like any change. Whether and when that is written to the maker's xBloom account is #44's to decide.

## Why

- A row per version, with the newest also in `made_recipes`, leaves every reader of recipes from #42 unchanged and makes "every change saved" a matter of one insert in the same transaction.
- Saving a restore as a new version, instead of moving a pointer back, keeps the history a plain list that only grows: nothing a person did is ever lost, and the activity log and the versions tell the same story.
- Checking a restore against today's limits keeps NFR-01 true for everything saved, whenever its settings were first written.

## Tests

- `tests/test_recipe_versions.py`: the ticket's test (three edits, restore the first: it is the newest, as version 5, and versions 1 to 4 remain); version 1 on making; one version per change and none for a refused change; numbers per recipe; who, where and when for the iPhone, the Pi and Gahwaji with its AI; a restore names the version it restored and moves the last change time; restoring again and restoring the newest; a version outside today's limits is refused and nothing changes; another profile and the guest; an unknown number; one log entry per restore; the same through the API; migration 0026 up, with an existing recipe getting version 1, and down.
- `tests/test_api_contract.py`: a case for each new operation and each status it documents.
- `tests/iphone_app/editor.test.mjs`: who, where and when in English and Arabic, the summary, History only for a saved recipe, the list newest first with Restore only on earlier versions, a restore reloading the list and the editor showing the restored settings, a refused restore saying why in both languages, and a history the hub couldn't give.
- All values are fake. Nothing reaches xBloom or a machine.

## What follows

- **For Hakim, on both iPhones:** open a recipe you made, change its grind and save, three times. Tap History: four versions, newest on top, each with your name, "the iPhone" and the time. Restore version 1: it says version 1 is back as version 5, and Back to the recipe shows the first grind. Do the same in Arabic.
- #44 decides whether a restore is written to the maker's xBloom account. #7 may change the limits, which a restore then checks against with no change here.
