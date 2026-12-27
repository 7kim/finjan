# 0016: Brew, queue and history endpoints, with idempotency keys kept in the database

- Status: Accepted; the key lifetime, the 202 answer and the profile in stage 1 are working defaults
- Date: 27 Dec 2026
- Ticket: #19. Spec: FR-48, NFR-25, FR-02, FR-01

## Decision

- **Six endpoints** under `/api/v1`, all through `Hub` (decision 0013):
  - `POST /brews` asks for a brew of a synced recipe, body `{"recipe_id"}`, with a required `Idempotency-Key` header. It answers `202` with the brew request.
  - `GET /queue` gives the busy state, the running request and the waiting ones, first come first.
  - `GET /queue/{request_id}` gives one request, waiting, running or gone from the queue.
  - `DELETE /queue/{request_id}` cancels a waiting request (decision 0014's rules).
  - `GET /brews?limit=` gives brew history, newest first (1 to 200, default 50), and `GET /brews/{brew_id}` gives one brew.
- A **brew request** in the API carries its id, profile, recipe, time asked, status (`waiting`, `running`, `done`, `cancelled`, `not_started`), place in the queue, a message when it left without running, and its **brew from history** once its turn came. A **brew** carries its status, `ok`, the failure and the message the person saw, the machine's own reasons, the water it needed, the weight and time at the end, the firmware and its three times: the results and the reasons in one place.
- **Idempotency keys.** The first request with a key asks the queue for a brew. A retry with the same key from the same profile gets that same request back, as it stands now, with the header `Idempotent-Replayed: true`, and never asks for a second brew. A key that already asked for another recipe gets `422 idempotency_key_reused`. A key is 1 to 128 visible ASCII characters, such as a UUID, and keys are kept per profile.
- Keys are **kept in the database** (`brew_request_keys`, migration 0004) with the request id and, once its turn comes, the brew id. A retry after a hub restart still finds its brew. A keyed request that was still waiting when the hub restarted comes back as `not_started` with "Finjan restarted before this brew's turn came, so it didn't start. Ask again." The queue's request ids start above every id a kept key holds, so an old id never names a new request.
- A key is kept for **24 hours**, then dropped; the same key after that asks for a new brew.
- When a request's turn comes at once, **`POST /brews` answers once the machine has started the brew**, so the answer says whether it started. A request that has to wait answers at once with its place.
- A brew that **fails before the machine starts it** answers with an error whose code says why, and its message is the one saved in history. A retry with the same key gets the same error, and history keeps the brew with its reason. The codes: `recipe_not_found` (404), `recipe_not_brewable`, `not_on_standby`, `machine_held`, `low_water`, `machine_busy`, `machine_refused` and `not_ready` (409), `recipe_outside_limits` and `recipe_not_supported` (422), `driver_error` (502), `machine_unavailable` (503) and `machine_no_reply` (504). A machine fault or a dropped link only happens after a brew started, so it is no error to the request; history and the request's brew show it.
- The brew action now records a **held link as `machine_held`**, apart from `machine_unavailable` (off or out of range), so a surface can ask the person to close the xBloom app (NFR-05, as decision 0013 planned).
- **Which profile.** Stage 1 has one profile, so every API request acts as `hakim`. Profiles with their own identity (#25, #26) add who is asking; `not_your_brew_request` (403) is mapped but no route can return it yet.
- **The entry point** builds the brew action and the queue on the same driver the machine status reads. With `FINJAN_MACHINE=simulator` the hub brews on the simulated xBloom Studio. With no machine, `POST /brews` answers `503 machine_unavailable`, and the queue reads as empty.
- New error codes: `machine_unavailable`, `machine_busy`, `machine_refused`, `machine_no_reply`, `recipe_not_supported`, `not_ready`, `driver_error`, `idempotency_key_reused` and `brew_not_found`.

## Why

- A phone on a weak connection retries. Without a key, a retry after a lost answer could start a second brew on a full cup. Keeping the key in the database means even a hub restart between the brew and the retry can't brew twice.
- Answering once the brew has started lets the touchscreen say "brewing" or "go back to the home screen" from one call, and the stable code lets it act without reading the message (NFR-22, NFR-23).
- `202` says the request was taken, which is true whether it runs at once or waits.

## Working defaults (spec gaps)

- Keys last 24 hours.
- The key goes in an `Idempotency-Key` header, as the IETF draft for idempotency keys and common payment APIs do.
- `POST /brews` answers `202` for both a new request and a retry.
- History is for everyone, newest first, with a limit and no paging yet.

## Tests

- `tests/test_api_contract.py`: every new operation and error status against the running API on uvicorn, on a simulated xBloom Studio: a brew, its retry, a second brew queued behind it, cancels, each start failure with its code, and history.
- `tests/test_brew_api.py`: the integration test from #19 (the same request twice with one key brews once on the simulator), two retries at once, retries after a restart and after a day, keys per profile, the busy state, and a hub with no machine.
- All values are fake. Nothing reaches xBloom or a machine.

## What follows

- On the real machine (#22): a brew from the API, and a retry with its key, should start one brew.
- #25 and #26 add the profile to each request, and with it `not_your_brew_request`.
- If a request is lost in the moment between its turn and the machine's answer when the hub restarts, the retry says `not_started` even if the machine did start; the brew still shows in history. #40 (power cut during a brew) covers that case.
