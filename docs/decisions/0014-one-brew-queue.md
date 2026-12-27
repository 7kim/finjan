# 0014: One brew at a time, from a first-come queue in core

- Status: Accepted; the queue's working defaults are listed below for Hakim to confirm
- Date: 27 Dec 2026
- Ticket: #17. Spec: FR-02, NFR-05, R-04

## Decision

- `finjan.core.brewing.queue.BrewQueue` is where every surface asks for a brew: `request(recipe_id, profile)` returns a `BrewTicket` at once. The queue is the only caller of `Brewer.brew` (decision 0012); surfaces don't call the brew action themselves.
- Only one brew runs at a time. The queue gives the machine to the next request only when the brew before it has ended: finished, stopped or failed. A request made while the machine is busy waits, in the order received.
- The machine counts as busy from the moment a request takes its turn (its checks included) until its brew ends.
- Any surface reads the busy state and the queue with `state()`: the running request and the waiting ones, each with its profile, recipe, time asked, status and place (0 running, 1 next). `get(request_id)` gives one request, also after it has left the queue. Who is brewing on screen is stage 2 (#33).
- `cancel(request_id, profile)` takes a waiting request out of the queue. Only the profile that made it may; anyone else gets "Only the person who asked for this brew can cancel it." A request whose turn has come can't be cancelled from the queue.
- The queue's errors are core errors in the one error format (decision 0013), with new stable codes: `brew_request_not_found` (404), `not_your_brew_request` (403) and `brew_request_not_waiting` (409).
- `QueueMachineStatus` adds the queue's busy state to the machine status that decision 0013 serves: busy while the queue runs a brew, or while the machine itself says it is busy.
- Each request runs the whole brew action at its turn, so the limits, ready and standby checks see the machine as it is then. This is how FR-02's proposed "a queued brew runs the ready check again before it starts" is met once #28 plugs the ready check in.
- When a brew ends with a machine problem whose aftermath Finjan can't see (a fault during the brew, a dropped link, no answer, a driver error), every waiting request ends as `not_started`, with a message to check the machine and ask again. Nothing is started by itself after such a problem (NFR-04). A request that failed before the machine did anything (no local copy, limits, the ready check, off the standby screen, a refusal) doesn't stop the queue.
- The queue lives in memory. A waiting request is written to history only when its turn comes, by the brew action. A cancelled or not-started request is not in brew history; the activity log (#27) will record it. A hub restart empties the queue.
- The hub's one Bluetooth link (NFR-05) stays with the driver; the queue never touches the machine itself.

## Why

R-04: two people share one machine and could both press Brew at once. Putting the queue in core, around the one brew action, means every surface and AI goes through it, and no second brew can reach the machine while one runs. Running the checks at each request's turn keeps the safety checks honest for a request that waited. Holding back the queue after an unexplained machine problem follows NFR-04: show the problem and stop.

## Working defaults (spec gaps)

- No limit on how many requests can wait, and no time limit on a waiting request.
- After a machine problem, waiting requests are ended rather than paused for someone to resume.
- Cancelling is by profile name. Stage 1 has one profile; profiles with their own identity are #25 and #26.
- A brew whose events stop coming has no time limit (decision 0012), so it keeps the machine busy until the hub restarts.

## What follows

- In stage 1 there is no ready check, so a waiting request starts as soon as the brew before it ends, before anyone has swapped the cup and filter. Hakim's stage 1 check (#22) should confirm this is acceptable until #28, or ask for a pause between queued brews.
- Wiring the queue into `Hub` and `finjan.main` waits for the ticket that gives the hub its machine driver (decision 0013's "wiring the real machine"). The API endpoints for the queue, with idempotency keys, are #19. Who is brewing and each request's place on every screen are #33.
