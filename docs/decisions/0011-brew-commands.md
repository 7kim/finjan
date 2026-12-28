# 0011: Load and start are separate steps, each sent once and acknowledged; brew events come from the machine's own notifications

- Status: Accepted, to check on the machine in #11's real brew and in #7
- Date: 27 Dec 2026
- Ticket: #11. Spec: FR-01, NFR-04, NFR-22, NFR-23, FR-04 (temperature as a target)

## Decision

- `XBloomDriver.load_recipe` sends xbloom-py 0.8.0's brew frames without the handshake (sent on connect) and without execute: bypass and dose, cup range, then the recipe. `start` sends execute alone. This is how the machine's own app, xbloom-ble and Deem do it, and how xbloom-py's held session does it (`send_prepare`, `send_start`).
- Each frame goes out once and waits up to `command_timeout_s` (3 s, xbloom-py's wait for a brew step) for the machine's answer before the next goes. xbloom-py's `write_confirmed` re-sends on a timeout by default; the driver calls it with one attempt (NFR-04). A refusal raises `MachineRefusedError`; no answer raises `MachineNoReplyError`, which says the machine's side is unknown. After an unanswered start the loaded recipe is dropped, so nothing can start it twice. Each loaded recipe is started once: a second `start` raises `NothingLoadedError`, and a start while a brew runs is refused as busy by the driver itself. Neither sends anything, and the running brew is still followed (#116).
- The link stays open from a successful load until the start, for up to `loaded_hold_s` (120 s), and from the start until the brew's last event, so its events are heard. Nobody has checked yet whether the machine keeps a loaded recipe across a new link, so the driver doesn't count on it.
- A refusal's raw 24-bit field is kept (xbloom-py reports only the reason), and every known bit is read in the app's order: `MachineRefusedError.reasons` holds them all, `reason` the first. The message has a sentence for each, so "short of water" and "not on the standby screen" both show. A water refusal carries the recipe's total water (`water_needed_ml`) and says a tank that reads low has about 270 ml left (NFR-23).
- Recipes reach the driver as a mapping in core's field names from #12 (`dose_g`, `grind`, `grinder_speed_rpm`, `dripper`, and pours with `water_ml`, `temperature`, `pattern`, `flow_ml_s`, `pause_s`, `agitate_before`, `agitate_after`). `finjan.driver.recipe` checks the shape the driver needs and maps the names to xbloom-py's; the limits stay in core (NFR-01). The few codes it needs (temperature settings, patterns, cup types) are copied with a source note, and a test checks them against the pinned xbloom-py.
- `finjan.driver.brew_events.BrewTracker` turns the notifications xbloom-py decodes into brew events, while a brew the driver started runs:
  - grinder ran: the grinder-stopped notification (40507), unless it follows a grinder pause (9009);
  - watering started: the first pour notification (40510) or the first water poured (40523), whichever comes first;
  - pour: 40510's pour index, with the recipe's target temperature for that pour;
  - weight: the scale readings (20501, 10507), when they move by 0.1 g or more;
  - time left: worked out from the water poured and the recipe's flow rates and pauses, marked `estimated`, because xbloom-py knows no time-left notification;
  - finished: 40512; stopped: Finjan's stop accepted, or 40513 for a brew left at the machine;
  - error: the machine's faults (40517 no beans, 8204, 8203) and the low-water switch reading low (40522).
- Temperature is only ever the recipe's target. The machine's temperature-knob notification passes on as a machine notice and never as a reading, and the status has no temperature.
- The simulated link carries the commands and sends the same notifications, so the real driver runs end to end against the simulator. The simulator can now leave a command unanswered (`stay_silent_next`), with or without carrying it out.

## Why

FR-01 needs a brew to start from the Pi with nothing pressed on the machine, and the app's two steps let the hub check the standby screen and arm the whole-bean check between them. NFR-04 forbids a retry, and a second execute after a lost answer could brew twice. NFR-22 and NFR-23 ask for the machine's own reason in plain words. The spec's reuse list names xBloom Native for honest live readings, so anything the driver works out itself says so.

## What follows

- The grinder-started event has no notification code yet, so only the simulator sends it. The real brew in #11 should look for one; #16 needs only grinder ran and watering started, which both drivers send.
- The notification codes and their order are from xbloom-py's notes on firmware V12.0D.500, not from Hakim's machine. Check on the real brew: the pour index counts from 0, 40507 marks the grinder finishing, the water count starts from nothing each brew, and the low-water switch ends a brew. Adjust `BrewTracker` and this record if any of them differ.
- Bypass water isn't sent: xbloom-py's brew frames always send it off. A recipe with bypass is refused with a plain message until the frame's bypass fields are confirmed.
- Whether the machine keeps a loaded recipe across links decides whether `loaded_hold_s` can shrink.
