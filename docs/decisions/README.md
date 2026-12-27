# Decision records

One short file per design decision (NFR-28). Each says what was decided, why, and what follows. A decision that changes later gets a new record that replaces the old one; the old one stays, marked as replaced.

| Id | Decision | Status |
| --- | --- | --- |
| [0001](0001-language-and-tooling.md) | The hub is written in Python 3.12+, with uv, ruff, mypy, pytest and import-linter | Accepted |
| [0002](0002-q11-start-stage-1-fresh.md) | Q-11: start stage 1 fresh | Working default, waiting on Hakim (#3) |
| [0003](0003-xbloom-py-pinned-library.md) | Q-14: build on xbloom-py as a pinned library | Working default, waiting on Hakim (#4) |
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
| [0020](0020-basic-pi-touchscreen.md) | The basic Pi touchscreen is one plain page the hub serves, calling API v1 like any surface | Accepted; layout and URL are working defaults until Q-04 |
| [0021](0021-stage-1-installer.md) | The stage 1 installer is one script, run from a clone on the Pi | Accepted; follows the working default for #6, to check on a real Pi |
| [0022](0022-live-brew-status-stream.md) | The live brew status streams as server-sent events, and goes stale instead of showing old numbers | Accepted; stale time is a working default |
| [0023](0023-installer-tailscale.md) | The installer puts the Pi on the tailnet, and a firewall keeps the hub to the tailnet and the home network | Accepted; follows the working default for #6, to check on a real Pi and an iPhone |
| [0024](0024-ready-check.md) | The ready check runs in the hub at each brew's turn, and only a person on the Pi or their iPhone can skip it | Accepted; time to answer, override surfaces and the Pi's check screens are working defaults |
| [0025](0025-brew-interrupted-by-a-restart.md) | A brew a hub restart cut short is recorded as interrupted on the next start, and never resumed | Accepted; the activity log entry and the not-yet-started case are working defaults |
| [0026](0026-iphone-web-app.md) | The iPhone app is a web app the hub serves at /app/, and each phone signs in once with a code from the Pi | Accepted; the sign-in (Q-12, #25) and tailnet-only rule are working defaults, to check on both iPhones |
| [0027](0027-daily-backup.md) | The hub pushes a data-only export to the backup repo once a day, add-only, with a deploy key made on the Pi | Accepted; export format, times and where the failure shows are working defaults, to check on a real Pi |
| [0028](0028-restore-test.md) | Once a week the hub rebuilds a working hub from the newest backup, on the simulated machine, and checks it against the live database | Accepted; the week, the retry, the two-day age limit and which tables only grow are working defaults, to check on a real Pi |
| [0029](0029-arabic-and-english.md) | Arabic and English on every screen, from one catalog the hub serves, with Arabic right to left | Accepted; the Pi following Hakim's language until #32, the guest's language, Western digits and the hub's messages translated on the screens are working defaults, to check on the Pi and both iPhones |
| [0030](0030-iphone-brew-usual.md) | The iPhone brews its profile's usual through one phone route that takes the profile from the phone's sign-in, after the ready check | Accepted; picking the usual on the Pi, the screens and staying on the app while queued are working defaults, to check on both iPhones |
| [0031](0031-recipe-sorting.md) | Recipe lists sort in core by each profile's own favourites, brews and ratings, and each surface keeps its last sort | Accepted; sort orders, what counts as a brew and where the choice is kept are working defaults |
| [0032](0032-pi-brew-flow.md) | On the Pi, a person taps their name, and their usual brews in three taps | Accepted; the look (Q-04, #24), who is on the names screen, when the Pi goes back to it, the "It's ready" label and picking the usual on the Pi are working defaults, to check on the real Pi |
| [0033](0033-recipes-made-in-finjan.md) | Recipes made in Finjan are kept per profile, checked against the limits on every save, and a failure names its field | Accepted; what can be edited, brewing them, names and the starting values are working defaults, to check on both iPhones |
| [0034](0034-cup-ratings.md) | A cup is rated from 1 to 5 in one tap after a finished brew, for the brew's own profile, and a skip sends nothing | Accepted; the 1 to 5 scale, which brews ask, the mean per recipe and changing a score are working defaults |
| [0037](0037-pi-idle-screen.md) | "Who's brewing?" is the Pi's idle screen, with the clock, the next brew and the beans left | Accepted; the clock's size and 24-hour form, the next brew's wording and the beans area left out until #51 are working defaults, to check on the real Pi |
| [0038](0038-pi-guest-mode.md) | Guest mode on the Pi is a Guest button with a short menu Hakim picks, and guest brews count in nobody's history | Accepted; keeping guest mode, whose history counts guest brews (Q-03, #23), the menu's size and picking it on the Pi are working defaults, to check on the real Pi |
| [0039](0039-low-water-warning.md) | The hub warns before a brew that needs more water than a low tank has left, and the person can brew it anyway | Accepted; the 270 ml figure, the "more than" rule, where the warning sits and the simulator's low tank are working defaults, to check on the real xBloom Studio |
| [0040](0040-recipe-versions.md) | Every save of a recipe made in Finjan is kept as a version, and a restore saves an earlier one as the newest, after the limits check | Accepted; which recipes have versions, keeping every version, what "who" means, checking a restore against today's limits, the first version of older recipes and where History shows are working defaults, to check on both iPhones |
| [0041](0041-write-made-recipes-to-xbloom.md) | Recipes made in Finjan are written to the maker's own xBloom account by that profile's sync, and a failed write waits for the next one | Accepted; when it is written, Finjan's save winning, a recipe deleted in the xBloom app and the iPhone's status line are working defaults, to check on both iPhones and in both xBloom apps |
| [0042](0042-recipes-from-share-links.md) | A friend's recipe comes from its xBloom share link or a photo of its QR code, is shown first, and is added as a recipe made in Finjan only on a tap, after the limits check | Accepted; reading the link again on save, keeping no link with the recipe, the photo's size and the QR library are working defaults, to check with a real share link and QR code on both iPhones |
