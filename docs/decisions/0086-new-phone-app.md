# 0086: The new screens are built with TypeScript, React, Tailwind and shadcn/ui, and the built files are committed

- Status: Accepted. To check on an iPhone: the status bar, the safe areas and the back swipe.
- Date: 1 Jan 2027
- Ticket: #255. For the new screens it replaces the "no framework, no build step" rule of decisions 0020, 0026 and 0029. Today's screens keep that rule until they are removed. Sign-in, the safe areas and the one catalog stay as those records say.

## Decision

- **The hub serves the new app at `/next/`**, beside today's at `/app/`. The sign-in cookie covers both.
- **The source is in `web/`; the built files are in `src/finjan/api/phone_app/` and are committed.** The Pi has no Node, and this way its installer doesn't change. CI builds again and fails if a byte differs. The file names never change, so a rebuild shows as a change to the same files.
- **The browser checks every file each time the app opens** (`Cache-Control: no-cache`), so a phone never runs half of an old version. There is no service worker.
- **The words stay in `src/finjan/api/i18n/`.** The built app loads `/i18n/strings.js` from the hub, as today's screens do, so a changed word needs no build. That file is now checked for updates too. The type check refuses a key that isn't in the catalog.
- **API types come from `docs/api/openapi.json`.** CI fails if they are out of date, or if the app no longer fits them. They also ask for the `Finjan-Surface` header on each change.
- **One set of colours, `web/src/theme.css`**: Porcelain in light, Ember in dark. It uses Tailwind's `dark` variant, which follows the device. The Pi can import the same file and redefine that one variant.
- **The address says where you are**: `#recipes` is a tab and `#machine/settings` is a page in one. Tabs and pages are plain links, so the browser's history gives the back gesture. A page's Back button does the same, but never leaves the app. No router or state library: 40 lines do it.
- **Back on the screen, the app asks again whose phone it is**, so one signed out on the Pi shows sign-in. A failed read signs nobody out.
- **A call waits 10 seconds.** One that takes longer, such as a brew or a chat answer, sets its own limit with `waitUpTo`.
- **Settings has only the language and signing out** for now. #263 adds the rest.
- **The status bar is `default`, not `black-translucent`** as in 0026. That one always writes the clock in white, which can't be read on Porcelain.

## Dependencies

- **In the app:** React, Base UI and class-variance-authority with `cn` (what shadcn's parts are made of), openapi-fetch (typed calls), and the four fonts, all under the SIL Open Font License.
- **shadcn/ui parts:** button and input. The icons are the design's own.
- **Only to build and test:** Vite, TypeScript 7, Tailwind, oxlint, Vitest with Testing Library and jsdom, and Playwright. openapi-typescript needs TypeScript 5, so it has its own copy in `web/codegen`.
- Every version is exact, and `package-lock.json` pins the rest.

## Tests

- `web/tests/`: the app on a made-up hub, and the contrast of every colour pair in both themes.
- `web/tests/browser/`: sign-in, each tab in both themes and languages at 320, 390 and 440 px, with no error, no sideways scrolling, no control under 48 px and nothing loaded from elsewhere; the back gesture and the Back button; one sign-in for both apps; and Tailscale off. It uses a hub with a simulated machine and made-up data.
- `tests/test_phone_app.py`: how the hub serves it. `tests/i18n/`: its words. The installer's dry run: the built files arrive and Node doesn't.
