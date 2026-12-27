# 0035: Every queued request says who it is for, and the Pi and the iPhone show who is brewing and each place

- Status: Accepted; the wording, what the line shows, the guest's name, who sees whose name and how often the iPhone reads it again are working defaults for Hakim to confirm. To check on the real Pi and both iPhones.
- Date: 27 Dec 2026
- Ticket: #33. Spec: FR-02 (stage 2, "who is brewing"), US-07, R-04, FR-06
- Source: the Finjan product spec (version 2, approved 27 Dec 2026), issue #33, and decision records 0014, 0016, 0017, 0026, 0029, 0030 and 0032.

## Decision

- **The busy state is `GET /api/v1/queue`** (decision 0016): `busy`, the `running` request and the `waiting` ones, first come first. Each request there, and each one `GET /queue/{request_id}` and the brew routes answer, now has:
  - `who`: `{profile, name, guest}`, the person it is for, as every surface shows them. `name` is the profile's name as the Pi shows it on "Who's brewing?" (decision 0032), so a renamed person shows by their new name.
  - `brewing_now`: while the request waits, the same `{profile, name, guest}` for the brew that has the machine now. `null` once the request runs or has left the queue, and while the machine is busy with a brew started at the machine, which Finjan can't name.
  - `position` is as before (decision 0014): 0 for the running brew, 1 for the next one, and so on.
- **A guest's brew shows as Guest** (`name` is `Guest`, `guest` is `true`), never a person's name, even if the guest profile is renamed. The screens say Guest in their own language from `guest` (Arabic **ضيف**).
- **Core names the requests** (`finjan.core.hub.queue_person`), from the profiles table, once per read of the queue. The queue itself stays as it was: in memory, knowing only profile ids (decision 0014). A profile Finjan no longer has shows by its id, so a read never fails for want of a name.
- **The Pi** shows it in the busy line at the top of every screen, read every 3 seconds as before (decision 0020): "The machine is brewing for Hakim. Waiting: 1. Brother, 2. Guest." A waiting brew's own screen also says whose brew is running now, under its place.
- **The iPhone** shows the same line under the greeting on its home screen, and the same "brewing for" line on a waiting brew's screen, under its place (decision 0030).
- **Every new word is in the catalog** in English and Arabic (`queue.guest`, `busy.brewing_for`, `busy.queue`, `busy.queue_place`, `busy.queue_separator`), with `queueName` and `queueLine` in `i18n/strings.js` for both surfaces.
- **No migration.** Profiles and each request's profile already exist (decisions 0014 and 0017).
- **`GET /machine` is unchanged.** Its `busy` stays the plain flag; who and where are in the queue.

## Working defaults (spec gaps)

- **Who sees whose name.** Every surface shows every person's name and place: that is what FR-02 and US-07 ask for, so neither person's brew clashes with the other's. The line shows only who and where. Another person's recipe stays off it, since recipes are kept per person (FR-49); the live brew screen (#35, #36) says what is brewing.
- **The guest's name** is always Guest, until Q-03 (#23) and guest mode (#38) decide otherwise.
- **The line's words:** "The machine is brewing for {name}." then "Waiting: 1. {name}, 2. {name}." Arabic: "الآلة تحضّر الآن لـ {name}." then "في الانتظار: الدور 1: {name}، الدور 2: {name}." Numbers keep Western digits (decision 0029). Names stay as each person typed them.
- **A brew started at the machine** keeps the old lines ("The machine is busy with a brew.", and the count of brews waiting), since there is no name to give.
- **The iPhone's home reads the machine and the queue again every 3 seconds** while the app is on screen, as the Pi does, and stops while the phone is locked or the app is in the background; it reads again as soon as the app is back on screen. Before this ticket it read the machine once.
- **The running brew has no number.** The places count from 1 for the next brew, as `position` does.

## Why

- Naming each request in core, on the answers every surface already reads, keeps the rule in one place (NFR-24): the Pi, the iPhone and later Gahwaji and MCP show the same names and places without working them out again.
- `brewing_now` on the request lets a waiting brew's screen say whose brew is ahead from the one read it already makes every second, with no second call.
- Showing Guest rather than a name keeps a visitor's brew from naming anyone (FR-06).

## Tests

- `tests/test_queue_names.py`, on the simulated xBloom Studio through the API: Hakim, his brother and a guest ask for brews from the Pi; the running brew names Hakim; the brother is 1 and the guest 2, each with who they are and whose brew is running; the guest shows as Guest; after the brother cancels, the guest moves up to 1; once the queue empties nothing is busy. A renamed person shows by their new name, the guest is always Guest, and a profile Finjan no longer has shows by its id.
- `tests/test_api_contract.py`: the OpenAPI document matches the running API, with `who` and `brewing_now`.
- `tests/screen/logic.test.mjs` and `tests/iphone_app/logic.test.mjs`: the busy line and the machine line name who is brewing and each place, in English and Arabic, the guest as Guest; a waiting request says whose brew is running; a brew started at the machine keeps the old line.
- `tests/iphone_app/app.test.mjs`: the home screen shows the names in both languages, reads the queue again after 3 seconds while on screen, and stops while hidden.
- `tests/i18n/strings.test.mjs`: the new words are in both languages, and the Arabic line has no English in it.
- All values are fake. Nothing reaches xBloom, a machine, the Pi or a phone.

## What follows

- **For Hakim, on the real Pi and both iPhones:** start a brew from the Pi as yourself, then ask for one as your brother from his iPhone and one as the guest. Check the Pi's top line and both iPhones' home screens name you as brewing, with your brother at 1 and Guest at 2, and that the waiting screens say whose brew is running. Lock one iPhone and unlock it: the line should be up to date at once. Do it again in Arabic. Confirm or change the defaults above.
- #36 (live brew screen) and #38 (guest mode) can use `who` and `guest` rather than the profile id.
