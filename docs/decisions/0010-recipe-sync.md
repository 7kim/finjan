# 0010: Recipe sync keeps a local copy of every recipe, every 30 minutes and on demand

- Status: Accepted. The interval is a working default; the first real sync on the Pi is still to do
- Date: 27 Dec 2026
- Ticket: #14. Spec: FR-12, NFR-14, R-02

## Decision

- The hub syncs Hakim's xBloom recipes **every 30 minutes**, once at start, and whenever someone asks (`RecipeSyncer.sync_now`). The spec sets no interval (#14 notes). Only one run goes at a time; an on-demand run waits for a timed one, then runs.
- Each run signs in with `secrets.xbloom["hakim"]` from the secrets file (decision 0007), pulls the account's own recipes and the ones saved from share links, and saves a local copy of each in the `synced_recipes` table.
- Every recipe goes through `check_on_sync_import` (decision 0006). One that fails, or that has a value the driver can't read (an unknown cup type, pattern or setting), is **kept but marked not brewable**, with every reason in `not_brewable_reason`.
- A run saves all its changes in one transaction. If it fails (wrong login, no internet, xBloom down, an odd answer, a database error), the local copies stay exactly as they were and still brew. The failure is logged as a warning, and every run, ok or failed, is a row in `recipe_sync_runs` for the screens to show later.
- If only part of the account could be read (#120), the run saves that part, marks nothing as gone, and is recorded as failed with the reason and its counts. xbloom-py says nothing about what it leaves out: a shared list that failed, a recipe it can't parse, and anything past the first 100 of a list. The driver watches for all three. An account with 100 or more recipes in one list therefore never has a clean sync until Finjan reads further pages.
- A recipe that leaves the account is **kept**, with `in_account` set to false, and stays brewable. A sync never takes a recipe away from the Pi. It comes back to `in_account` if the account lists it again.
- **The local copy is the source of truth for brewing.** `recipe_for_brewing` reads it from the database, refuses a not-brewable copy with its reason, and runs `check_before_send` again, so a change to the limits file still counts. It never asks the account.
- Layers: the driver's `account` module holds the plain types core uses (no xbloom-py import). The driver's `xbloom_account` module is the only code that talks to the xBloom cloud, through xbloom-py's `XBloomCloudClient`. Core takes any `RecipeAccount`, so tests pass a fake and core never imports xbloom-py, even indirectly.
- xbloom-py is now `xbloom-py[cloud]==0.8.0`, the same pinned version with the extra that adds `aiohttp` and `cryptography` (decision 0003).

## Why

- 30 minutes keeps a recipe made in the xBloom app on the Pi within half an hour, at 48 small requests a day. A person who just made one can sync at once.
- Keeping failed and removed recipes, with the reason, lets the screen say why a recipe can't brew instead of it vanishing (NFR-14, R-02).
- Checking again before sending means a recipe saved under old limits can't reach the machine after #7 changes them.

## Tests

- `tests/test_recipe_sync.py` and `tests/test_xbloom_account.py` use a fake login and made-up account answers in `tests/fixtures/xbloom_account/`, in the shape xbloom-py parses. They were not recorded from Hakim's account.
- A test-wide fixture refuses to open a real HTTP session, so no test can reach xBloom.

## What follows

- **One real sync on the Pi** (#14 "How to test"). Run it once the hub has an entry point, and check the recipe count and names against the xBloom app. Replace the canned answers with recorded ones then, with the login and token taken out.
- The hub's entry point (with #18 or #21) makes an `XBloomAccount()`, starts `RecipeSyncer.run_on_timer()` after `load_secrets_or_exit` and `install_log_redaction`, and gives the API's sync button `sync_now`.
- #15 brews with `recipe_for_brewing`. #20 lists `list_local_recipes` and shows `not_brewable_reason` and `last_sync_run`.
- #41 adds the brother's profile: a second `RecipeSyncer` with `profile="brother"`.
