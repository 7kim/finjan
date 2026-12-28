# 0025: A brew a hub restart cut short is recorded as interrupted on the next start, and never resumed

- Status: Accepted; whether the activity log gets an entry, and the not-yet-started case, are working defaults for Hakim to confirm
- Date: 27 Dec 2026
- Ticket: #40. Spec: NFR-15 (with NFR-04: nothing is retried)

## Decision

- **A new brew status, `interrupted`**, next to `finished`, `stopped` and `failed`. It means the hub restarted, for example after a power cut, while the brew was starting or running, so Finjan can't tell how it ended. It has no `failure` code: nothing was refused and no fault was reported, the hub just stopped hearing. `ok` is false. The `status` column is a plain string, so no migration is needed.
- **On every start, before anything is served**, `finjan.main` calls `interrupt_unfinished_brews` (in core, `finjan.core.brewing.restart`) right after the database is migrated. Every brew still `requested` or `started` is set to `interrupted`, with `ended_at` set to the time it was found and a plain message. Nothing can brew before this runs, so a brew that hasn't ended can only be one the last run left behind.
- **Never resumed or retried.** No brew command is sent to the machine. The queue lives in memory, so it starts empty, and a retry with the brew's idempotency key gets the interrupted brew back and asks for no new one (decision 0016).
- **The machine is asked whether it still brews (#117).** When a brew was interrupted, the hub connects once it runs and reads the machine's status reply. While that says a brew runs, the hub holds the link until the brew ends, for up to 30 minutes, so the Pi and the iPhone show the machine as busy and another brew is refused as `machine_busy`. A machine that can't be reached is left alone.
- **How the reply is read:** the system status decides (3 and 12 brewing, 0 and 4 over), then the screen code. The codes are from the xbloom-studio and ha-xbloom projects, not from Hakim's machine. Unknown codes don't count as brewing, because the machine itself refuses a recipe while it brews.
- **Two messages**, both ending with the brew action's own "Finjan won't try again by itself. Check the machine before you brew again." (NFR-04):
  - a brew the machine had started (`started_at` set): Finjan restarted while it was running, so it can't tell how it ended;
  - a brew whose start the machine hadn't acknowledged yet (`requested`): Finjan restarted while starting it, so the machine may or may not have started it.
- **It stays in its owner's history.** The brew keeps its profile, so the person whose brew it was sees it in `GET /profiles/{id}/brews` and in `GET /brews`, and the Pi touchscreen shows it as "Interrupted" with the hub's message.
- The message a retry gets for a keyed request the queue lost in a restart now says the brew may have just reached the machine, and that history shows it as interrupted if so. This closes the gap decision 0016 left for #40.

## Working defaults (spec gaps)

- **No activity log entry for the interruption.** Decision 0018 logs what a person asked for through a surface; the hub closing off a brew by itself has no surface, as the sync timer doesn't. The brew's own `brew_requested` entry already points at the brew, and the brew in history says it was interrupted. If Hakim wants the log to show it too, it would be a new action, `brew_interrupted`, with a new surface for the hub itself.
- **A brew still `requested` is interrupted too**, not marked as failed: in that moment the recipe may already have been loaded and the start sent, so Finjan can't say the machine didn't start it.
- **The time recorded** is when the hub found the brew on its next start, not when the power went. The hub keeps no heartbeat, so it can't know the moment it stopped.
- **The live status** starts idle after a restart, as before; it doesn't show the interrupted brew.

## Why

- Without this, a brew cut short stays `started` forever: history and the touchscreen show it as brewing, and nothing ever ends it.
- Running the check once at start, before the API, is the only moment Finjan can be sure an unfinished brew isn't still running.
- A status of its own reads the way the spec says it, and keeps "the machine reported a problem" (`failed`) apart from "Finjan doesn't know".

## Tests

- `tests/test_power_cut.py`: the integration test from #40 on the simulated xBloom Studio: a brew is started, the hub is stopped mid-brew as a power cut stops it, a new hub starts on the same database, and the brew is `interrupted`, in its owner's history, never sent again, and a retry with its key gets the same brew. Also: only unfinished brews change, the two messages, a second start finds nothing, each brew stays with its profile, the API's answers, and `finjan.main` closing the brew off before it serves.
- `tests/screen/logic.test.mjs`: the touchscreen's view of an interrupted brew.
- All values are fake. Nothing reaches xBloom or a machine.

- `tests/test_link_drop.py`: a restart with the simulated machine still brewing, idle, and out of reach (#117).

## What follows

- On the real machine (#22): note the status and screen codes in the status reply while it grinds, pours, is paused and is idle, and check them against `finjan.driver.brew_events` (#117).
- On the real machine (#22), for Hakim: pull the Pi's power mid-brew, power it back, and check the brew shows as interrupted on the Pi and in history, and that the machine isn't sent anything on the restart. Note what the xBloom Studio itself did with the brew when it lost its link.
