# 0017: Three profiles in core, each keeping its own data, with shared beans, machine and schedule

- Status: Accepted; the guest's rules (Q-03), the default language and the brother's name are working defaults for Hakim to confirm
- Date: 27 Dec 2026
- Ticket: #26. Spec: FR-49, NFR-16, FR-06 (guest), Q-03, Q-12

## Decision

- **Three profiles**, written by migration 0006 into a new `profiles` table, in the order the Pi lists them:

  | Id | Name | Role | xBloom account |
  | --- | --- | --- | --- |
  | `hakim` | Hakim | `owner` (the admin) | `[xbloom.hakim]`, synced since stage 1 |
  | `brother` | Brother | `member` | none yet; added in #41 |
  | `guest` | Guest | `guest` | none |

- **Shared, not in a profile:** beans, the machine and the schedule. They get their own tables in their own tickets, with no profile column.
- **Kept per profile** (the spec's "kept per profile" column): the **usual**, the **favourites** (`profile_favourites`), the **language** (`en` or `ar`), the **xBloom account link** and the **brew history**. Ratings, taste memory, insights and caffeine come in later tickets as their own tables, each with a `profile` column that is a foreign key to `profiles.id`. A test fails if a new table has a `profile` column that doesn't point at `profiles`.
- **Every brew record carries its profile**: `brews.profile` is now a foreign key to `profiles.id`, so a brew can't belong to a profile that doesn't exist. Stage 1's brews were all Hakim's, so they stay his. `Hub.start_brew` refuses an unknown profile with `profile_not_found` before the request joins the queue.
- **The xBloom account link** is the name of the profile's `[xbloom.<name>]` table in the Pi-only secrets file (decision 0007). Only the name is in the database; the login stays in the secrets file, and the API says only whether a profile has an account.
- **The usual** must be one of the profile's own synced recipes, and brewable, so "brew my usual" can brew it. **A favourite** must be one of the profile's own synced recipes; it may be one that isn't brewable now. Marking a favourite twice, or taking off one that isn't, is harmless.
- **Endpoints** under `/api/v1`, all through `Hub` (decision 0013):
  - `GET /profiles` and `GET /profiles/{profile_id}`
  - `PUT` and `DELETE /profiles/{profile_id}/usual`, body `{"recipe_id"}` for `PUT`
  - `PUT` and `DELETE /profiles/{profile_id}/favourites/{recipe_id}`
  - `PUT /profiles/{profile_id}/language`, body `{"language"}`
  - `GET /profiles/{profile_id}/brews?limit=`: that profile's history only
  - Each answers with the profile as it now stands, or the history.
- New error codes: `profile_not_found` (404) and `profile_keeps_nothing` (409).

## Working defaults (spec gaps and open decisions)

- **Q-03, guest mode (#23, open).** The spec's profiles table says the guest keeps "nothing (see Q-03)", and FR-06 says guest mode shows no profiles, history or settings. Taken here: the guest profile exists, so a guest brew is recorded as the guest's in history and goes to the activity log (#27), but it counts in **nobody's** history: `GET /profiles/guest/brews` answers `profile_keeps_nothing`, and the guest has no usual, favourites, language or xBloom account. Which recipes are on the guest menu is #38, after Hakim answers #23.
- **Q-12, who is on each iPhone (#25, open).** The spec suggests a one-time sign-in per phone. Nothing here decides it: the profile endpoints name the profile in the path, and who may call them waits on #25. Until then the hub is reached only from the Pi and, from stage 2, the tailnet (#29). `POST /brews` still acts as `hakim`, as decision 0016 says.
- **Q-04, the screens (#24, open).** No effect on this ticket.
- **Language.** NFR-16 marks "each profile picks its language" as proposed. Every profile starts in English (`en`); Arabic is `ar`. Which language the guest's screens use is left to #31.
- **The brother's name** shows as "Brother" until Hakim gives it.

## Why

- Keeping the profile id as the key every per-person table points at means one query per profile, and one person's data can't show for another by accident.
- The secrets file already names its xBloom logins by profile (decision 0007), so the link is that name and no login is copied into the database.
- An unknown profile failing before the queue means a typo in a surface can't fill history with brews nobody owns.

## Tests

- `tests/test_profiles.py`: the three profiles and their roles, per-profile isolation of favourites, the usual, the language, the xBloom link and history, a brother's and Hakim's brews on the simulated xBloom Studio landing in their own histories, the guest keeping nothing, every per-person table pointing at `profiles`, and the migration up from stage 1 and back down.
- `tests/test_api_contract.py`: every new operation and error status against the running API.
- All values are fake. Nothing reaches xBloom or a machine.

## What follows

- #41 adds the brother's xBloom login, links it to his profile and syncs his recipes. The recipe sync's tables and the idempotency keys then point at `profiles` too.
- #32 (tap your name on the Pi) and #34 (brew my usual from the iPhone) use these endpoints.
- Migration 0006 revises 0004. PR 121 (#16) adds 0005; whichever merges second moves its `down_revision` to the other.
