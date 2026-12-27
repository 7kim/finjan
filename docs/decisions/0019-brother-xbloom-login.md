# 0019: The brother's xBloom login is linked to his profile, and each profile's account syncs on its own

- Status: Accepted; the login's name, the placeholder name and the "skip until restart" rule are working defaults for Hakim to confirm
- Date: 27 Dec 2026
- Ticket: #41. Spec: FR-13, R-05. Builds on decisions 0007 (secrets file), 0010 (recipe sync) and 0017 (profiles)

## Decision

- **The login stays in the secrets file.** The brother's xBloom email and password go in the Pi-only secrets file (decision 0007) as an `[xbloom.brother]` table, the same shape as Hakim's `[xbloom.hakim]`. Nothing of the login is in the repo, the database or its backup.
- **His profile names that login.** Migration 0008 sets the brother's `profiles.xbloom_login` to `brother`, as migration 0005 did `hakim` for Hakim. Only the name is in the database. A unique index means one login can be linked to one profile only, so one account can't sync into two people's lists; `set_xbloom_login` refuses it with a plain message first.
- **One sync per profile.** `ProfileSyncs` (in `finjan.core.profiles`) gives every profile with a linked login its own `RecipeSyncer`, signing in with that login and keeping the recipes under that profile in `synced_recipes`. A recipe both accounts have is kept once in each list. The links are read at each run, so linking or unlinking a profile counts from the next run.
- **Each account's failure is its own.** The timer runs every profile's sync side by side (`asyncio.gather`). A failed run is logged as a warning naming its profile, recorded in `recipe_sync_runs` for that profile only, and leaves that profile's copies as they were. An unexpected error in one run is logged for that profile, and a run that hangs doesn't hold up the others. Each profile keeps its own lock, so an on-demand sync waits only for a run of its own.
- **His login not on the Pi yet.** When a profile is linked but its `[xbloom.<name>]` table isn't in the secrets file, the timer leaves that profile out, with **one** warning saying what to add, until the hub restarts (the secrets file is read once, at start). Asking for that profile's sync still runs and records the failure with the same advice, so a screen can show it.
- **Tied to profiles.** `synced_recipes.profile`, `recipe_sync_runs.profile` and `brew_request_keys.profile` are now foreign keys to `profiles.id`, as decision 0017 said would come with this ticket.
- **Endpoints** under `/api/v1`, through `Hub`:
  - `GET /profiles/{profile_id}/recipes`: that profile's own synced recipes and its newest sync run.
  - `POST /profiles/{profile_id}/recipes/sync`: sync that profile now.
  - `GET /recipes` and `POST /recipes/sync` stay Hakim's, as in stage 1.
  - New error code `no_xbloom_account` (409) for a profile with no login linked. The guest answers `profile_keeps_nothing`, as elsewhere.
- **The brother's name** comes from the hub's setting `FINJAN_BROTHER_NAME`. Set, it renames his profile at start; unset, he stays "Brother" (decision 0017). A name over 64 characters stops the hub with exit code 78.

## Working defaults (where the spec is silent)

- The login's name is `brother`, matching his profile id.
- Until Hakim gives the brother's name, the placeholder is "Brother", changed by `FINJAN_BROTHER_NAME` with no code change.
- A missing login is skipped by the timer with one warning, rather than a failed run every 30 minutes, which would fill the log and the run history with the same line.
- Both accounts sync on the same 30-minute timer (decision 0010).

## Why

- Keeping each login in the secrets file and only its name in the database follows decision 0007, so adding a second account adds no new place for a secret.
- One syncer per profile reuses the stage 1 sync as it is, so the brother's recipes go through the same limits check, kept-but-not-brewable rule and one-transaction save as Hakim's.
- Running the accounts side by side, each with its own record, means one person's wrong password or xBloom outage never stops the other's recipes from updating.

## Tests

- `tests/test_brother_sync.py`: the link and the unique login, each account signing in with its own login and syncing into its own list, a failure, an unexpected error and a hang in either account leaving the other synced and logged on its own, the missing-login rule, the timer, the hub and API endpoints, two canned accounts through the real driver, the migration up from 0005 and back, and the brother's name setting.
- `tests/test_api_contract.py`: the two new operations and their error statuses against the running API.
- Every login and answer is fake. A test-wide fixture refuses a real HTTP session, so nothing reaches xBloom.

## What follows

- **A real sync of both accounts on the Pi** (#41 "How to test"): Hakim adds `[xbloom.brother]` to the secrets file, restarts the hub, and checks the brother's recipe count and names against his xBloom app.
- #32 (tap your name on the Pi) and #34 (brew my usual) list a profile's recipes with `GET /profiles/{profile_id}/recipes`.
- Migration 0008 revises 0005. If the migrations of #16 or #27 merge first, whichever merges later moves its `down_revision` to the migration before it, so the migrations stay one line.
