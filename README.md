# Finjan

Finjan runs Hakim's xBloom Studio from a Raspberry Pi: a touchscreen, an iPhone web app, and later an AI barista called Gahwaji.

> **This repository is public.** Never add secrets, personal data, or code from a project whose license doesn't allow it to be published, such as one with no license or a paid tier ([0005](docs/decisions/0005-reused-code-notes.md)). Code Finjan copied from other projects is listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Finjan itself has no open source license yet, so all rights are reserved.

## Status

- **Not tried on the real machine yet.** `FINJAN_MACHINE=xbloom` with the machine's Bluetooth name runs the hub on the real xBloom Studio ([how](docs/setup.md#connecting-the-real-xbloom-studio)), but so far it has only been tested over a simulated link. `FINJAN_MACHINE=simulator` brews on a simulated machine; unset, the hub reports no machine.
- **Built:** the stage 1 and most of the stage 2 features below, plus bean bags and cup ratings from stage 3. The checks on the real machine and iPhones ([#22](https://github.com/7kim/finjan/issues/22), [#50](https://github.com/7kim/finjan/issues/50)) are still to do.
- **Not built yet:** the morning schedule, the MCP server, and voice. The [build index](https://github.com/7kim/finjan/issues/1) lists every ticket by stage, and the [open issues](https://github.com/7kim/finjan/issues) include known bugs.

## What it does

**On the Pi touchscreen**

- A five-second startup animation with a different example coffee each time ([0071](docs/decisions/0071-startup-animation.md)), and an animated screensaver with the clock ([0072](docs/decisions/0072-orbit-screensaver.md)).
- An idle screen with a clock and the grams of beans left ([0037](docs/decisions/0037-pi-idle-screen.md)).
- Tap your name, then a recipe, then **Confirm**, and it brews ([0085](docs/decisions/0085-one-confirm.md)).
- Guest mode: a short menu Hakim picks, with no names, history or settings shown ([0038](docs/decisions/0038-pi-guest-mode.md)).

**On the iPhone**

- A web app that installs to the Home Screen and works over Tailscale. Each phone signs in to one profile with a one-time code from the Pi ([0026](docs/decisions/0026-iphone-web-app.md)).
- Brew your usual from the home screen ([0030](docs/decisions/0030-iphone-brew-usual.md)).
- Make and edit recipes, add bean bags, and import a friend's recipe.
- Get a starting recipe for a new bag, from its origin, its roast and the cups you liked ([0073](docs/decisions/0073-starting-recipe.md)).
- Compare two of your recipes blind: Finjan brews them in a hidden order, and shows which was which once you have rated both ([0074](docs/decisions/0074-blind-taste-test.md)).
- See a short report of your last full week: cups, favourite recipe, beans, ratings and caffeine ([0075](docs/decisions/0075-weekly-report.md)).
- Count your paper filters, grinder tablets and descaler, with a shopping list for what runs low ([0076](docs/decisions/0076-supplies.md)).
- Rinse the empty paper filter before a brew, with a second tap before any coffee starts ([0077](docs/decisions/0077-filter-rinse.md)).
- Test the water with one tap and one question ([0081](docs/decisions/0081-easy-water-test.md)).
- Ask Gahwaji about your recipes, brews and beans, in Arabic or English ([0055](docs/decisions/0055-gahwaji-chat.md)), or to brew, save a recipe or add beans, once you confirm its card ([0057](docs/decisions/0057-action-cards.md)). Its skills are buttons ([0058](docs/decisions/0058-skill-buttons.md)), and it explains why a brew failed ([0059](docs/decisions/0059-fix-a-problem.md)). It makes a recipe from the taste you describe ([0060](docs/decisions/0060-recipe-from-taste.md)) and remembers what each of you likes ([0061](docs/decisions/0061-taste-memory.md)). Tell it a coffee was too sour and it offers one small change ([0065](docs/decisions/0065-recipe-coach.md)). "Save it and brew it" does both from one card ([0062](docs/decisions/0062-save-it-and-brew-it.md)).
- With no AI, tell Gahwaji "brew my usual", "brew" and a recipe's name, "stop" or "what's next" ([0070](docs/decisions/0070-offline-commands.md))

**On both**

- The live brew, with its pour, weight and time left, and a button to stop it. A phone stops only its own person's brew ([0036](docs/decisions/0036-live-brew-screen.md)).
- Whose brew is running and who is waiting ([0035](docs/decisions/0035-queue-names-on-every-surface.md)).
- Rate a cup from 1 to 5 in one tap, or skip ([0034](docs/decisions/0034-cup-ratings.md)).
- Score how it tasted, and look back at your last cups ([0064](docs/decisions/0064-taste-scores.md)).
- See a cup's weight over time beside its recipe, and compare two of your cups ([0078](docs/decisions/0078-brew-graphs.md)).
- Ask what to brew now, and get up to three picks from your ratings, your beans and the time of day ([0068](docs/decisions/0068-what-should-i-brew.md)).
- Dial in a new bean: three test cups with different grinds, and the best becomes its recipe ([0066](docs/decisions/0066-dial-in-mode.md)).
- Send a recipe from your iPhone to the Pi, then check it and brew it there ([0067](docs/decisions/0067-send-to-the-pi.md)).
- Arabic, laid out right to left, and English, set for each profile ([0029](docs/decisions/0029-arabic-and-english.md)).

**Recipes**

- Each profile's xBloom recipes sync to local copies, so brewing works without the internet ([0010](docs/decisions/0010-recipe-sync.md)).
- Recipes made in Finjan are checked against the machine's limits, keep every version, and are written to their maker's xBloom account ([0033](docs/decisions/0033-recipes-made-in-finjan.md), [0040](docs/decisions/0040-recipe-versions.md), [0041](docs/decisions/0041-write-made-recipes-to-xbloom.md)).
- Add a recipe from an xBloom share link or QR code, after a preview ([0042](docs/decisions/0042-recipes-from-share-links.md)).
- Sort by name, favourite, rating, most recent or most used ([0031](docs/decisions/0031-recipe-sorting.md)).

**Safe brewing**

- One brew at a time, from a first-come queue ([0014](docs/decisions/0014-one-brew-queue.md)).
- One **Confirm** before every brew says that the beans, filter, water and cup are in place. Only a person can give it ([0024](docs/decisions/0024-ready-check.md), [0085](docs/decisions/0085-one-confirm.md)).
- A warning when the tank is low and the recipe needs more ([0039](docs/decisions/0039-low-water-warning.md)).
- A suggestion of decaf after each person's caffeine cut-off hour, which never stops a brew ([0053](docs/decisions/0053-decaf-after-the-cut-off.md)).
- Claude and Codex on your computer: ask about your recipes, beans and brews, or brew after you confirm ([0080](docs/decisions/0080-mcp-server.md)).
- An iced version of any recipe: less hot water, and how much ice to put in the cup ([0079](docs/decisions/0079-iced-recipes.md)).
- Another dose or ratio for one cup, with every pour scaled to match, to brew once or save as new ([0052](docs/decisions/0052-one-time-changes.md)).
- The brew stops if water starts before the grinder has run ([0015](docs/decisions/0015-whole-bean-check.md)).
- A brew cut short by a power cut is recorded as interrupted and never resumed ([0025](docs/decisions/0025-brew-interrupted-by-a-restart.md)).

**Records**

- Profiles for Hakim, his brother and a guest, each with their own usual, favourites and history. The guest keeps nothing ([0017](docs/decisions/0017-profiles.md)).
- Shared bean bags that count down with each brew and warn when low ([0043](docs/decisions/0043-bean-bags.md)).
- One AI for the whole hub: a free Gemini key by default, or a Claude API key, tested when saved and kept only on the Pi ([0054](docs/decisions/0054-bring-your-own-ai.md)).
- An activity log at `/log` of who changed what, and from where ([0018](docs/decisions/0018-activity-log.md)).

**Running it**

- One command installs the hub on a fresh Pi and starts it on boot ([0021](docs/decisions/0021-stage-1-installer.md)).
- Tailscale and a firewall keep it to the home network and the tailnet ([0023](docs/decisions/0023-installer-tailscale.md)).
- A daily backup to a separate private repo, and a weekly test that restores it ([0027](docs/decisions/0027-daily-backup.md), [0028](docs/decisions/0028-restore-test.md)).

## The hub's four layers

| Folder | Layer | May import |
| --- | --- | --- |
| `src/finjan/driver` | Machine driver: all xBloom code, the one owner of the Bluetooth link | xbloom-py |
| `src/finjan/core` | Core actions and rules, and the local database | `finjan.driver` |
| `src/finjan/api` | HTTP API | `finjan.core` |
| `src/finjan/mcp` | MCP server (empty until stage 4) | `finjan.core` |
| `tests` | Tests | anything |

`web/` is the source of the new phone app (TypeScript and React), built into `src/finjan/api/phone_app` with `make web` ([0086](docs/decisions/0086-new-phone-app.md)). The approved design is in [docs/design/](docs/design/).

`src/finjan/main.py` is the entry point (`finjan-hub`) above the four layers: it only puts them together. `make layers` (and CI) fails if any import breaks these rules (NFR-24).

## Getting started

See [docs/setup.md](docs/setup.md). In short:

```sh
make install   # dependencies and the pre-commit secret scan
make check     # lint, format check, type check, layer check, tests and the phone app's checks
```

To try it with no machine, set up the [secrets file](docs/setup.md#the-secrets-file), then run the hub on the simulator:

```sh
FINJAN_MACHINE=simulator uv run finjan-hub
```

Then open `http://127.0.0.1:8000/` for the Pi screen or `http://127.0.0.1:8000/app/` for the iPhone app. The app that will replace it is being built at `http://127.0.0.1:8000/next/`.

To install it on the Pi, see [Installing on the Pi](docs/setup.md#installing-on-the-pi). For the phones, see [Tailscale](docs/setup.md#tailscale-the-tailnet-and-the-iphones) and [The iPhone web app](docs/setup.md#the-iphone-web-app).

## The hub API

Every surface uses one API, under `/api/v1` (FR-48, NFR-25). Its OpenAPI document is [docs/api/openapi.json](docs/api/openapi.json); run `make openapi` after changing a route or a model. See [decision 0013](docs/decisions/0013-hub-api-v1.md).

## More

- [docs/decisions/](docs/decisions/): a short record of each design decision
- [CHANGELOG.md](CHANGELOG.md)
- [CONTRIBUTING.md](CONTRIBUTING.md): how issues move through the triage labels
