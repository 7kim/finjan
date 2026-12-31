# 0036: One live brew panel on the Pi and the iPhone; anyone at the Pi can stop a brew, a phone only its own

- Status: Accepted; decision 0082 gives the panel its look; decision 0081 shows the water poured instead of the weight; where the panel shows, who sees whose brew, the Stop button and its wording, and the target temperature's units are working defaults for Hakim to confirm. To check on the real Pi, both iPhones and the machine.
- Date: 27 Dec 2026
- Ticket: #36. Spec: FR-04 (reuse: xBloom Panel's live pour screen, spec section 10), NFR-04, NFR-16, NFR-19
- Source: the Finjan product spec (version 2, approved 27 Dec 2026), issues #36, #35, #32 and #30, and decision records 0022, 0024, 0026, 0029 and 0032.

## Decision

- **One panel, written once.** `src/finjan/api/i18n/live.js`, served beside the word catalog at `/i18n/live.js`, draws the running brew on both surfaces. Both pages carry the same `live*` elements and a **Stop the brew** button, and both scripts call `livePanel` with their own call to the hub, their own viewer and their own stop route. No framework, no build step and nothing from the internet, like the screens (decisions 0020 and 0026).
- **What it shows (FR-04).** The recipe's name, the current pour (**Pour 1 of 2**, or **Before the first pour**), then three readings: **Weight**, **Time left** and **Target temperature**. Each is what the machine reported, from the hub's stream (decision 0022). A reading the machine hasn't sent yet says **Not reported yet**; a time left the hub worked out from the water poured says **About 1:05**.
- **Temperature is the target.** The label is always **Target temperature**, and the value is the recipe's target for the pour: `93 °C`, **Room temperature** or **Boiling point**. The machine never reports a measured temperature, so nothing on either screen reads as one.
- **Stale, not old.** When the hub marks the status stale (no report for 5 seconds), the panel drops every number, the pour included, and says **The machine stopped reporting**, and that the brew may still be running. When the screen itself loses the hub's stream, it says **This screen lost the hub** and shows no numbers either. The browser's `EventSource` reconnects by itself, and the first event back is the status now, so the numbers return without a tap.
- **Where it shows.** On every view while a brew runs: on the Pi above "Who's brewing?", a person's recipes, the ready check and the brew's own progress screen; on the iPhone above its home, the ready check and the progress screen. It hides when the brew ends; the brew's own progress screen then shows how it ended, as before. A phone that isn't signed in sees no one's brew.
- **The Pi stops any brew; a phone stops its own.** The Pi's touchscreen is the one control everyone in the kitchen can reach, so it is the emergency stop: Stop shows there for any running brew, on every view, whoever tapped their name or nobody (a spilled or wrong cup, a missing filter). On the iPhone, Stop shows only for the phone's own person's brew; anyone else's phone sees the brew with a line that only its person can stop it there, and anyone can on the Pi's screen. (Added at review: issue #36 asks for a Stop button for the brew's person and doesn't ask to keep others at the machine from stopping it.) A tap says **Stopping…** at once (NFR-19), then **Stop sent. The machine is ending the brew.** A second tap while one is going out sends nothing.
- **Two new routes,** answering 202 once the stop is sent, with the brew still `started`; the machine's own stop report ends it as `stopped`, on the live stream and in history:
  - `POST /api/v1/profiles/{profile_id}/brews/{brew_id}/stop` (`stopBrewForProfile`), only from the Pi itself with `Finjan-Surface: pi`, as for the other name-tap routes (decision 0032). Anything else gets `pi_only` (403). It stops whoever's brew is running; `profile_id` is the person who tapped their name, or the brew's own person on "Who's brewing?", and the log names it.
  - `POST /api/v1/phone/brews/{brew_id}/stop` (`stopBrewFromThisPhone`), over the tailnet only, for the profile the `finjan_phone` cookie belongs to. The request names no profile (decision 0030).
- **The rule is in core.** `Hub.stop_brew_at_the_pi` and `Hub.stop_brew_from_this_phone` go through `BrewQueue.stop`: only the brew whose turn it is and that the machine has started (`brew_not_running`, 409), and, from a phone, only for its own profile (`not_your_brew_to_stop`, 403; #55's `not_your_brew` is about rating a cup, so stopping has its own code and words). `Brewer.stop` saves `stop_reason` `person` before the stop goes out, so history says why it stopped: "The brew was stopped from Finjan, as asked."
- **Never retried (NFR-04).** One tap sends the machine one stop. If the machine doesn't take it, the reason is taken back, the brew goes on as the machine runs it, and the hub answers `brew_not_stopped` (502): "Stop the brew at the machine now." The button stays, so the person may tap again; nothing taps for them.
- **Logged once** (decision 0018), as `brew_stopped` for the person who asked, with the brew, the recipe, the request and the surface. A stop of someone else's brew from the Pi says so in its detail ("hakim's brew, stopped from the Pi"). A refused stop is logged with its code, so a phone's try at someone else's brew shows.
- **Every word is in the catalog** in English and Arabic (`live.*`, `unit.celsius`, `hub.brew_not_running`, `hub.not_your_brew_to_stop`, `hub.brew_not_stopped`, `hub.stopped_by_person`). Arabic runs right to left; digits stay Western (decision 0029).
- **No migration.** `stop_reason` is already a text column (0006), and `person` is one more value. The activity log's `action` is text too.

## Working defaults (spec gaps)

- **Who sees whose brew.** Everyone on the Pi and every signed-in phone sees the running brew's readings, so a brew started on the Pi can be watched on the iPhone, as the ticket's "How to test" asks. On a phone, only Stop is the person's own; the Pi stops any brew. #33 (whose brew is running, on every surface) may change what else the panel says about the person.
- **The look (Q-04, #24, open).** The plain look of decisions 0020 and 0026: a panel edged in the amber colour, the pour large, three readings in a row on the Pi and a list on the phone, and Stop with a red edge. A designed screen replaces it once #24 has one.
- **°C.** The recipe's target is in degrees Celsius, as the machine and the recipes are. `°م` in Arabic.
- **After the brew ends** the panel hides; the brew's own screen shows how it ended. Someone only watching sees the panel go and the busy line turn free.
- **A brew whose machine has stopped reporting** can still be stopped: the stop goes out as for any brew. Its end may then come only when the machine reports again. The simulator drops every event while silent, so the tests don't stop a silent brew; to check on the machine.
- **No `EventSource`, no panel.** The Pi's Chromium and Safari on the iPhone both have it; a page without it shows no panel and the brew's progress screen still works.

## Why

- One module for both surfaces keeps the stale rule, the target label and the Stop rule written once, and one set of tests checks them for both.
- Taking the profile from the phone's cookie, never from the request body, means no phone can stop another person's brew, while anyone at the machine can still stop any brew on the Pi's screen. The rule is in core for the MCP server later.
- Saving the reason before the stop goes out is how the whole-bean stop already works (decision 0015), so history and the live status say why the brew stopped.

## Tests

- `tests/test_stop_brew.py`, on the simulated xBloom Studio: Hakim stops his own brew from the Pi and from his iPhone, and it ends as stopped by him in history, on the live status and in the log; the brother can't stop it from his phone, and it runs to its end; the brother can stop it from the Pi, and the log says whose brew it was; only the Pi names whose brew to stop; a phone that isn't signed in stops nothing; a finished or unknown brew can't be stopped; a stop the machine doesn't take is sent once and the brew goes on; two quick taps send one stop; a hub with no machine has nothing to stop. Through the API: the Pi's route, a phone refused on it, and the phone's own route.
- `tests/test_api_contract.py`: both routes and every status they document, against the running API.
- `tests/i18n/live.test.mjs`: the pour, readings and target labels; not reported yet and about; stale and a lost hub show no numbers; no brew, no panel; on a phone, Stop only for its person; on the Pi, Stop for anyone; Arabic with Western digits; the note after a tap; the panel on a fake page with a fake `EventSource`: new statuses, an older one dropped, stale and back, a lost hub and back, one stop for two taps, a stop the machine didn't take.
- `tests/screen/screen.test.mjs` and `tests/iphone_app/app.test.mjs`: the panel on each surface, who gets Stop (anyone on the Pi, including on "Who's brewing?", where the stop goes in the brew's own person's name), the stop route and `Finjan-Surface` each sends, stale, a brew the Pi started that stops and shows as stopped by you, a phone that isn't signed in, and Arabic right to left.
- All values are fake. Nothing reaches xBloom, a machine, the Pi or an iPhone.

## What follows

- **For Hakim, on the real Pi, both iPhones and the machine:** brew from the Pi and watch it on the Pi and on your iPhone: the pour number, the weight rising, the time left falling and **Target temperature** with the recipe's targets. Tap **Stop the brew** on your iPhone mid-brew and check the machine stops and both screens show it stopped; check your brother's phone shows the brew with no Stop, and that he can stop your brew from the Pi's screen. Turn the machine's Bluetooth off or walk it out of range mid-brew and check the screens say the machine stopped reporting, with no numbers, then come back when it reports again. Do it once in Arabic. Confirm or change the defaults above, mainly the look once #24 has a design, and whether the brother should see Hakim's brew at all.
- #33 can name whose brew is running in the panel.
- On the machine (#22): how long a stop takes to show, and whether a silent machine still takes it.
