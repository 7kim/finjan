# 0024: The ready check runs in the hub at each brew's turn, and only a person on the Pi or their iPhone can skip it

- Status: Accepted; the time to answer, the surfaces that may override and the Pi's check screens are working defaults for Hakim to confirm. The Pi's ticks and its skip button are replaced by one Confirm in [0085](0085-one-confirm.md); the hub's rule stays
- Date: 27 Dec 2026
- Ticket: #28. Spec: FR-03, FR-02 (proposed: a queued brew runs the ready check again), NFR-02
- Source: the Finjan spec wasn't reachable from the session that built this, so it was built from issues #28, #5 and #1 and decision records 0012, 0014 and 0018. Anything below that the spec words differently should follow the spec.

## Decision

- **Where it lives.** `finjan.core.ready.ReadyGate` is the brew action's ready check (decision 0012, step 2). `brew_queue()` always builds the brew action with it, and `Hub` refuses a queue whose brew action has any other check (`TypeError`), so no surface, AI or MCP tool can reach the machine without it.
- **What it asks.** Four things, in this order: `beans`, `filter`, `water`, `cup`. The hub can't see any of them, so a person says they are in place. The brew goes on only when all four are said to be in place, or with an override. Anything missing stops the brew before the machine is touched, as `not_ready` with a message naming what is missing.
- **Every answer says who said it** (`said_by`: `person` or `ai`). An AI may pass on a person's words, such as Gahwaji relaying "the cup is in", with `said_by: person`. An answer with `said_by: ai` is refused from every surface with the new code `ready_check_needs_a_person` (403).
- **The override** skips the check for one brew. It is taken only from a person on the Pi touchscreen (`Finjan-Surface: pi`) or their iPhone's own buttons (`iphone`), which carry no `Finjan-AI` by decision 0018's rules. From any AI path (`gahwaji`, `mcp`, `widget`, `alexa` with or without an AI) it is refused with `ready_check_needs_a_person`, even when the request says a person asked for it: the hub can't check what the person really said. The schedule can't answer the check at all until Q-02 (#61) decides how a 7:00 brew passes it.
- **When it counts.**
  - `POST /brews` takes an optional `ready` answer. When the brew's turn comes at once, that answer counts. With no answer, that brew doesn't start (`not_ready`, "check that the beans, filter, water and cup are in place, then brew again").
  - A request that waits behind another brew is asked again when its turn comes (FR-02, proposed, taken as written per #5's working default), because the cup and filter of the brew before it are still in the machine. Its answer from the request is not used.
  - While it asks, the request reads as `running` with `ready_check_answer_by` set. A person answers at the new `POST /queue/{request_id}/ready`, and the answer comes back once the machine has started the brew, like `POST /brews`. Answering a request that isn't asking is `ready_check_not_asked` (409).
  - Nobody answering before `ready_check_answer_by` ends the request's brew as `not_ready`, and the queue goes on to the next request.
  - An answer counts for that one brew only; the next brew asks again.
- **Logging (FR-03, through the activity log of decision 0018).** No migration was needed: the log's `action` is a plain string.
  - An answer sent with `POST /brews` is part of that request, so it goes in the request's one `brew_requested` entry: its `detail` says "override for this brew, said by a person", or that all four were in place.
  - An answer at a queued brew's turn writes its own entry: `ready_check_answered` or `ready_check_overridden`, for the brew's owner, with the surface and AI it came from, the request and the brew.
  - Refused answers are logged with their code, as decision 0018 logs every failure.
- **The Pi touchscreen** shows the four as large ticks (48 px targets) on the confirm screen. Brew is enabled once all four are ticked, and "Skip the check this once" sends an override. A queued brew whose turn comes shows the same ticks again on a "Your turn" screen.

## Working defaults (spec gaps and open decisions)

- **Who gave the override.** Until #25 (Q-12) decides who is on each iPhone, the entry records the surface and that a person said it; the profile is the brew's owner (decision 0018 still acts as `hakim` for API requests).
- **The time to answer** at a queued brew's turn is 5 minutes (`ANSWER_WITHIN`). The queue stays busy while it asks.
- **Override surfaces** are the Pi and the iPhone's own buttons only. Alexa's own voice (no AI named) is left out, since a voice request reaches the hub through Amazon.
- **The schedule** can't answer or override until Q-02 (#61).
- **Answer wording**: `said_by`, `in_place` and `override` in the API; the item names `beans`, `filter`, `water`, `cup`.
- **The issue's third criterion** says an AI can pass on a person's words but can't carry an override decided by an AI alone. This build is stricter for overrides: no AI path can carry one at all, only a person's own touch. Checklist answers relayed by an AI with `said_by: person` are taken.

## Why

- Running the check inside the one brew action, at the request's turn, means it sees the machine as it is then (decision 0014), and no surface can skip it (NFR-02).
- An AI can misread or invent a "yes". Making every answer say who said it, and keeping the override to a person's own touch, means an AI can't brew into a missing cup by itself.
- Asking again at a queued brew's turn closes the gap decision 0014 noted: in stage 1 a waiting brew started before anyone swapped the cup and filter.

## Tests

- `tests/test_ready_check.py`: a brew with no passed check or override is refused before the machine; a passed check brews; an override from the Pi and the iPhone brews and is logged with its surface; a queued brew asks again at its turn, in core and through the API; an override from every AI path, Alexa and the schedule is refused, in core and through the API, with nothing queued; an answer an AI decided alone is refused from everywhere; an AI can pass on a person's check; an override at a queued brew's turn through an AI is refused and the request keeps asking; an override counts for one brew; nobody answering ends the brew and the queue goes on; the hub refuses a queue without the ready check.
- `tests/test_api_contract.py`: the new operation and every status it documents, against the running API.
- `tests/screen/*.test.mjs`: the ticks, the skip button and the turn screen.
- All values are fake. Nothing reaches xBloom or a machine.

## What follows

- #32 (Pi brew flow) and #34 (iPhone) build their screens on these endpoints. #33 can show "asking" from `ready_check_answer_by`.
- #61 (Q-02) decides how a scheduled brew passes the check; until then the schedule's answers are refused.
- #25 (Q-12) lets the log name the person who gave an override.
