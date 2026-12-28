# 0020: The basic Pi touchscreen is one plain page the hub serves, calling API v1 like any surface

- Status: Accepted; the layout, the polling and the URL are working defaults until the stage 2 screens are designed (Q-04, #24)
- Date: 27 Dec 2026
- Ticket: #20. Spec: FR-01, NFR-19, NFR-04, NFR-05, NFR-07, NFR-22, NFR-23, NFR-17

## Decision

- **One plain page, no build step.** The screen is `index.html`, `screen.css` and two ES module scripts in `src/finjan/api/pi_screen/`. No framework, no bundler and nothing from the internet (NFR-06): the Pi brews offline, and a stage 1 screen should be easy to throw away when the stage 2 screens are designed.
- **The hub serves it**, at `/screen/`, and `/` sends the browser there. It is no part of the API, so it stays out of the OpenAPI document. On the Pi, a browser in kiosk mode opens `http://127.0.0.1:8000/` (setting that up is the installer's job, #21).
- **It calls only API v1**, like every other surface (NFR-25): `GET /recipes`, `POST /recipes/sync`, `GET /machine`, `GET /queue`, `POST /brews`, `GET` and `DELETE /queue/{id}`, and `GET /brews?limit=1`. It holds no brewing rules.
- **The flow:** the home screen lists every synced recipe, brewable first. A tap opens the recipe with a large Brew button and Back. A tap of Brew asks for the brew with a new idempotency key, then reads the request each second until it leaves the queue, and shows starting, waiting (with its place), brewing, finished (weight and time), stopped, or failed with the hub's message and the machine's own reasons. A waiting brew can be cancelled. A recipe that can't brew opens with the reason and no Brew button.
- **The plain messages come from core**, not the screen: go back to the home screen (NFR-22), held by another device (NFR-05), the water needed (NFR-23). The screen adds a short title per error code and shows the message as the hub wrote it.
- **The firmware warning is written once, in core** (`finjan.core.machine.firmware_warning`), and the API gives it as `firmware_warning` on the machine status and on each brew (NFR-07). The driver keeps the firmware it read after it lets go of the link (#132), so every surface gets the warning between brews. After a hub restart nothing has been read yet, so until the first connect the home screen shows the warning saved with the newest brew.
- **Busy:** the top bar reads the machine and the queue every 3 seconds and says when the machine is busy and how many brews wait. The Brew screen says a brew will wait its turn.
- **Response time (NFR-19):** every tap changes the screen before any request goes out, so a tap always shows a response within a second. The answer to `POST /brews` comes once the machine has started (decision 0016), and a test times it on the simulator.
- **No automatic retry (NFR-04).** A refusal is shown and the screen stops. Only when the hub couldn't be reached at all does it offer "Try again", which sends the same idempotency key, so the hub gives back the first request and never brews twice.
- **Touch only (NFR-17, ahead of #47):** no hover styles, no form fields, no keyboard events, no right click. Every control is at least 64 by 64 px, the Brew button 96 px tall, presses show at once with `:active`, and every colour pair meets 4.5:1 contrast. Tests check each of these in the files.
- **Laid out for the Touch Display 2 at 1280 by 720** (landscape), and it still works in portrait at 720 by 1280: the recipe list wraps into as many columns as fit.

## Why

- The spec leaves the screens undesigned until stage 2 (Q-04), and the ticket asks for a plain screen. A page the hub serves needs nothing new on the Pi but a browser, and the same API calls will serve the iPhone web app (#30).
- Putting the plain messages and the firmware rule in core keeps one copy for the Pi, the iPhone and later the MCP server (NFR-24).

## Working defaults (spec gaps)

- The screen lives at `/screen/`, with `/` sending the browser there.
- Landscape at 1280 by 720 first; a dark, high-contrast theme; English only until #31.
- The screen reads a running brew every second and the busy state every 3 seconds, and waits up to 20 seconds for `POST /brews` before it says it can't reach the hub.
- A "Sync recipes" button on the home screen, since syncing on demand is part of FR-12 and needs no keyboard.
- One tap to open a recipe and one tap of Brew: the second tap is the confirm.

## Tests

- `tests/test_pi_screen.py`: the hub serves the page and every file it asks for, with the right content types; `/` sends the browser there; the screen stays out of the OpenAPI document; it calls only `/api/v1`; nothing loads from the internet; no form fields, keyboard or hover; every control is at least 48 px; and every colour pair meets 4.5:1.
- `tests/test_pi_screen_flow.py`: the screen's calls, in order, on the simulated xBloom Studio: a brew that starts and finishes, a brew start timed under 5 seconds and the reads under 1 second, off the home screen, a held link, low water with the water needed, untested firmware, a machine fault with its reason, a busy machine with a waiting brew, a cancel, and "Try again" with the same key brewing once.
- `tests/test_firmware_warning.py`: the warning's rule.
- `tests/screen/logic.test.mjs` and `tests/screen/screen.test.mjs`, run by `node --test` in CI and by `make check`: what the screen shows for each answer, and the page script on a fake page: pick, Brew, result; a refusal not retried; "Try again" with the same key; a recipe that can't brew.

## What follows

- On the Pi (#21, #22): open the screen in kiosk mode, tap a recipe on the simulator and then the real machine, and time a tap and a brew start.
- The whole-bean stop (#16) shows through this screen with no change: its message and stop reason come back on the brew like any other.
- Stage 2 replaces this page with the designed screens (#24, #32, #36, #37) and adds Arabic (#31).
