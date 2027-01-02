# Changelog

All notable changes to Finjan are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Added

- **Gahwaji** in the new phone app at `/next/` (#259): ask in Arabic or English, or start from a button for each skill. Cards show everything that would happen, with **Confirm**, **Stop** and **Undo**, and Confirm on a brew card leads to the live brew. With no AI, the Pi's own commands still work. **Dial in a bean** and **My report** open their own pages. Decision 0094.
- **Make recipes** in the new phone app at `/next/` (#258): **New recipe** asks for a name and four numbers, with every setting behind them, and each limit problem shows beside its field. Edit a recipe made in Finjan, go back to any earlier version, or add one from a link or a QR code after seeing it. Recipes you made show at once, before they reach the xBloom app. Decision 0093.
- **Recipes** in the new phone app at `/next/` (#257): your recipes by most used, recent, rating or favourites, and **Sync now** with the time of the last sync. A recipe shows each pour, can be your favourite, your usual or on the guest menu, and brews from its own page. **Change this cup** changes the coffee, the ratio, or hot to iced, for one brew or as a new recipe. New: `dose_g` on each recipe in a list, and `one_time` on a brew request. Decision 0092.
- **Brew a cup** in the new phone app at `/next/` (#256): your usual in two taps, the two recipes you brewed last, and **What should I brew?**. Then Confirm with the filter rinse, the live brew with its ring and **Stop**, and the rating and taste scores. Waiting, your turn, low water, no machine, a failed brew and a stopped one each have a screen. New: `DELETE /phone/queue/{request_id}`, so a phone can cancel its own person's waiting brew. Decision 0091.
- **Settings** in the new phone app at `/next/` (#263): the screensaver's coffees, the guest menu, the filter rinse, the decaf hour, what Gahwaji remembers, the AI key, Connect Claude, the language, each person's name and xBloom login, and signing out. Each change is saved at once, and says so if it couldn't be. New: `PUT` and `DELETE /phone/guest-menu/{recipe_id}`, for the owner's phone only. Decision 0090.
- The start of the new phone app, at `/next/` (#255): sign-in, the five tabs in the approved look, light and dark, English and Arabic. The tabs are empty until their own tickets, and today's app at `/app/` stays as it is. Decision 0086.
- **Connect Claude** in the phone app (#247): it makes one short line to run on a computer, which connects Claude Code to your own Finjan. The app lists your connected computers, and you can remove one.
- Screensaver modes: the Pi's screensaver names a coffee for five minutes at a time, and **Screensaver** on the iPhone chooses our bag, the 12 examples or both. Only the bag in use says "In the machine". The clock is now lights on the drawn machine, and First Roast shows the coffee that was on the screensaver. A bag can have a variety and a process. Not tried on the Pi yet. New: `PUT /screensaver`, `screensaver` on `GET /idle`, `PUT /beans/bags/{bag_id}/coffee`, `variety` and `process` on each bag, the activities `screensaver_set` and `bean_bag_coffee_set`, and migration 0046. Decision 0084.
- A new brewing screen on the Pi and the iPhone (#245): a ring with one arc for each pour fills as the machine pours, with the water in ml in the middle and what the machine is doing under it.
- Water test (#243): **Test water**, on the Pi's first screen and in the iPhone's water tank panel, asks for an empty cup once, pours 45 ml with no coffee and says whether it worked. It is no cup, so it isn't in your history.
- The live brew shows the water poured in ml, out of the recipe's water, as the machine measures it (#243). Coffee in the cup and the brew graph are in ml too. Beans and ice stay in grams.
- Claude and Codex can use Finjan from a computer on the tailnet (#79): an MCP server at `/mcp` with the same tools Gahwaji has. They read your recipes, history and beans, and brew or save only after a preview and a separate `confirm`. A computer signs in with a code from the Pi, like a phone. See [setup](docs/setup.md#claude-and-codex-on-a-computer). Decision 0080.
- Iced recipes (#174): **Make it iced**, under **Change or make iced** on the iPhone and the Pi, swaps part of a recipe's water for ice at the same dose, 40% to start with. The Confirm screen says how many grams of ice to put in the cup. Brew it once, or save it as its own recipe; the hot one stays as it is. New: `ice_percent` on `GET /profiles/{profile_id}/recipes/{recipe_id}/one-time` and in `one_time`, and `ice_g` on recipes and picks. Not tried on the real machine yet. Decision 0079.
- Brew graphs (#172): under My cups on the iPhone and the Pi, **Show the graph** draws a cup's weight over time and the start of each pour, beside the water its recipe asked for, and compares it with another of the person's cups. Measured and planned lines are told apart, and silence from the machine is a gap. Readings are saved after the brew, for 90 days, on the Pi only. Only brews from now on have one. New: `GET /profiles/{profile_id}/cups/{brew_id}/graph`, `GET /phone/cups/{brew_id}/graph`, `has_graph` on each cup, and migration 0044. Decision 0078.
- Filter rinse (#160): each person can turn on a rinse of 45, 60 or 75 ml of hot water on their iPhone. The Confirm screen on the iPhone and the Pi then offers to rinse the empty paper filter first. The coffee never follows by itself: **Confirm** waits until the rinse ends, and the person empties the cup first. A rinse is in no history or count, but the tank and the low-water warning count its water. The whole sequence is not tried on the real machine yet. New: `PUT /profiles/{profile_id}/filter-rinse`, `POST /phone/rinse`, `POST /profiles/{profile_id}/rinse`, `rinse_ml` on each profile, the error `rinse_not_now`, the activity `filter_rinse_set` and migration 0043. Decision 0077.
- Supplies (#169): the iPhone counts paper filters, grinder cleaning tablets and descaler, shared by everyone, with **Used one**, a low level for each and a shopping list. Marking a descaling or a tablet cleaning done can take one. The Pi's idle screen names what is running low. Supplies never stop a brew. New: `GET /supplies`, `PUT /supplies/{item}`, `supplies_low` on `GET /idle`, `uses` on each care task, `use_supply` on `PUT /care/{task}/done`, the error `supply_changed`, the activity `supply_changed` and migration 0042. Decision 0076.
- Weekly report (FR-32, #96): **My report**, under Your coffee on the iPhone and in Gahwaji's skills, sums up the person's last full week, Monday to Sunday: cups, favourite recipe, beans, average rating, caffeine and cost. It needs no AI. Sending it waits for notifications (#66). New: `last_week` on `GET /profiles/{profile_id}/insights`, with `rating` and `rated_cups` in every answer. Decision 0075.
- Blind taste test (FR-22, #102): under My cups on the iPhone, a person picks two of their recipes and Finjan brews them in a hidden order, as Cup A and Cup B. Once both are rated it shows which was which, and keeps the result. Until then no screen, history, rating, log entry or AI has the recipe. New: `GET`, `POST` and `DELETE /phone/blind-test`, `POST /phone/blind-test/brews`, the error `blind_test_not_now`, the activities `blind_test_started` and `blind_test_stopped`, and migration 0041. Decision 0074.
- Starting recipe (FR-21, #94): **Starting recipe** on each bag under Beans suggests a first recipe for it, from the person's best rated cup of similar beans, or else from its origin and roast. They can add it to their recipes or change it first. It needs no AI. New: `roast` on each bag, `PUT /beans/bags/{bag_id}/roast`, `GET /profiles/{profile_id}/first-recipe/{bag_id}`, the activity `bean_bag_roast_set`, and migration 0040. Decision 0073.
- The Pi's screensaver is Celestial Orbit, going round slowly with the clock, the beans left and the next brew. The first touch connects to the machine as before and plays First Roast once; a second tap skips it. Decision 0072.
- Startup animation on the Pi (#225): each time the Pi's browser starts, one of Omar's two five-second clips covers the screen with one of 12 example coffees, in English or Arabic. The screen loads underneath. A tap, a running brew, a lost hub or a clip that can't play ends it at once. Not tried on the Pi yet. Decision 0071.
- When the machine leaves a command unanswered, the hub logs the last message of each kind it sent, with its time, to find out why. Never the status reply, which holds the serial number.
- Offline commands (FR-45, NFR-06, #90): in Gahwaji's chat, "brew my usual", "brew" and a recipe's name, "stop" and "what's next" are answered by the Pi itself, in English and Arabic, with no AI. A brew still shows its card and runs the ready check. When no AI answers, Gahwaji says it is offline and which commands work. Decision 0070.
- What should I brew? (FR-34, #95): a button on the iPhone's home, also in Gahwaji's skills, gives up to three of the person's own recipes for now, with why, from their ratings, the beans in stock and what they usually have around this hour. After their caffeine cut-off it offers only tea and decaf. It needs no AI, and Gahwaji gives the same picks. New: `/profiles/{profile_id}/picks` and the AI tool `suggest_brew`. Decision 0068.
- Send to the Pi (#179): a recipe in the iPhone's list can be sent to the Pi, where it waits 15 minutes for the person who sent it to tap their name, check it and brew it. Sending starts nothing. New: `/phone/sent-recipe`, `/profiles/{profile_id}/sent-recipe` and its `/brews`, and the error codes `recipe_changed` and `sent_recipe_gone`. Decision 0067.
- Dial-in mode (FR-20, #93): **Dial in a bean**, under Beans and in Gahwaji's skills, takes three test cups of the bag in use that differ only in grind, with a rating after each, and saves the best as the bean's recipe on Confirm. It needs no AI. New: `/phone/dial-in`, `/phone/dial-in/brews` and `/phone/dial-in/recipe`, the error code `dial_in_not_now`, and migration 0039. Decision 0066.
- Recipe coach (FR-19, #92): tell Gahwaji a coffee was too sour, bitter, weak or strong, and a card offers one small change to the grind, temperature or ratio, inside the limits and saved only on Confirm. Finjan works out the change, not the AI. **Fix the taste** is a new skill button, cards have `adjusts`, and the AI is told the person's taste scores. Decision 0065.
- Taste scores (#178): after a finished brew the Pi and the iPhone ask how sweet, acidic, bitter and full the cup was, each 1 to 5 or skipped. **My cups** lists a person's own last 10 cups, to change or remove their scores. `PUT /api/v1/brews/{brew_id}/taste`, `GET /api/v1/profiles/{profile_id}/cups`, `PUT /api/v1/phone/brews/{brew_id}/taste`, `GET /api/v1/phone/cups` and migration 0038. Decision 0064.
- On the Pi, **Done** stays on screen under a long result, and the buttons beside a person's name wrap instead of overlapping (#178).
- Pi screensaver (#217): after 2 minutes with no touch the Pi shows a large clock, the next brew and the beans left. The first touch only wakes the screen.
- Bluetooth by itself (#217): the first touch connects to the xBloom Studio, and the link goes 15 minutes after the last brew or touch. The Pi shows where the link stands, with **Disconnect** and **Connect**. `POST /api/v1/machine/connect`, `POST /api/v1/machine/disconnect` and `link` on `GET /api/v1/machine`. The hub lets the link go when it stops. Tested on the simulator only. Decision 0063.
- `GET /api/v1/machine` gives `water_low` again: the queue's status left it out, so it was always `null` (#217).
- `FINJAN_MACHINE=xbloom` runs the hub on the real xBloom Studio over Bluetooth, found by its name in `FINJAN_BLUETOOTH_NAME`; with no name the hub stops with exit code 78. docs/setup.md says how to find the name and make the first brews. Tested over a simulated link only, not on the real machine yet (#162).
- Live brew screen on the Pi and the iPhone (FR-04, #36): while a brew runs, both show its pour, weight, time left and the recipe's **target** temperature, as the machine reports them, from the live stream. When the machine stops reporting, or the screen loses the hub, they say so and show no numbers.
- **Stop the brew**: anyone at the Pi's own touchscreen can stop any running brew (`POST /api/v1/profiles/{profile_id}/brews/{brew_id}/stop`), and a signed-in iPhone stops only its own person's brew (`POST /api/v1/phone/brews/{brew_id}/stop`). The hub sends one stop and never retries it; a stopped brew keeps `stop_reason` `person`, and the log gets `brew_stopped` (#36).
- New error codes `brew_not_running`, `not_your_brew_to_stop` and `brew_not_stopped`, every new word in English and Arabic, and decision 0036 (#36).
- Bean bags (FR-23, FR-25, #51): a **Beans** panel on the iPhone home to add a bag by typing (name and weight, and origin, roast date and price if known), with no internet needed. Each brew the machine starts takes its recipe's dose from the bag in use, whoever brews, so the grams go down with each cup; xPod and tea brews take none. A bag below a level that can be changed (50 g to start) is low, and the Pi's idle screen and the iPhone say so.
- `bean_bags`, `bean_draws` and `bean_stock` (migration 0029), and `GET /api/v1/beans`, `POST /api/v1/beans/bags`, `GET /api/v1/beans/bags/{bag_id}`, `PUT /api/v1/beans/in-use` and `PUT /api/v1/beans/low-level`. Three activity log actions, `bean_bag_added`, `bean_bag_chosen` and `low_beans_level_set`, and two error codes, `bean_bag_not_found` and `bean_bag_invalid`. Every new word is in English and Arabic. Decision 0043 (#51).
- Who is brewing and each place in the queue on every surface (FR-02, #33): each brew request in `GET /api/v1/queue`, `GET /api/v1/queue/{request_id}` and the brew routes now has `who` (`profile`, `name`, `guest`), and a waiting one has `brewing_now`, whose brew has the machine. A guest's brew always shows as Guest.
- The Pi's busy line and the iPhone's home name whose brew is running and each waiting request's place, such as "The machine is brewing for Hakim. Waiting: 1. Brother, 2. Guest.", in English and Arabic; a waiting brew's screen says whose brew is running now. The iPhone's home reads it again every 3 seconds while the app is on screen. Decision 0035 (#33).

- Low-water warning (NFR-23, #39): while the tank's low-water switch reads low, a brew of a recipe that needs more than the about 270 ml left stops before anything reaches the machine, with `low_water_warning` (409) and the water it needs. The person can still go ahead with `brew_on_low_water: true` in the ready check answer; it skips nothing else.
- The Pi touchscreen and the iPhone app show **Not enough water?** with **Brew anyway**, in English and Arabic (#39).
- Each recipe now has `water_ml`, all the water it takes from the tank, and `GET /api/v1/machine` has `water_low` and `water_left_when_low_ml` (#39).
- The simulated xBloom Studio's `tank_reads_low()` and `fill_tank()`: a low tank with water left, on a machine that brews anyway or refuses. Decision 0039 (#39).

- Add a friend's recipe from an xBloom share link or its QR code (FR-14, #45). On the iPhone, **Add from a QR code or link** takes a photo of the code or a pasted link, shows the recipe and whether it is inside the machine's limits, and adds it to **Recipes you made** only when you tap **Add to my recipes**. One outside the limits can be opened in the editor first. A link or code that can't be read says why and adds nothing.
- `POST /api/v1/profiles/{profile_id}/shared-recipes/preview`, `POST /api/v1/profiles/{profile_id}/shared-recipes` and `POST /api/v1/shared-recipes/read-qr` (grey levels in, the code's text out). Five error codes: `share_link_invalid`, `shared_recipe_not_found`, `xbloom_unavailable`, `qr_code_unreadable` and `shared_recipe_unreadable`, and the activity log action `recipe_added_from_link` (#45).
- The hub now depends on zxing-cpp, to read QR codes. Decision 0042 (#45).
- Recipes made in Finjan go to the maker's own xBloom account (FR-13, US-11, #44): a new recipe is added there and a change is written over the same recipe, so it shows in that person's xBloom app. Each profile's sync writes its waiting recipes first, then reads the account, so the recipe is on that profile's brew list in the same run. A save starts that sync at once.
- A write that fails leaves the recipe in Finjan, is logged, is shown on the recipe and is tried again at the next sync (#44).
- `xbloom` on each made recipe (`written`, `waiting`, `failed`, `no_account`, with the recipe's id in the account and the last failure), `written` and `write_failed` on the sync answer and on each sync run, and migration 0027 (#44).
- A line under each of "Recipes you made" on the iPhone saying whether it is in the person's xBloom app, in English and Arabic. Decision 0041 (#44).
- Recipe versions (FR-16, #43): every save of a recipe made in Finjan is kept as a version, with who saved it, from where and when. The iPhone editor's History lists them, newest first, and restores any earlier one, which is saved as the newest after the limits check. No version is ever removed.
- `made_recipe_versions` (migration 0026), `version` on each made recipe, and `GET /api/v1/profiles/{profile_id}/made-recipes/{recipe_id}/versions`, `GET .../versions/{number}` and `POST .../versions/{number}/restore`. A new error code, `recipe_version_not_found`, and a new activity log action, `recipe_version_restored`. Decision 0040 (#43).
- Cup ratings (FR-29, #55): after a finished brew, the Pi touchscreen and the iPhone app show five scores, 1 to 5, and Skip. One tap saves the score for the brew's own profile; a second tap changes it. Skip sends nothing, and the next brew never waits on a rating.
- `PUT /api/v1/brews/{brew_id}/rating` and, over the tailnet, `PUT /api/v1/phone/brews/{brew_id}/rating`, which rates only the phone's own profile's brews. Each writes one `cup_rated` activity log entry. New error codes `brew_not_rateable`, `not_your_brew` and `rating_out_of_range` (#55).
- The rating sort now uses each profile's own ratings: the mean score of its rated cups of each recipe, to one decimal place, shown as `rating` in each recipe list (#46, #55).
- Migration 0020 (the `cup_ratings` table), decision 0034, and the English and Arabic words for the rating panel (#55).
- Pi idle screen (FR-05, NFR-17, #37): "Who's brewing?" now shows a large clock that reads from about a metre, the day, the next scheduled brew and the grams of beans left, above the names. One tap of a name leaves it, so the usual is still three taps away. Until the morning schedule (#65) arrives it says **Nothing scheduled**, and until bean bags (#51) arrive it leaves the beans out.
- `GET /api/v1/idle` (`getIdleScreen`): the next scheduled brew and the beans left, read from two sources in core (`finjan.core.idle`) that #65 and #51 plug in. Every new word is in English and Arabic. Decision 0037 (#37).

- Make and edit recipes in Finjan on the iPhone (FR-13, NFR-01, #42): a "Recipes you made" panel and an editor with every setting, from dose, ratio, grind and grinder speed to each pour's water, temperature, pattern, flow, pause and agitation, and bypass water. Every save runs the limits check, and a failing value is shown next to its field, in English and Arabic.
- `made_recipes` (migration 0019), and `GET`, `POST /api/v1/profiles/{profile_id}/made-recipes` and `GET`, `PUT /api/v1/profiles/{profile_id}/made-recipes/{recipe_id}`. Each recipe belongs to the profile that made it; the guest keeps none. Two activity log actions, `recipe_made` and `recipe_changed` (#42).
- Errors now name the field each problem is in, in `fields`, for a recipe outside the limits and for a request that doesn't match the models. It is left out when no field is named. Decision 0033 (#42).
- Guest mode on the Pi (FR-06, #38): a **Guest** button on **Who's brewing?** opens a short menu of recipes Hakim picked, with no names, history or settings shown. A guest brew passes the ready check, goes to the activity log as the guest's, and counts in nobody's history.
- **Guest menu** on Hakim's own Pi screen: one tap puts one of his brewable recipes on the guest menu or takes it off, up to 6 (#38).
- `GET /api/v1/guest/menu`, and `PUT` and `DELETE /api/v1/profiles/{profile_id}/guest-menu/{recipe_id}` for the owner on the Pi only. `POST /api/v1/profiles/guest/brews` brews a recipe on the guest menu. New error codes `not_on_guest_menu`, `guest_menu_full` and `owner_only` (#38).
- `guest_menu` (migration 0024), and decision 0038 (#38).

- Pi brew flow (FR-49, NFR-17, #32): the Pi touchscreen opens on **Who's brewing?**. A person taps their name, then their usual, then **It's ready**, and the brew, its history and its activity log entry count for them: three taps from the names. Each person sees only their own recipes, with their usual on top, and the screen follows their language.
- `POST /api/v1/profiles/{profile_id}/brews` and `DELETE /api/v1/profiles/{profile_id}/queue/{request_id}`, for the Pi's own touchscreen only; from anywhere else they answer `pi_only` (#32).
- **Make this my usual** on the Pi's recipe screen, and the Pi's ready check override now reads **It's ready**. The Pi goes back to the names after a finished brew and after 90 seconds with no tap. Decision 0032 (#32).

- Recipe sorting per profile (FR-15, #46): `GET /api/v1/recipes` and `GET /api/v1/profiles/{profile_id}/recipes` take `?sort=` (`name`, `favourite`, `rating`, `recent`, `most_used`), worked out in core from that profile's own favourites and brews only. Each listed recipe now has `favourite`, `brews`, `last_brewed_at` and `rating`, and each list has `sort` and `sort_note`.
- Until cup ratings arrive (#55), the rating sort keeps name order and says so in `sort_note`; so do the other sorts when the profile has nothing yet for them (#46).
- Sort buttons on the Pi touchscreen's recipe list, and a "Your recipes" panel with the same buttons in the iPhone app, listing only the phone's own profile's recipes. Each surface keeps its last sort, and every new word is in English and Arabic (#46).
- Decision 0031 (#46).
- Brew my usual from the iPhone (FR-49, #34): the app's home shows the profile's usual with a Brew button. A tap opens the ready check first (FR-03): beans, filter, water and cup, or "Skip the check this once". A queued brew asks again at its turn.
- `POST /api/v1/phone/usual/brews`: brews the usual of the profile the phone is signed in to, so the brew, its history and its log entry are that person's. It takes only the ready check answer and an `Idempotency-Key`, over the tailnet only (#34).
- `usual` on `GET /api/v1/phone`, the new error code `no_usual`, and decision 0030 (#34).

- Arabic and English on every screen (NFR-16, #31): the Pi touchscreen, the Phones page and the iPhone app show each profile's language, and Arabic runs right to left. One tap on the Pi or the iPhone switches it and saves it to the profile.
- `/i18n/strings.js`: one catalog of every word both surfaces show, in English and Arabic. A CI test fails when a word is missing in one language, and when a page shows a word that isn't marked for translation (#31).
- In Arabic the screens show the hub's messages in Arabic by their code; weights, times and numbers keep Western digits in both languages. Decision 0029 (#31).

- Daily backup (FR-50, NFR-11): once a day the hub exports its database as SQL text and a manifest, data only, and pushes one new commit to the private repo `7kim/finjan-backup`. It only ever adds commits: every git command goes through one gate that refuses force, delete, mirror and prune, and a rewritten history is never built on (#48).
- A secret scan before every backup: the secrets file's values and anything shaped like a key or token stop the backup before anything is committed (#48).
- `[backup] deploy_key` in the secrets file. The installer makes it once with `finjan-backup-key` and prints its public half, to add to the backup repo as a deploy key with write access, so it reaches only that repo (#48).
- `backup_runs` (migration 0013), `GET /api/v1/backup`, and a warning on the Pi's log page when the newest backup failed; `finjan-backup` runs one by hand (#48).
- Decision 0027 (#48).
- Restore test (NFR-12, FR-50, #49): once a week the hub clones the backup repo into a temporary folder, restores the newest backup into a temporary database, checks it against its manifest, compares the record counts with the live database, and starts a second hub on it with the simulated machine to check it serves the recipes and the history. `finjan-restore-test` runs it by hand.
- `restore_runs` (migration 0014), `GET /api/v1/backup/restore-test`, and a warning on the Pi's log page when the newest restore test failed (#49).
- The restore never lets the backup's SQL open another database file: `ATTACH` and `VACUUM INTO` are refused while it loads, so a changed backup can't reach the live database, and the run fails as `restore_sql_failed` (#49).
- Decision 0028 (#49).

- Ready check in the hub (FR-03, #28): before any brew a person says the beans, filter, water and cup are in place, or skips the check for that one brew. A brew asked for with no answer doesn't start (`not_ready`). Every answer says who said it; one an AI decided alone is refused (`ready_check_needs_a_person`).
- The ready check override is taken only from a person on the Pi or their iPhone, never through an AI, and is logged with its surface (#28).
- A queued brew asks the ready check again when its turn comes: `ready_check_answer_by` on the request, answered at `POST /api/v1/queue/{request_id}/ready` (FR-02, #28).
- The Pi touchscreen ticks off beans, filter, water and cup before Brew, offers "Skip the check this once", and asks again when a queued brew's turn comes (#28).
- iPhone web app at `/app/` (NFR-18): adds to the Home Screen from Safari, opens full screen, fits every current iPhone with the safe areas, and says whose phone it is with no profile picker (#30).
- Phone sign-in (Q-12, FR-49): a one-time 6-digit code from the new Phones page on the Pi (`/phones`, linked from the touchscreen) signs a phone in to one profile; the phone keeps a secret in an HttpOnly cookie, and the hub keeps only hashes. Phones sign out from the app or from the Pi (#30).
- `GET`, `DELETE /api/v1/phone`, `POST /api/v1/phone/sign-in`, and the Pi-only `POST /api/v1/phones/sign-in-codes`, `GET /api/v1/phones` and `DELETE /api/v1/phones/{phone_id}`; the phone routes answer over the tailnet only (NFR-08, #30).
- Migration 0012 (`phones`, `phone_sign_in_codes`), four activity log actions for phones, five error codes, and decision 0026 (#30).

- Installer stage 2 (FR-47, NFR-08): `sudo ./deploy/pi/install.sh` installs Tailscale, adds the Pi to the tailnet as `finjan` and opens the hub to the tailnet and the home network only, behind its own nftables firewall. `--no-tailscale` leaves it out (#29).
- `[tailscale] auth_key` in the secrets file. The installer asks for it once, on the Pi, and `finjan-tailscale-key` pipes it into `tailscale up`, so it is never on a command line or in a log (#29).
- iPhone setup steps for Tailscale in docs/setup.md, and decision 0023 (#29).
- The installer's dry run uses a mock `tailscale` and loads the firewall in the container (#29).

- Basic Pi touchscreen at `/screen/` (`/` opens it): lists the synced recipes, brews one on a tap of Brew, and shows starting, waiting, brewing, finished, stopped or failed with the machine's reason (#20).
- The touchscreen says when the machine is busy, shows a waiting brew's place and lets it be cancelled, and shows the hub's plain messages for the home screen, a held link and low water (#20).
- `firmware_warning` on the machine status and on each brew in the API: a plain warning when the firmware isn't V12.0D.500, written once in core (NFR-07, #20).
- `make screen` and a CI job: a syntax check and `node --test` for the touchscreen's scripts (#20).
- Hub repo layout with four layers: driver, core, api and mcp (#8).
- Layer check that fails the build if anything but core imports the driver, if api or mcp import anything but core, or if xBloom code leaves the driver (#8).
- Local SQLite database with Alembic migrations and an empty baseline migration (#8).
- `make check`: ruff lint, ruff format check, mypy strict, layer check and pytest with 80% core coverage (#8).
- GitHub Actions CI running every check and a gitleaks secret scan on every push (#8).
- gitleaks secret scan before every commit via pre-commit (#8).
- xbloom-py pinned at 0.8.0 (#8).
- docs/setup.md and the first decision records (#8).
- Typed recipe model and the machine limits check, run on save, on sync import and before sending, whatever the source (#12). The limits are in `src/finjan/core/recipes/limits.toml` and are still to be verified on the machine (#7, Q-01).
- Secrets file (NFR-10): xBloom logins and AI keys load from `~/.config/finjan/secrets.toml`, outside the code folder. The hub refuses a file that is missing, a link, in the code folder, owned by another user or readable by others (#13).
- A bad secrets file stops the hub with one message and exit code 78 (`EX_CONFIG`) instead of a crash loop (#13).
- Secrets print as `[redacted]` everywhere: `Secret` values, and every log line, traceback and stack once the hub has loaded them (#13).
- Layer check: only core may read secrets, so the API and the MCP server can't return them (#13).
- `finjan-secrets-check` command and `docs/secrets.example.toml` (#13).
- Recipe sync (FR-12): the hub signs in with the xBloom login from the secrets file and keeps a local copy of every recipe, every 30 minutes and on demand (#14).
- Each synced recipe goes through the limits check; one that fails is kept, marked as not brewable with the reason (#14).
- A failed sync is logged and leaves the local copies as they were. Brewing reads only the local copy and checks it again before sending (NFR-14, #14).
- xbloom-py now installs with its `cloud` extra, still pinned at 0.8.0 (#14).
- Machine driver interface shared by the real machine and the simulator: connect, disconnect, status, load recipe, start, stop and events (#9).
- xBloom Studio driver that owns the one Bluetooth link, opens it only while something needs the machine and lets it go afterwards (#9).
- Firmware check on every connect: the version is logged, with a warning when it isn't V12.0D.500 (#9).
- A clear "held by another device" error when the xBloom app or another client holds the link (#9).
- Layer check: bleak stays in the driver, and inside the driver only the link module imports xbloom-py's Bluetooth code (#9).
- xbloom-py now also installs with its `ble` extra (bleak, bleak-retry-connector), still pinned at 0.8.0, so the driver can reach the machine over Bluetooth (#9).
- Simulated xBloom Studio behind the driver interface, so hub actions can be tested with no machine: standby, busy, off the standby screen, held by another device and low water (#10).
- The simulator refuses commands with the machine's own refusal codes and ends brews with the machine's own faults (#10).
- Brew events in the driver interface: grinder started and ran, watering started, pour number, weight, time left, finished, stopped, and error with a reason (#10).
- Scriptable simulator scenarios: settable firmware, scripted refusals, faults and actions at a pour, and the whole-bean path where water starts before the grinder runs (#10).
- A simulated link, so the real driver's connect, firmware check and held-link error run against the simulator (#10).
- The xBloom Studio driver loads a recipe and starts it as two separate steps, each returning once the machine has acknowledged it, and stops a running brew (#11).
- Refusals are read bit by bit and every reason is shown: off the standby screen asks to go back to standby (NFR-22), and short of water gives the water the recipe needs (NFR-23) (#11).
- The driver never sends a command twice by itself: a refusal or a missing answer is reported, and an unanswered start keeps no recipe for a second start (NFR-04) (#11).
- Brew events from the machine's own notifications: grinder ran, watering started, pour number with the recipe's target temperature, weight, an estimated time left, finished, stopped and error with the machine's reason (#11).
- Recipes reach the driver in Finjan's field names from #12; a recipe with bypass water is refused until the driver can send it (#11).
- The simulated link carries load, start and stop, and sends the machine's notifications, so the real driver's brew runs end to end against the simulator; the simulator can leave a command unanswered (#11).
- Brew a synced recipe (FR-01): one brew action runs the limits check on the local copy, then the ready check's place (empty until #28), then the standby check, then loads and starts through the driver (#15).
- Brew history: every brew is saved as requested, started, finished, stopped or failed, with the plain message, the machine's reasons and the water needed (#15).
- Off the standby screen asks the person to go back to the machine's home screen; low water shows the machine's refusal with the water needed; a machine problem stops the brew and is never retried (NFR-04, NFR-22, NFR-23) (#15).
- Brewing works with the internet unplugged (NFR-06) (#15).
- Hub API v1 (FR-48, NFR-25): FastAPI under `/api/v1` with typed models for every request and response, and the OpenAPI document kept in `docs/api/openapi.json` (`make openapi` writes it) (#18).
- First endpoints: health, machine status (connected, firmware, busy), list and read recipes, and sync now (#18). Machine status reads the driver's last known state and never connects just to answer.
- `FINJAN_MACHINE=simulator` runs the hub on the simulated xBloom Studio; unset, the hub reports no machine until the real one is configured (#18).
- One error format for every error, with a stable code and a plain message, mapped from core errors: outside the limits, not brewable, not found, not on standby, held connection, low water and sync failed (#18).
- Contract tests check the running API against the OpenAPI document in CI (#18).
- `Hub`: the one set of core actions every surface calls (#18).
- `finjan-hub` command: loads the secrets and turns on log redaction first, then the database, the 30-minute recipe sync and the API on 127.0.0.1:8000 (`FINJAN_HOST`, `FINJAN_PORT`) (#18).
- Layer check: the entry point sits above the four layers, and the web framework stays out of core and the driver (#18).
- One brew at a time (FR-02): every brew request goes through a first-come queue in core, and a request made while the machine is busy waits its turn, in the order received (#17).
- Any surface can read the busy state and the queue, and the person who made a waiting request can cancel it (#17).
- The machine status counts a brew the queue is running as busy, and the queue's errors have stable codes: `brew_request_not_found`, `not_your_brew_request` and `brew_request_not_waiting` (#17).
- After a brew ends with a machine problem, the requests waiting behind it are not started, and each says to check the machine and ask again (NFR-04) (#17).
- Brew endpoints (FR-48): ask for a brew by recipe id, read the queue and the busy state, read or cancel one request, and read brew history with each result and reason (#19).
- Every brew request takes an `Idempotency-Key`; a retry with the same key gets the same request back and never brews twice, also after a hub restart. Keys are kept for 24 hours (#19).
- A brew that fails before the machine starts it answers with a stable code, such as `not_on_standby`, `machine_held` or `low_water`, and nine new codes cover the rest (#19).
- `FINJAN_MACHINE=simulator` now brews on the simulated xBloom Studio (#19).
- Profiles (FR-49): Hakim (owner and admin), his brother and a guest, with beans, the machine and the schedule shared (#26).
- Each profile keeps its own usual, favourites, language (`en` or `ar`, NFR-16), xBloom account link and brew history; the guest keeps nothing (#26).
- Every brew in history now belongs to a profile that exists, and a brew for an unknown profile is refused before it queues (#26).
- Profile endpoints: list and read profiles, set or clear the usual, mark and unmark favourites, set the language, and read one profile's brews, with the codes `profile_not_found` and `profile_keeps_nothing` (#26).
- The brother's xBloom login: his profile names an `[xbloom.brother]` table in the Pi-only secrets file, and only that name is in the database (FR-13, #41).
- Each profile with its own xBloom account syncs its recipes into its own list, side by side; one account's failure is logged and recorded on its own and never stops the other (R-05, #41).
- `GET /api/v1/profiles/{profile_id}/recipes` and `POST /api/v1/profiles/{profile_id}/recipes/sync`, and the `no_xbloom_account` error code (#41).
- `FINJAN_BROTHER_NAME` sets the name the brother's profile shows; it stays "Brother" until set (#41).
- Live brew status (FR-04): `GET /api/v1/live-brew/stream` streams the running brew's pour, weight and time left as server-sent events, and `GET /api/v1/live-brew` gives it once (#35).
- When the machine stops reporting mid-brew, the live status says it is stale and leaves the old numbers out, until the machine reports again (#35).
- The live status carries each pour's temperature as the recipe's target, named as a target, because the machine never reports a measured one (#35).
- The simulated xBloom Studio can fall silent mid-brew and start reporting again, for tests (#35).
- Whole-bean check (NFR-21): for a recipe that grinds, water before the grinder has run stops the brew at the first pour, with one stop that is never sent again. The stop and its reason are saved in history with a plain message; grind 0 brews are never checked (#16).
- Brew history keeps why Finjan stopped a brew (`stop_reason`, migration 0006), and a stop the machine didn't take is saved as failed with the message to stop it at the machine (#16).
- After a whole-bean stop, or a stop the machine didn't take, the requests waiting in the queue are not started (NFR-04) (#16).
- The brew history API shows why Finjan stopped a brew, as `stop_reason` (#16).
- Stage 1 installer (FR-47): `sudo ./deploy/pi/install.sh` on a fresh Raspberry Pi OS installs the hub in `/opt/finjan`, makes the `finjan` and `finjan-screen` users, and starts the hub and the full-screen touchscreen on boot (#21).
- The hub's systemd unit restarts it after a crash and never gives up, but not on exit code 78 from a bad secrets file (NFR-13, #21).
- `finjan-secrets-setup`: asks for the xBloom login on the Pi and writes the secrets file with mode 600, and never replaces one that is there, so running the installer again is safe (NFR-10, #21).
- `make installer` and a CI job: shellcheck, then the installer run four times in a fresh Debian container with a fake login, checking the hub, the units and the secrets file (#21).
- Activity log (FR-51): every core action that changes something writes exactly one entry, with what was done, when, for which profile, from which surface and, where an AI was involved, which AI, and whether it worked or the code it failed with (#27).
- Every request that changes something sends a `Finjan-Surface` header, and a `Finjan-AI` header where an AI was involved; the hub never guesses them, and refuses a change with no surface (`invalid_request`) or a surface and AI that don't fit (`invalid_activity_source`) (#27).
- `GET /api/v1/activity`: the log, newest first, filtered by profile and by surface (#27).
- `/log`: a simple activity log page for Hakim in the Pi's browser, with filters by profile and surface (#27).
- A brew cut short by a hub restart, as after a power cut, is recorded as `interrupted` when the hub starts again, before it serves anything, with a plain message; it is never resumed or retried, and stays in its owner's history (NFR-15, #40).
- The Pi touchscreen shows an interrupted brew as "Interrupted" with the hub's message (#40).

### Changed

- Recipe lists on the Pi and the phone end with the water and a last column that follows the order (#253): how many times, such as 19×, under Most used; the day it was last used under Recent; the rating under every other order. New on recipe lists: `today`, and `last_brewed_on` on each recipe, both in the Pi's own time zone. Decision 0089.
- The water left counts itself (#252): the Pi and the iPhone say **About 3 cups**, **OK** or **Low, fill the tank**, in cups of each person's usual, and nobody types an amount. When the machine's low-water switch goes from low to enough, the tank counts as full, and every brew, rinse and water test takes its water off. `GET /tank` takes a `profile_id` and gives `low`, `left_ml`, `cups` and `cup_ml`, and so does `tank` on `GET /idle`. New: migration 0047. Decision 0087.
- One **Confirm** before a brew (#251), in place of the four ticks, **It's ready** and **Skip the check this once** on the Pi and the iPhone. Tapping a recipe shows its coffee, water and temperatures and what must be in place, and **Confirm** starts the brew. Every recipe in the iPhone's list now has **Brew**. **Confirm** on Gahwaji's brew card starts the brew. A queued brew asks for a new **Confirm** at its turn, and says to take out the cup before it. The hub's ready check is unchanged. Not tried on the Pi or the iPhones yet. Decision 0085.
- The repo is public. Only code whose license allows publishing may be copied in, and `THIRD_PARTY_NOTICES.md` carries xbloom-py's MIT license text (decision 0005).
- README: what Finjan does today, its status (simulator only until the real machine is wired in), and how to try it.

### Removed

- Send to the Pi (#254), from the phone, the Pi and the API: a brew is two taps away on either screen. Old entries in the activity log still show. Decision 0088.
- The buttons to fill the tank, add water or correct the amount, the Pi's Water tank page, and `PUT /tank` (#252).
- The firmware warning on the Pi's screen (#245). The hub still logs the machine's firmware.

### Fixed

- A brew waiting in the queue can be read again on the Pi and the iPhone. The water test's spinner (#243) had squeezed its text into a small turning ring.
- The first tap on the Pi's screen could miss its button, because the page moved up while the connection row changed (#243).
- The daily backup (#48) on a Pi where root made the hub's `~/.local` folder: the installer gives that folder back to the hub, so the backup can write there. Before, every run failed with `PermissionError`.
- The phone's own Back button (or swipe) goes to the previous screen of the phone app, instead of leaving it. On the home screen it still leaves.
- A brew the machine refuses or ignores while it reports a low tank now says the tank needs water, not that the machine didn't answer (#224). A refusal that comes without a reason is named and logged as one. Decision 0069.
- A recipe set in Fahrenheit can brew: its temperatures are rounded to whole °C when it is synced or shared, so 198 °F is 92 °C.
- The firmware warning no longer says to change the machine to V12.0D.500.
- The machine status keeps the firmware from the last connect after the Bluetooth link is let go, drops or can't be opened, so the untested-firmware warning no longer disappears between brews (#132).
- A recipe sync that could read only part of the xBloom account no longer marks the rest as gone or counts as a success. It saves what it read and is recorded as failed with the reason: the shared list failed, a recipe couldn't be read, or a list has 100 recipes or more, because only the first 100 are read (#120).
- Doses are whole grams, in the limits check and in the driver. Half grams passed the check but were rounded on the way to the machine, so 15.5 g and 16.5 g both brewed as 16 g. A recipe already saved or synced with a half-gram dose can't be brewed until its dose is changed (#119).
- A recipe whose pours don't add up to its dose times its ratio is refused by the limits check, naming the ratio its pours really make. Before, a 3 g tea with 240 ml of water passed and brewed with 76 ml. Such a recipe already saved or synced can't be brewed until its water, dose or ratio is changed (#118).
- A Bluetooth drop during a brew is noticed within half a second on the real driver, so the brew is saved as failed with `link_lost` instead of staying `started` for ever. A link that stays up but sends nothing for 15 seconds during a brew counts as dropped too, and a Bluetooth error in the middle of a command is reported as no answer (#117).
- After a restart that cut a brew short, the hub asks the machine whether it is still brewing. While it is, the Pi and the iPhone show the machine as busy and another brew is refused; the old brew is still never resumed (#117).
- Two brews asked for at nearly the same time no longer brew the wrong recipe or lose the running brew: each loaded recipe is started once, the second brew is refused as busy with nothing sent, and the first is followed to its end (#116).
