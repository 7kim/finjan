# 0006: One limits check, with the limits in a config file

- Status: **Accepted. The limits themselves wait on the machine test in #7 (Q-01)**
- Date: 27 Dec 2026
- Ticket: #12. Spec: NFR-01, section 9, Q-01

## Decision

- The machine limits live in `src/finjan/core/recipes/limits.toml`, not in code. Every limit there has `verified = false` until #7 tests it on Hakim's xBloom Studio.
- Core has one typed recipe model (`finjan.core.recipes.Recipe`) and one check. It runs at three checkpoints, whatever the source (button, sync, AI or MCP):
  - `check_before_save(recipe, source)`
  - `check_on_sync_import(recipe)`
  - `check_before_send(recipe, source)`
- Each returns a `CheckedRecipe`, which only the check can make. Code that saves a recipe or sends one to the machine (#11, #14, #42 and later) takes a `CheckedRecipe`, never a bare `Recipe`. A recipe that fails raises `RecipeRefusedError`, which lists every setting that failed, its value and what is allowed.

## Why

- Core may not import `xbloom` (NFR-24), so the numbers are copied from xbloom-py's spec module into the config file. A test compares them with the pinned xbloom-py, so an update of the pin that changes a limit shows up (R-12).
- A config file makes the change after #7 a one-line edit.
- Requiring a `CheckedRecipe` makes "never sent" something the type checker enforces, not a rule each later ticket has to remember.

## What is not checked yet

- That the pours add up to dose times ratio. xbloom-py checks this, but spec section 9 doesn't list it, so Finjan doesn't refuse on it until #7 shows whether the machine does.
- The bypass temperature uses the pour temperature limit, because section 9 gives none of its own.

## What follows

- #7: change any limit the machine disagrees with, set `verified = true`, and update the edge tables in `tests/test_recipe_limits.py`.
- The driver (#11) converts a `CheckedRecipe` to xbloom-py's format, including room temperature (20) and boiling point (98).
