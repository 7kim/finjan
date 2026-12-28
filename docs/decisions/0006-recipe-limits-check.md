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
- The pours must add up to dose times ratio, to less than 1 ml (#118). The machine takes its ratio from the pours and the dose, only up to 1:25.5, and xbloom-py scales the pours down to fit without saying so. A ratio inside the limits that matches its pours can't reach that. The 1 ml is there because the machine counts dose times ratio cut to whole ml. The failure names the ratio the pours make, on the `ratio` field, once the dose, the ratio and each pour's water pass on their own.
- Doses are whole grams (#119), though spec section 9 gives the Omni dripper 0.5 g steps. The machine's dose command carries a whole number, and xbloom-py rounds half grams without saying so: 15.5 g and 16.5 g both went out as 16 g. The driver refuses a dose that isn't whole too, so a changed limit can't bring the rounding back. #7 should confirm whether the xBloom app sends half grams.
- Bypass water isn't counted in the ratio, as in xbloom-py. This is a working default: no real recipe with bypass has been checked, and the driver doesn't send bypass yet.

## What is not checked yet

- The bypass temperature uses the pour temperature limit, because section 9 gives none of its own.
- Water can still move by up to 3 ml. The machine's ratio has one decimal, so for an odd dose at a half ratio xbloom-py picks the nearest total the machine accepts: 25 g at 1:5.5 (137.5 ml) goes out as 140 ml.

## What follows

- #7: change any limit the machine disagrees with, set `verified = true`, and update the edge tables in `tests/test_recipe_limits.py`.
- The driver (#11) converts a `CheckedRecipe` to xbloom-py's format, including room temperature (20) and boiling point (98).
