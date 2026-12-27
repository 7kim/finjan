# 0018: Every core action writes one activity log entry; the surface and the AI come with every change

- Status: Accepted; the surface and AI rules, what counts as an action and the log page are working defaults for Hakim to confirm
- Date: 27 Dec 2026
- Ticket: #27. Spec: FR-51, US-37, FR-03 (overrides are logged), FR-06 (guest brews go to the log), NFR-25

## Decision

- **One table**, `activity_log`, written by migration 0009. Each entry has:

  | Field | What it holds |
  | --- | --- |
  | `at` | When the action ended, in UTC, from the hub's clock |
  | `action` | `brew_requested`, `brew_request_cancelled`, `recipes_synced`, `usual_set`, `usual_cleared`, `favourite_added`, `favourite_removed` or `language_set` |
  | `profile` | The profile the action was for: the brew's owner, or the profile changed. A foreign key to `profiles.id` |
  | `surface` | `pi`, `iphone`, `gahwaji`, `mcp`, `widget`, `alexa` or `schedule`, as the request said |
  | `ai` | `gemini`, `openai`, `claude` or `codex`, as the request said, or none |
  | `outcome` | `done`, or the stable error code the action failed with, such as `low_water` |
  | `recipe_id`, `request_id`, `brew_id`, `detail` | What the action was about, where it has one. `brew_id` is a foreign key to `brews.id` |

- **Every core action that changes something writes exactly one entry**, in `Hub`, so the API, the MCP server and the schedule all get it from the one place (FR-38, NFR-24). Reads write nothing.
- **Failures are logged too**, with their code, because a log Hakim can trust shows what was refused as well as what was done. A brew that failed before the machine started it names its brew in history.
- **Nothing is logged when nothing was asked or there is no one to log it for**: a retry with a kept idempotency key asks for nothing new (the first request's entry stands), and an action for a profile Finjan doesn't have has no profile to point at.
- **Entries are only added.** The one later change is filling in `brew_id` for a brew request that waited in the queue, once its turn comes. Nothing deletes entries; they go to the daily backup (#48) with the rest of the database.
- **The surface and the AI are passed with every request, never guessed.** Every API request that changes something sends a `Finjan-Surface` header, and a `Finjan-AI` header where an AI was involved. Without the surface the request is refused with `invalid_request`. In core, every such `Hub` method takes a required `source`.
- **The surface and the AI must fit**, checked in core (`ActivitySource`), and refused with the new code `invalid_activity_source` (422):
  - `gahwaji`, `mcp` and `widget` always act through an AI, so they must name it.
  - `pi`, `iphone` and `schedule` have no AI, so naming one is refused (the spec's Pi has "no AI or voice").
  - `alexa` may name one or not.
- **Reading the log**: `GET /api/v1/activity?profile=&surface=&limit=`, newest first, up to 200 entries. An unknown profile is `profile_not_found`. The guest's entries are in it (FR-06).
- **A simple log view on the Pi** at `/log`: one server-made page with no scripts, so it works offline, with 48 px filter links by profile and by surface and the newest 100 entries. It calls the same core action and stays out of the OpenAPI document.

## Working defaults (spec gaps and open decisions)

- **What counts as an action.** The spec says "every action". Taken here: every hub action a person asks for that changes something. Reads are not logged, so the log stays readable. The 30-minute recipe sync timer isn't logged here: no surface asked for it, and each run is already kept in `recipe_sync_runs`.
- **Which profile.** The profile the action was for. `POST /profiles/{profile_id}/recipes/sync` (#41) logs the profile synced. Until #25 (Q-12) decides who is on each iPhone, `POST /brews`, `DELETE /queue/{id}` and `POST /recipes/sync` still act as `hakim` (decisions 0016 and 0017), so their entries say `hakim`.
- **The AI's name** is the provider, not the model. A model name can be added to `detail` later without a migration.
- **Header names**: `Finjan-Surface` and `Finjan-AI`.
- **Time on the log page** shows in UTC until the screens are designed (#24) and Arabic is added (#31).
- **Who may read the log.** Nothing limits it yet: the hub is reached only from the Pi and, from stage 2, the tailnet (#29). Q-12 (#25) decides who is who.
- **The ready check override** (#28) will log through this table with its own action, as FR-03 asks.

## Why

- Writing the entry in `Hub`, around each action, means no surface can skip it and no rule is written twice.
- A required header, checked in core, makes a surface that forgets to say where it is fail loudly in development, rather than fill the log with guesses.
- Keeping the outcome as the stable error code means the log reads the same as every surface's errors (NFR-25).

## Tests

- `tests/test_activity.py`: each hub action through the API writes exactly one entry with the right fields; a retry with a kept key and an unknown profile write nothing; failures keep their code; a waiting request gets its brew once its turn comes; the guest's brews are logged; the surface and AI rules; the read endpoint's filters; the log page; the migration up from 0008 and back down.
- `tests/test_api_contract.py`: `GET /activity` and the new 422 answers against the running API, and every change now sends `Finjan-Surface: pi`.
- All values are fake. Nothing reaches xBloom or a machine.

## What follows

- Every surface sends `Finjan-Surface` on each change. The Pi touchscreen (#20) sends `pi` on every change from this PR on; the iPhone app (#30) `iphone`, Gahwaji (#70) `gahwaji` with its AI, the MCP server (#79) `mcp` with `claude` or `codex`.
- #28 adds the override action. #56 (insights) can check a week of brews against this log.
- Migration 0009 revises 0008, PR 130's link of the brother's xBloom login (#41).
