# 0012: One brew action checks, loads, starts and saves every brew to history

- Status: Accepted; the standby check and the fault messages are to check on the machine (#22)
- Date: 27 Dec 2026
- Ticket: #15. Spec: FR-01, NFR-04, NFR-06, NFR-22, NFR-23

## Decision

- `finjan.core.brewing.Brewer.brew(recipe_id, profile)` is the one brew action. Every surface (the Pi screen, the API, Gahwaji, the MCP server) calls it. It runs, in order and each once:
  1. reads the recipe's local copy and runs the limits check again (`recipe_for_brewing` from #14), so a recipe that fails is never sent;
  2. the ready check, a `ReadyCheck` passed to `Brewer`. Stage 1 passes `no_ready_check`; #28 plugs the real one in here. It raises `NotReadyError` to stop the brew before the machine is touched;
  3. opens the link and checks the machine is on its home (standby) screen (NFR-22);
  4. loads the recipe, then starts it, as two separate driver calls (decision 0011). The whole-bean check (#16, decision 0015) arms between them;
  5. follows the brew's events in the background until it finishes, stops, fails or the link drops. The one command it may send then is the whole-bean check's stop (decision 0015).
- The standby check reads the driver's `machine_state`. The simulator knows the screen; the real driver doesn't, because xbloom-py reads no screen state before a command. So on the real machine the check is the machine's own refusal of the recipe (`not_on_home_screen`), and it gets the same message: go back to the home screen. Nothing is sent after it.
- Low water is the machine's refusal at load, shown with the water the recipe needs and the 270 ml a low tank has left (NFR-23). The warning before a brew is stage 2 (#39).
- Every request is written to a new `brews` table first and updated at each step: requested, started, then finished, stopped or failed. A failure keeps its kind (`BrewFailure`), the plain message the person saw, the machine's own reasons and the water needed. A brew that never reached the machine (no local copy, limits, ready check, held link, off standby) is in history too, so #19 can show why.
- `brew()` returns once the machine has started the brew, or as soon as a step fails, and never raises for a recipe or machine problem: the result carries it. `await run.ended()` gives how the brew ended, as saved.
- On any machine problem the brew stops there and is reported (NFR-04). No driver command is called twice, and nothing is sent after a fault, a refusal or a missing answer. Messages for faults during a brew say that Finjan won't try again by itself.
- Brewing needs nothing from the internet (NFR-06): the recipe is the Pi's own copy, and the machine is reached over Bluetooth. A test unplugs name lookups and outgoing connections and brews.

## Why

FR-01 asks for the result of every brew in history, with the machine's reason when it fails, and design rule 2 asks for every action to exist once. Keeping the steps in one place means no surface or AI can skip the limits check or, later, the ready check. Returning a result instead of raising lets each surface show the same message.

## What follows

- One brew at a time and the queue are #17. `Brewer` doesn't queue brews; a second brew while one runs gets the busy refusal. Since #116 `Brewer` lets one brew at a time go from the machine's checks to its start, so two brews asked for together can't load over each other: the first brews, and the second is refused as busy with nothing sent.
- Who asked and from which surface go into the activity log (#27); the history row has the profile only.
- A brew whose events stop coming has no time limit yet; a power cut mid-brew is #40.
- Check on the real brew (#22): that the machine refuses a recipe off the standby screen with `not_on_home_screen`, and the fault messages match what the machine shows.
