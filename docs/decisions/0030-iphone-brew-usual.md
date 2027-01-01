# 0030: The iPhone brews its profile's usual through one phone route that takes the profile from the phone's sign-in, after the ready check

- Status: Accepted; picking the usual on the Pi, the screens, and staying on the app while a brew waits are working defaults for Hakim to confirm. To check on both real iPhones and the real machine. The ticks and the skip button are replaced by one Confirm in [0085](0085-one-confirm.md).
- Date: 27 Dec 2026
- Ticket: #34. Spec: FR-49, FR-03 (US-09, US-10, US-03)
- Builds on: decision 0024 (the ready check), decision 0026 (the iPhone web app and its sign-in) and decision 0029 (Arabic and English)

## Decision

- **One tap on the home.** The app's home shows "Your usual" with the recipe's name and a **Brew** button. `GET /api/v1/phone` now also answers with `usual`: the profile's usual as a recipe summary (name, cup type, whether it brews), or `null`. With no usual, the home says so and shows no Brew button. A usual that failed the limits check at a later sync shows its reason and no Brew button.
- **A new phone route, `POST /api/v1/phone/usual/brews`** (`brewUsualFromThisPhone`). Its body is only `{"ready": ...}`, with an `Idempotency-Key` header. It names no recipe and no profile: core (`Hub.brew_usual`) finds the phone from the `finjan_phone` cookie, takes its profile and that profile's usual, and calls the same `start_brew` every brew uses. So the brew, its history row and its activity log entry are the phone's person's (FR-49, the ticket's third criterion), and a phone can't brew as anyone else. The models forbid extra fields, so a body that names a recipe or profile is refused (`invalid_request`).
- **Like every phone route, it answers over the tailnet only** (`not_over_tailscale`, decision 0026), and a phone that isn't signed in, or was signed out, gets `phone_not_signed_in` and brews nothing.
- **The ready check comes first (FR-03, the second criterion).** A tap of Brew opens the check screen: four large ticks (beans, filter, water, cup, each a 48 px row), **Brew** works once all four are ticked, and **Skip the check this once** sends an override. Every answer is `said_by: person`, and the app sends no `Finjan-AI`, so the hub takes an override from it (decision 0024). The hub still runs the check itself in the brew action: an answer that is missing or short is `not_ready`, and nothing reaches the machine.
- **A queued brew asks again at its turn** (FR-02, decision 0024). The app reads its request every second; when `ready_check_answer_by` is set, it shows the check again as "Your turn: ready check", with every tick cleared, and answers at the existing `POST /queue/{request_id}/ready`. The turn screen has no Back button, since leaving lets the 5 minutes to answer run out.
- **Never brews twice (NFR-04).** One idempotency key per tap of Brew. "Try again" shows only when the hub couldn't be reached, and sends the same key. A retry with a key the profile already used gets that request back even if the usual has changed since (core looks the key up first), so a changed usual can't turn a retry into an error or a second brew.
- **The key is made from `crypto.getRandomValues`.** The app is plain HTTP on the tailnet (decision 0026), and Safari offers `crypto.randomUUID` only to secure pages, while `getRandomValues` works everywhere.
- **No usual is a logged failure.** `no_usual` (409) is a new error code. The attempt writes one `brew_requested` entry for the phone's profile with that code, as decision 0018 logs every failure. No migration was needed.
- **Error statuses documented for the route** are the phone's (401, 403), `no_usual` and every `POST /brews` error except `recipe_not_found`: a usual is set only to a recipe with a local copy, and local copies are never deleted.

## Working defaults (spec gaps and open decisions)

- **Picking the usual.** The ticket shows the usual; it doesn't say where a person picks it. The API has had `PUT /profiles/{id}/usual` since #26, and #32 (Pi brew flow) is the natural place for a screen. Until then, docs/setup.md gives the one command to run on the Pi. The phone has no recipe list, so it stays free of anything like a profile picker (decision 0026).
- **The screens** are plain, in the same dark brown and amber as #30, portrait first, until #24 (Q-04). Every word is in the one catalog in both languages (decision 0029), and Arabic runs right to left. The new words are the usual's panel, its notes, the "asking for your usual" line and the brew's unreachable line, plus `hub.no_usual`; the rest (Brew, the four ticks, Skip the check, the turn, every brew and request view) reuse the Pi's keys, so both surfaces say the same thing.
- **While a brew waits, keep the app open.** The app follows the request it made. If the app is closed while the brew waits, its turn's ready check isn't answered from the phone and the brew ends as `not_ready` after 5 minutes (decision 0024); the Pi can still answer it. Reopening the app doesn't find the waiting request yet: #33 (who is brewing and each request's place on every surface) is where that fits.
- **No cancel on the phone yet.** `DELETE /queue/{request_id}` still acts as Hakim (decision 0016), so the brother's phone couldn't cancel his own brew. A phone-scoped cancel fits with #33; until then a waiting brew that isn't wanted ends at its turn when nobody answers.
- **What the app shows after the start** is the request's state (starting, brewing, finished with grams and time, or the hub's message). The live pour, weight and time left are #36.
- **The error and failure title tables** are copied from the Pi touchscreen's logic (decision 0020): the Pi's and the phone's scripts are served from different folders, and only the catalog is shared. The words come from the catalog and the messages from core, so no word is written twice.

## Why

- Taking the profile from the phone's own sign-in, in core, is what makes "the brew counts for that phone's profile" true for every caller, and means the phone never sends a profile it could get wrong.
- Going through `start_brew` keeps one brew path (decision 0012): the queue, the ready check, the whole-bean check, history and the log all work as for the Pi.
- A separate route for "my usual", rather than `POST /brews` with a phone cookie, keeps `POST /brews` as it is for the Pi and later surfaces, and makes the phone's one brew easy to read in the API document.

## Tests

- `tests/test_brew_usual.py`, through the API on the simulated xBloom Studio: the phone shows its usual, or none; one tap with the check passed brews the usual for Hakim's phone, and the brother's phone brews his own, in his history and log; no answer or a short one is `not_ready` before the machine; an override from the phone's button brews and is logged; a queued usual asks again at its turn and the phone answers it; a retry with its key never brews twice; the request can't name another recipe or profile; a phone not signed in, signed out or without Tailscale brews nothing. In core: no usual is refused and logged; a secret no phone holds is refused; an override through an AI is refused; a retry after the usual changed gets the first request back; a usual that no longer brews fails with its reason.
- `tests/test_api_contract.py`: the new route and every status it documents, against the running API.
- `tests/test_iphone_app.py`: the home's usual and Brew button, the four ticks in their own labels with 48 px rows, the skip button, and a brew body with no profile or recipe.
- `tests/iphone_app/app.test.mjs` and `logic.test.mjs`: the usual and its Brew button, or none; the check before the brew; Brew only once all four are ticked; the override; the hub's not-ready message; Try again with the same key; a second tap with a new key; a queued brew that asks again at its turn; the usual and its check in Arabic; the key without `randomUUID`.
- `tests/i18n/strings.test.mjs`: every new iPhone view (the usual, each request, each failure, each error) reads in Arabic; `tests/test_languages.py`: `no_usual` has words in both languages, and every word on the page is marked.
- All values are fake. Nothing reaches xBloom or a machine.

## What follows

- **For Hakim, on both iPhones** (docs/setup.md, "Brewing your usual from the iPhone"): set each usual on the Pi, then on each phone tap Brew, tick the four, and check the brew starts and shows under your own name in the log; try Skip the check; start a brew on the Pi first and check the phone's waits and asks again at its turn. First against the simulator, then the real machine.
- #32 adds picking the usual on the Pi, #33 lets the app find a waiting request again and cancel it, #36 adds the live brew screen, and #98 (the widget) can call the same route.
