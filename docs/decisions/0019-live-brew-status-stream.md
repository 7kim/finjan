# 0019: The live brew status streams as server-sent events, and goes stale instead of showing old numbers

- Status: Accepted; the 5-second stale time is a working default, to check on the machine
- Date: 27 Dec 2026
- Ticket: #35. Spec: FR-04 (reuse: xBloom Native's honest live readings)

## Decision

- **Server-sent events**, not a WebSocket. `GET /api/v1/live-brew/stream` is a `text/event-stream`; each event's `data` is a `LiveBrewStatus` in JSON. `GET /api/v1/live-brew` gives the same status once.
- The stream's **first event is the status now**, and each later one is a newer status, sent when it changes. A client that falls behind gets the newest status, never a backlog. The stream stays open across brews, and FastAPI sends a comment line every 15 seconds to keep it alive. After a reconnect the first event is again the status now, so `Last-Event-ID` isn't needed.
- **The status** (`finjan.core.brewing.live.LiveBrew`, in core, read through `Hub`): `phase` (`idle`, `brewing`, `finished`, `stopped`, `failed`), the brew's id, profile and recipe, the current `pour` and how many `pours`, `grams` on the scale, `seconds_left` and whether it was worked out (`seconds_left_estimated`, true on the real machine, decision 0011), `stale`, `last_report_at`, a `sequence` that goes up with every change, and the message history saved for a brew that stopped or failed.
- **Only what the machine reported.** Every reading is `null` until the machine has reported it.
- **Stale, not old (FR-04).** While a brew runs, any report from the machine (a brew reading, or any notification the real driver passes on) keeps the status live. After **5 seconds** with none, `stale` is true and the pour, weight, time left and target temperature are `null`, so no screen can show old numbers as current. `last_report_at` says when the machine last reported. The next report makes it live again.
- **Temperature is the target.** `target_temperature` is the recipe's target for the current pour, named as a target, because the machine never reports a measured one. It comes from the pour event, or from the recipe when the event has none.
- **Start and end.** The hub tells the live status when the machine acknowledged the start and how the brew ended, as saved in history. The readings come from the driver's events, which the live status starts hearing before the hub asks the queue for the brew. Readings that arrive before the hub hears of the start are kept for that brew. The machine's own end event ends the status at once; history's message follows.
- **The simulator** can fall silent mid-brew (`stop_reporting`, `stop_reporting_at_pour`, `resume_reporting`): it goes on brewing and sends nothing, its end included, until it reports again.
- With no machine, the status is `idle` for good.

## Why server-sent events

- The feed goes one way, from the hub to the screens. Server-sent events are plain HTTP, so they pass through Tailscale (#29) and any proxy as any other request does, with no upgrade.
- The browser's `EventSource`, on the Pi and in Safari on the iPhone, reconnects by itself. A WebSocket client would have to write that.
- FastAPI streams server-sent events itself and puts the event's schema in the OpenAPI document (`itemSchema`), so the contract tests check each event like any other response. No new library.
- Sending the whole status each time, not changes, means a screen that missed an event or reconnected is right with the next one.

## Working defaults (spec gaps)

- 5 seconds without a report counts as stale. The real machine reports the water poured about every 200 ms while it brews (xbloom-py), so 5 seconds is many missed reports. Whether it reports while it grinds is not known yet; if it doesn't, a long grind could show as stale. To check on the machine (#22), and change `STALE_AFTER_S` if needed.
- Stale leaves out the pour number and its target too, not only the weight and time left: they are the machine's report as much as the numbers are.
- After a brew ends, the status keeps its last report until the next brew starts, with `stale` false: nothing more is coming, and the end is not old news.
- The status is the same for every profile. Who sees whose brew is for #33 and the profiles (#25, #26).

## Tests

- `tests/test_live_brew.py`: on the simulator through the hub, a whole brew streams its pours, rising weight, falling time left and targets, then finishes; a brew whose machine stops reporting at pour 2 goes stale with no numbers, then live again when it reports, and finishes; a brew stopped mid-brew ends with history's message; a hub with no machine stays idle. Over HTTP on uvicorn, the stream says when the machine stops reporting. Unit tests feed the live status driver events by hand.
- `tests/test_api_contract.py`: both operations, idle and during a brew, each streamed event checked against the OpenAPI document.
- All values are fake. Nothing reaches xBloom or a machine.

## What follows

- #36 builds the live brew screens on this stream.
- On the real machine (#22): check the stale time against how often it reports, the grind most of all.
