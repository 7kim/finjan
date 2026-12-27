# 0029: Arabic and English on every screen, from one catalog, with Arabic right to left

- Status: Accepted; the Pi following Hakim's language until #32, the guest's language, Western digits and the hub's messages translated on the screens are working defaults for Hakim to confirm. To check on the Pi and both iPhones.
- Date: 27 Dec 2026
- Ticket: #31. Spec: NFR-16, US-15, FR-49

## Decision

- **One catalog for both surfaces.** Every word the Pi touchscreen and the iPhone app show is in `src/finjan/api/i18n/strings.js`, once in English and once in Arabic. The hub serves it at `/i18n/strings.js`, and both surfaces import it as `../i18n/strings.js`. Like the screens, it has no build step and loads nothing from the internet, and it stays out of the OpenAPI document.
- **Pages mark their words.** Each element with words in `index.html` carries `data-i18n="<key>"` (and `data-i18n-label` for an `aria-label`). `applyLanguage` sets `<html lang dir>`, the title and every marked element. The scripts take every other word from the catalog with `t(language, key, params)`.
- **Each profile picks its language (NFR-16, proposed).** The profile's `language` (`en` or `ar`, decision 0017) is the one source:
  - **iPhone:** the app opens in its signed-in profile's language. A switch in the top bar changes the app at once and saves it with `PUT /api/v1/profiles/{its own profile}/language`. The app names only its own profile; it never lists profiles. Before a phone signs in, the app follows the phone's own language (Arabic or English, else English), and the switch changes only that page.
  - **Pi:** the touchscreen and the Phones page follow the profile the Pi brews for. Until #32 (tap your name on the Pi), every Pi brew is Hakim's (decisions 0016 and 0017), so the Pi shows Hakim's language, and its switch saves Hakim's. #32 changes one constant, `PI_PROFILE` in `screen.js`, into the profile that tapped its name.
  - A switch changes the screen before the hub answers (NFR-19). If the hub can't save it, the screen keeps the new language and says it may change back next time.
- **Arabic runs right to left.** `dir="rtl"` turns the top bar, the recipe cards, the ready check, the brew screen and the result. The CSS uses no left or right sides (a test checks), only the iPhone's safe areas, which stay where the hardware is. A recipe's own name, a profile's name and any English detail line get `dir="auto"` or `<bdi>`, so they keep their own direction inside Arabic. The 6-digit sign-in code reads left to right on an Arabic iPhone.
- **Numbers, weights and times stay readable (NFR-16).** Both languages use Western digits (0 to 9): `241.5 g` / `241.5 غ`, `250 ml` / `250 مل`, `3:05` in both, and a day as `27 Dec 2026` / `27 ديسمبر 2026`.
- **The hub's messages.** Core writes its plain messages in English (decisions 0013 and 0020), with stable codes. In English the screens show them as the hub wrote them, so nothing changes there. In Arabic they show Finjan's Arabic words for the code: `hub.<error code>` for an error, `hub.failure.<failure>` for a failed brew, and `hub.firmware_warning`, `hub.stopped_whole_beans` and `hub.low_water_ml` with the firmware and the water needed filled in. Detail lines the hub adds (a limit a recipe failed, the machine's own reason, why a sync failed) show as the hub wrote them, under the Arabic.
- **The Phones page** (`/phones`, decision 0026) is made by the hub, so its words are in `TEXT` in `finjan.api.phone_view`, in both languages, and it follows Hakim's language too.
- **The Arabic font.** The Pi screen asks for `Noto Sans Arabic` or `DejaVu Sans` after the system font. The iPhone's system font has Arabic.

## Working defaults (spec gaps and open decisions)

- **The guest's language.** The guest keeps no language (decision 0017, Q-03). Guest mode (#38) shows the language the Pi was in when it started. Nothing in this ticket saves a language for the guest.
- **Western digits in Arabic.** The spec asks only that numbers stay readable. Eastern Arabic digits (٠ to ٩) would be one change in `formatNumber` and the date locale.
- **The hub's messages are translated on the screens, by code.** A hub that wrote each message in the asker's language would need every core message, many with values from the machine in them, moved into a catalog in core. That is a larger change than this ticket, and it would touch the files the other open tickets are changing. The screens already act on the codes, so Arabic follows them. The detail lines stay in English for now.
- **The activity log page** (`/log`, decision 0018) stays in English. It is Hakim's admin page, not one of the brewing screens, and its rows are action names from the log. PR 138 (#48) is changing it now, so it is left alone here. It can follow the same `TEXT` pattern as the Phones page once that PR is in.
- **Gulf Arabic wording.** The Arabic is Modern Standard Arabic written for a Gulf reader. Hakim may want some words changed; each is one line in the catalog.

## Why

- One catalog that both surfaces load means each word is written once, and one test can see that every key has both languages.
- Marking the words in the page, not building the page in script, keeps the pages readable and lets a test check that no visible word was missed.
- The profile already keeps its language (decision 0017), so the screens read and write that, and nothing new goes in the database. No migration.

## Tests

- `tests/i18n/strings.test.mjs` (run by `node --test` in CI): every key is in both languages and none is empty; the blanks match; the Arabic is Arabic; every key a page or script uses exists; no script writes words of its own; Arabic is `rtl`; `applyLanguage` sets the direction and every marked word; digits, weights, millilitres, times and dates; every brew, request, error, busy line, firmware warning and cup type on the Pi, and every iPhone view, read in Arabic with no English left but names (xBloom, Tailscale, Pi, Omni, xPod, firmware versions, UTC) and the hub's detail lines.
- `tests/screen/screen.test.mjs`: the Pi opens in its profile's language, right to left; one tap switches it and saves it to the profile with `Finjan-Surface: pi`; a result on screen shows again in the new language; a language the hub couldn't save says so.
- `tests/iphone_app/app.test.mjs`: a signed-in phone opens in its profile's language; the switch changes the app at once and saves it to the phone's own profile; before sign-in, a phone set to Arabic shows the sign-in in Arabic and saves nothing.
- `tests/test_languages.py`: the hub serves the catalog; every error code and brew failure has words in both languages; every visible word on both pages is marked for translation; both pages open as English, left to right, and have a switch; the CSS uses no left or right sides; the Phones page has every word in both languages, runs right to left in Arabic and follows Hakim's language.
- All values are fake. Nothing reaches xBloom, Tailscale or a machine.

## What follows

- **For Hakim, on the Pi and both iPhones:** on the Pi, tap **العربية**, then walk the recipe list, a recipe, the ready check, a brew on the simulator and its result, a queued brew's turn and the Phones page, and check each reads right to left with nothing cut off and the Arabic drawn (not boxes). Tap **English** and check it all comes back. On each iPhone, open Finjan from the Home Screen, tap **العربية**, check the home screen, close and reopen the app and check it is still in Arabic; then sign out and check the sign-in screen.
- #32 sets `PI_PROFILE` from the profile that tapped its name, so the Pi follows that person's language.
- #36 (live brew screen), #37 (idle screen), #38 (guest mode) and every later screen take their words from the catalog; the tests above fail if one is missing.
- A later ticket can move core's messages into a catalog in core, so the MCP server (#79) and Gahwaji (#69) answer in the profile's language too.
