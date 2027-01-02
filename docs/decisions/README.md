# Decision records

One short file per design decision (NFR-28). Each says what was decided, why, and what follows. A decision that changes later gets a new record that replaces the old one; the old one stays, marked as replaced.

| Id | Decision | Status |
| --- | --- | --- |
| [0001](0001-language-and-tooling.md) | The hub is written in Python 3.12+, with uv, ruff, mypy, pytest and import-linter | Accepted |
| [0002](0002-q11-start-stage-1-fresh.md) | Q-11: start stage 1 fresh | Accepted; Hakim confirmed it (#3) |
| [0003](0003-xbloom-py-pinned-library.md) | Q-14: build on xbloom-py as a pinned library | Accepted; Hakim confirmed it (#4) |
| [0004](0004-local-database-sqlite.md) | The local database is SQLite with Alembic migrations | Accepted |
| [0005](0005-reused-code-notes.md) | Copied code carries a one-line note of where it came from | Accepted |
| [0006](0006-recipe-limits-check.md) | One limits check, with the limits in a config file | Accepted; limits wait on #7 |
| [0007](0007-secrets-file.md) | Secrets live in one TOML file on the Pi that only the hub's user can read | Accepted |
| [0008](0008-machine-driver-link.md) | The driver opens the Bluetooth link only when needed and reads a held link from the connect error | Accepted, to check on the machine |
| [0009](0009-simulated-studio.md) | A simulated xBloom Studio stands in for the machine behind the driver interface | Accepted, to check against the machine |
| [0010](0010-recipe-sync.md) | Recipe sync keeps a local copy of every recipe, every 30 minutes and on demand | Accepted; interval is a working default |
| [0011](0011-brew-commands.md) | Load and start are separate steps, each sent once and acknowledged; brew events come from the machine's own notifications | Accepted, to check on the machine |
| [0012](0012-brew-action.md) | One brew action checks, loads, starts and saves every brew to history | Accepted; standby check to confirm on the machine |
| [0013](0013-hub-api-v1.md) | Hub API v1 is FastAPI under /api/v1, with one error format and the OpenAPI document in the repo | Accepted; port and entry point are working defaults |
| [0014](0014-one-brew-queue.md) | One brew at a time, from a first-come queue in core | Accepted; queue defaults to confirm |
| [0015](0015-whole-bean-check.md) | The hub stops a brew at the first pour when water starts before the grinder has run | Accepted; notifications to check on the machine |
| [0016](0016-brew-queue-history-api.md) | Brew, queue and history endpoints, with idempotency keys kept in the database | Accepted; key lifetime and 202 answer are working defaults |
| [0017](0017-profiles.md) | Three profiles in core, each keeping its own data, with shared beans, machine and schedule | Accepted; guest rules (Q-03) and default language are working defaults |
| [0018](0018-activity-log.md) | Every core action writes one activity log entry; the surface and the AI come in headers with every change | Accepted; the surface and AI rules and the log page are working defaults |
| [0019](0019-brother-xbloom-login.md) | The brother's xBloom login is linked to his profile, and each profile's account syncs on its own | Accepted; login name, placeholder name and missing-login rule are working defaults |
| [0020](0020-basic-pi-touchscreen.md) | The basic Pi touchscreen is one plain page the hub serves, calling API v1 like any surface | Accepted; layout confirmed by Hakim (#24); polling and URL are working defaults |
| [0021](0021-stage-1-installer.md) | The stage 1 installer is one script, run from a clone on the Pi | Accepted; split confirmed by Hakim (#6), to check on a real Pi |
| [0022](0022-live-brew-status-stream.md) | The live brew status streams as server-sent events, and goes stale instead of showing old numbers | Accepted; stale time is a working default |
| [0023](0023-installer-tailscale.md) | The installer puts the Pi on the tailnet, and a firewall keeps the hub to the tailnet and the home network | Accepted; split confirmed by Hakim (#6), to check on a real Pi and an iPhone |
| [0024](0024-ready-check.md) | The ready check runs in the hub at each brew's turn, and only a person on the Pi or their iPhone can skip it | Accepted; time to answer, override surfaces and the Pi's check screens are working defaults |
| [0025](0025-brew-interrupted-by-a-restart.md) | A brew a hub restart cut short is recorded as interrupted on the next start, and never resumed | Accepted; the activity log entry and the not-yet-started case are working defaults |
| [0026](0026-iphone-web-app.md) | The iPhone app is a web app the hub serves at /app/, and each phone signs in once with a code from the Pi | Accepted; sign-in confirmed by Hakim (#25); tailnet-only rule is a working default, to check on both iPhones |
| [0027](0027-daily-backup.md) | The hub pushes a data-only export to the backup repo once a day, add-only, with a deploy key made on the Pi | Accepted; export format, times and where the failure shows are working defaults, to check on a real Pi |
| [0028](0028-restore-test.md) | Once a week the hub rebuilds a working hub from the newest backup, on the simulated machine, and checks it against the live database | Accepted; the week, the retry, the two-day age limit and which tables only grow are working defaults, to check on a real Pi |
| [0029](0029-arabic-and-english.md) | Arabic and English on every screen, from one catalog the hub serves, with Arabic right to left | Accepted; the Pi following Hakim's language until #32, the guest's language, Western digits and the hub's messages translated on the screens are working defaults, to check on the Pi and both iPhones |
| [0030](0030-iphone-brew-usual.md) | The iPhone brews its profile's usual through one phone route that takes the profile from the phone's sign-in, after the ready check | Accepted; picking the usual on the Pi, the screens and staying on the app while queued are working defaults, to check on both iPhones |
| [0031](0031-recipe-sorting.md) | Recipe lists sort in core by each profile's own favourites, brews and ratings, and each surface keeps its last sort | Accepted; sort orders, what counts as a brew and where the choice is kept are working defaults |
| [0032](0032-pi-brew-flow.md) | On the Pi, a person taps their name, and their usual brews in three taps | Accepted; the look confirmed by Hakim (#24); who is on the names screen, when the Pi goes back to it, the "It's ready" label and picking the usual on the Pi are working defaults, to check on the real Pi |
| [0033](0033-recipes-made-in-finjan.md) | Recipes made in Finjan are kept per profile, checked against the limits on every save, and a failure names its field | Accepted; what can be edited, brewing them, names and the starting values are working defaults, to check on both iPhones |
| [0034](0034-cup-ratings.md) | A cup is rated from 1 to 5 in one tap after a finished brew, for the brew's own profile, and a skip sends nothing | Accepted; the 1 to 5 scale, which brews ask, the mean per recipe and changing a score are working defaults |
| [0035](0035-queue-names-on-every-surface.md) | Every queued request says who it is for, and the Pi and the iPhone show who is brewing and each place | Accepted; the wording, who sees whose name, the guest's name and the iPhone's re-read are working defaults, to check on the Pi and both iPhones |
| [0037](0037-pi-idle-screen.md) | "Who's brewing?" is the Pi's idle screen, with the clock, the next brew and the beans left | Accepted; the clock's size and 24-hour form, the next brew's wording and the beans area left out until #51 are working defaults, to check on the real Pi |
| [0036](0036-live-brew-screen.md) | One live brew panel on the Pi and the iPhone; anyone at the Pi can stop a brew, a phone only its own | Accepted; where the panel shows, who sees whose brew, Stop and the target's units are working defaults, to check on the real Pi, both iPhones and the machine |
| [0038](0038-pi-guest-mode.md) | Guest mode on the Pi is a Guest button with a short menu Hakim picks, and guest brews count in nobody's history | Accepted; keeping guest mode and nobody's history confirmed by Hakim (#23); the menu's size and picking it on the Pi are working defaults, to check on the real Pi |
| [0039](0039-low-water-warning.md) | The hub warns before a brew that needs more water than a low tank has left, and the person can brew it anyway | Accepted; the 270 ml figure, the "more than" rule, where the warning sits and the simulator's low tank are working defaults, to check on the real xBloom Studio |
| [0040](0040-recipe-versions.md) | Every save of a recipe made in Finjan is kept as a version, and a restore saves an earlier one as the newest, after the limits check | Accepted; which recipes have versions, keeping every version, what "who" means, checking a restore against today's limits, the first version of older recipes and where History shows are working defaults, to check on both iPhones |
| [0041](0041-write-made-recipes-to-xbloom.md) | Recipes made in Finjan are written to the maker's own xBloom account by that profile's sync, and a failed write waits for the next one | Accepted; when it is written, Finjan's save winning, a recipe deleted in the xBloom app and the iPhone's status line are working defaults, to check on both iPhones and in both xBloom apps |
| [0042](0042-recipes-from-share-links.md) | A friend's recipe comes from its xBloom share link or a photo of its QR code, is shown first, and is added as a recipe made in Finjan only on a tap, after the limits check | Accepted; reading the link again on save, keeping no link with the recipe, the photo's size and the QR library are working defaults, to check with a real share link and QR code on both iPhones |
| [0043](0043-bean-bags.md) | Bean bags are typed in, shared, and each started brew takes its dose from the bag in use | Accepted; the bag in use, when a dose is taken, the drinks that take none, the 50 g low level, the required fields and the price's currency are working defaults |
| [0044](0044-q06-one-ai-for-the-hub.md) | Q-06: one AI key or sign-in for the whole hub, shared by every profile | Accepted |
| [0045](0045-q09-ai-switcher-order.md) | Q-09: the AI switcher tries Gemini, then OpenAI, then Claude | Accepted |
| [0046](0046-bean-resting.md) | Bags list oldest roast first, and the oldest that has finished resting is offered first | Accepted; the range, offering a bag past its range and the Pi's Change beans button are working defaults |
| [0047](0047-water-notes.md) | A brew is noted with the water in use, from a short list the household edits | Accepted; one water in use, noting it at the start and how past brews keep their water are working defaults |
| [0048](0048-insights.md) | Each person sees their own cups by recipe and by bean, counted from the brews themselves | Accepted; what "type" means, the rolling periods and what counts as a cup are working defaults |
| [0049](0049-caffeine-and-cost.md) | A cup's caffeine and cost are estimated from its dose and its bag's price | Accepted; 9 mg per gram, no estimate for tea and not showing guests the cost are working defaults |
| [0050](0050-care-reminders.md) | Care reminders are worked out from brew history and a last done date | Accepted; the defaults are proposals until #5, and overdue after a week and a 3 day snooze are working defaults |
| [0051](0051-tank-water.md) | The water left in the tank is an estimate, from what a person filled and what each brew planned | Superseded by 0087 |
| [0052](0052-one-time-changes.md) | One cup can change the dose and ratio, and the hub scales every pour | Accepted; the taste of a scaled cup is still to be tried on the machine |
| [0053](0053-decaf-after-the-cut-off.md) | After a person's caffeine cut-off, Finjan suggests decaf and never stops a brew | Accepted; the 5:00 end of the evening and 3% for decaf are working defaults |
| [0054](0054-bring-your-own-ai.md) | One AI key for the hub, Gemini by default or Claude, tested when saved and used through one interface | Accepted; no working key has been tried yet |
| [0055](0055-gahwaji-chat.md) | Gahwaji answers from one person's own data, can't act, and the hub keeps no chat | Accepted; not tried with a real AI yet |
| [0056](0056-ai-tools.md) | One set of AI tools in core, each calling its button's hub action, with who and the ready check never the AI's to give | Accepted; the schedule tool waits for #65 |
| [0057](0057-action-cards.md) | What Gahwaji would do is a card kept on the hub, and only a person's Confirm does it, with Undo for saves | Accepted; not tried with a real AI yet |
| [0058](0058-skill-buttons.md) | Gahwaji's 8 skills are buttons that open a sentence with blanks, sent as an ordinary question | Accepted; Dial in a bean, Schedule and My report wait for their tickets |
| [0059](0059-fix-a-problem.md) | Gahwaji explains a failed brew from its own record, the machine's reasons and the log around it | Accepted; not tried with a real AI yet |
| [0060](0060-recipe-from-taste.md) | A taste description gives an ordinary save card, and Gahwaji is told the limits the check uses | Accepted; not tried with a real AI yet |
| [0061](0061-taste-memory.md) | Taste notes belong to one person, are saved only by a confirmed card, and only that person sees or deletes them | Accepted; not tried with a real AI yet |
| [0062](0062-save-it-and-brew-it.md) | One card saves a recipe, writes it to xBloom, asks the ready check and brews, stopping at the first failure | Accepted; not tried with a real AI, account or machine yet |
| [0063](0063-screensaver-and-kept-link.md) | A touch wakes the Pi and opens the Bluetooth link, which goes after 15 quiet minutes | Accepted; not tried on the real xBloom Studio yet |
| [0064](0064-taste-scores.md) | A cup's sweetness, acidity, bitterness and body are scored 1 to 5, and only what was tapped is kept | Accepted; the Pi's real 5-inch screen is still to check |
| [0065](0065-recipe-coach.md) | A taste complaint gets one small change, and Finjan makes it, not the AI | Accepted; not tried with a real AI yet |
| [0066](0066-dial-in-mode.md) | A bean is dialled in with three cups that differ only in grind, planned by Finjan from each rating | Accepted; not tried with real beans yet |
| [0067](0067-send-to-the-pi.md) | A recipe sent from the iPhone waits 15 minutes on the Pi for its own person, and only the Pi brews it | Superseded by 0088 |
| [0068](0068-what-should-i-brew.md) | "What should I brew?" is answered by the hub, from ratings, beans, the hour and the caffeine cut-off, with no AI | Accepted; the weights are to be tuned with real ratings |
| [0069](0069-low-water-not-taken.md) | A recipe the machine doesn't take while its tank reads low is a water problem, not a missing answer | Accepted; to be confirmed on the real machine |
| [0070](0070-offline-commands.md) | The Pi answers a few fixed chat commands itself, always, so they work with no AI | Accepted |
| [0071](0071-startup-animation.md) | A five-second animation covers the Pi's screen once each time it starts | Accepted |
| [0072](0072-orbit-screensaver.md) | Celestial Orbit is the screensaver, and the first touch plays First Roast | Accepted |
| [0073](0073-starting-recipe.md) | A new bag's starting recipe comes from a liked cup of similar beans, or from a small table | Accepted |
| [0074](0074-blind-taste-test.md) | A blind test's cups are saved under stand-ins until both are rated | Accepted |
| [0075](0075-weekly-report.md) | The weekly report is the last full week, counted when it is opened | Accepted |
| [0076](0076-supplies.md) | Supplies are counted by people, and only shown | Accepted |
| [0077](0077-filter-rinse.md) | A filter rinse is its own short brew, and the coffee is another | Accepted |
| [0078](0078-brew-graphs.md) | A brew's graph keeps only what the machine reported, on the Pi, for 90 days | Accepted |
| [0079](0079-iced-recipes.md) | An iced cup is the same recipe with ice in place of some of the water | Accepted |
| [0080](0080-mcp-server.md) | Claude and Codex get the AI tools over MCP, with a preview and a separate confirm | Accepted |
| [0081](0081-easy-water-test.md) | The water test is one tap and one question, and water shows in ml | Accepted |
| [0082](0082-brewing-ring.md) | A brew shows as a ring that fills with water, and no firmware warning | Accepted |
| [0083](0083-connect-claude.md) | Each person connects Claude on a computer from their own phone, with one line to type | Accepted |
| [0084](0084-screensaver-modes.md) | The screensaver names a coffee, in one of three modes, with the clock on the machine | Accepted |
| [0085](0085-one-confirm.md) | One Confirm before a brew says that everything is in place | Accepted |
| [0086](0086-new-phone-app.md) | The new screens are built with TypeScript, React, Tailwind and shadcn/ui, and the built files are committed | Accepted; to check on an iPhone |
| [0087](0087-water-counts-itself.md) | The water left counts itself, from the machine's low-water switch | Accepted; to measure on the machine |
| [0088](0088-no-send-to-the-pi.md) | Sending a recipe to the Pi is removed | Accepted |
| [0089](0089-recipe-list-last-column.md) | The last column of a recipe list follows the order, and the hub names the day | Accepted |
| [0090](0090-phone-settings-page.md) | The new phone app has one Settings page, and the owner's phone can change the guest menu | Accepted |
| [0091](0091-brew-a-cup-in-the-new-app.md) | Brewing in the new phone app: two taps, one key for each brew, and a phone cancels its own | Accepted |
| [0092](0092-recipes-tab.md) | The Recipes tab in the new phone app: a recipe's own page confirms, and the queue says what was changed | Accepted |
| [0093](0093-make-recipes-in-the-new-app.md) | Making recipes in the new phone app: four numbers first, and every setting behind them | Accepted |
| [0094](0094-gahwaji-in-the-new-app.md) | Gahwaji in the new phone app: the chat kept above the tabs, and a brew card that leads to the live brew | Accepted |
