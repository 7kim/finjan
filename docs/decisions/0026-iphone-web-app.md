# 0026: The iPhone app is a web app the hub serves at /app/, and each phone signs in once with a code from the Pi

- Status: Accepted; Hakim confirmed the one-time code sign-in in #25 on 29 Dec 2026. The tailnet-only rule is a working default for Hakim to confirm. To check on both real iPhones.
- Date: 27 Dec 2026
- Ticket: #30. Spec: NFR-18, FR-49, NFR-08, Q-12

## Decision

- **A web app, no native app (NFR-18).** The hub serves it at `/app/`: `index.html`, `app.css`, two ES module scripts, a web app manifest and three icons in `src/finjan/api/iphone_app/`. No framework, no build step and nothing from the internet, like the Pi screen (decision 0020). It calls only API v1, at the address it was opened from, and sends `Finjan-Surface: iphone` with every change (decision 0018). It stays out of the OpenAPI document.
- **Full screen from the Home Screen.** Safari's **Share > Add to Home Screen** picks up `apple-mobile-web-app-capable`, the title "Finjan", the 180 px `apple-touch-icon` and the manifest (`display: standalone`, `start_url` and `scope` `/app/`). Opened from the icon, it has no Safari bars. The status bar is `black-translucent`, so the page runs to the top edge.
- **Fits current iPhones.** `viewport-fit=cover`, with the four `env(safe-area-inset-*)` paddings, keeps it clear of the notch, the Dynamic Island and the Home indicator. The page is one fluid column up to 480 px, so it fits 320 px (an SE in zoomed view) to 440 px (a Pro Max). Controls are at least 48 px tall, above Apple's 44 pt, and every colour pair meets 4.5:1. Zoom is left on.
- **Who is on each phone (Q-12): a one-time sign-in per phone**, the spec's suggestion in #25.
  - On the Pi, the new **Phones** page (`/phones`, linked from the touchscreen's top bar) has a "Sign in Hakim's phone" and a "Sign in Brother's phone" button. A tap shows a 6-digit code, once, large.
  - The app, opened from the Home Screen, asks for the code the first time. The number pad opens for it.
  - The hub then gives the phone a long random secret, kept in an HttpOnly cookie, `finjan_phone`, and keeps only its SHA-256. `GET /api/v1/phone` answers with the phone and its profile, so the app opens on "Hello, Hakim" and never shows a profile picker.
  - A code works once, for 10 minutes, and stops working after 5 wrong tries. Making a new code ends any code still open, so there is only ever one code to guess. The database keeps only hashes of codes too. A 6-digit code can be worked out from its hash, so the daily backup (#48) leaves the codes out and holds nothing that signs a phone in (#142).
  - The guest has no phone of its own (`profile_keeps_nothing`): guest mode is on the Pi (Q-03, #23).
  - The cookie lasts 400 days, the longest a browser keeps one, and each time the app opens the hub sets it again, so a phone in daily use stays signed in.
- **Signing out and replacing a phone** (asked by #25):
  - From the phone: "Sign out of this phone", then a second tap to confirm. The secret stops working at once.
  - From the Pi: the Phones page lists every signed-in phone, with when it signed in and was last opened, and a "Sign out" button. Use it for a lost, sold or replaced phone.
  - Replacing a phone: sign the new one in with a new code, then sign the old one out on the Pi. A profile may have more than one phone at a time (an iPhone and an iPad, say), so signing in a new one doesn't sign out the old one by itself.
  - A phone signed out either way is asked for a new code the next time it opens.
- **Only the Pi makes codes and signs phones out.** `POST /api/v1/phones/sign-in-codes`, `GET /api/v1/phones`, `DELETE /api/v1/phones/{phone_id}` and the Phones page answer only requests from the Pi itself (a loopback address): the touchscreen's browser, or a command on the Pi. Anything else gets `pi_only` (403). The rule is in core (`finjan.core.phones.network`); the API passes the address the server saw.
- **The phone routes answer over the tailnet only (NFR-08, #30's last criterion).** `POST /api/v1/phone/sign-in`, `GET` and `DELETE /api/v1/phone` answer only requests from a tailnet address (`100.64.0.0/10` or `fd7a:115c:a1e0::/48`) or from the Pi itself, for trying the app on the hub's own machine. A phone on the home Wi-Fi with Tailscale off gets `not_over_tailscale` (403), and the app tells the person to turn Tailscale on.
- **Every change is logged** (decision 0018), with four new actions: `phone_code_made` (Pi), `phone_signed_in` (iPhone; a wrong code is logged as failed for the profile whose code was open, so a guess shows), `phone_signed_out` (iPhone) and `phone_removed` (Pi). `detail` names the phone, as `phone 3`. Asking whose phone it is writes nothing.
- **Migration 0012** adds `phones` and `phone_sign_in_codes`, each with a `profile` foreign key to `profiles.id` (decision 0017).
- **New error codes:** `phone_not_signed_in` (401), `sign_in_code_wrong` (403), `phone_not_found` (404), `pi_only` (403) and `not_over_tailscale` (403).

## Working defaults (spec gaps and open decisions)

- **Q-12 (#25, open).** Taken: a one-time sign-in per phone, with a code from the Pi, as the spec suggests. If Hakim picks another way, only the sign-in screen and `/phone/sign-in` change: the app already asks `GET /phone` who it is.
- **Tailnet only for the phone routes.** #30 and NFR-08 say the iPhone reaches the hub over Tailscale only, so that is enforced in the hub. #29's firewall also lets the home network in, for the touchscreen and for when the internet is down. A phone with Tailscale on still reaches the Pi over the tailnet at home. If Hakim wants phones on the home Wi-Fi without Tailscale too, it is one line in `require_phone_network`.
- **Plain HTTP on the tailnet.** Add to Home Screen and full-screen launch work over HTTP, so this ticket doesn't need `tailscale serve` (decision 0023 left that choice here). Traffic on the tailnet is already encrypted by WireGuard. The cookie is marked `Secure` whenever the app is reached over HTTPS. A service worker (offline pages) needs HTTPS and is left out; nothing in stage 2 needs one.
- **Which brews are whose.** This ticket makes the phone know its profile. `POST /brews` still acts as `hakim` (decisions 0016 and 0017). #34 (brew my usual from the iPhone) makes the iPhone's brews its own profile's, from the same cookie.
- **The app's home screen** greets the person, shows whether the machine is ready, and holds "Sign out of this phone". Brewing from it is #34, the live brew screen #36, Arabic #31 and the designed screens #24.
- **Portrait first**, English only until #31, the same dark brown and amber as the Pi screen until #24.

## Why

- A code from the Pi proves the person is at home with the machine, needs no password or account, and is typed once. Nobody picks a profile on their own phone (FR-49).
- Keeping only hashes means the database, its backups and its logs hold nothing that signs a phone in.
- An HttpOnly cookie keeps the secret out of the page's scripts, and the browser sends it with every call to the hub without the app handling it. A Home Screen web app keeps its own cookies, apart from Safari's, so the sign-in happens inside the app, the first time it opens from the Home Screen.
- Letting only the Pi make codes means a device on the tailnet can't sign itself in as Hakim.

## Tests

- `tests/test_phones.py`: codes (six digits, ten minutes, once, a new code ends the old, five wrong tries, no guest); only hashes stored; the secret finds its phone and marks it seen; signing out from the phone and from the Pi; where requests may come from; every phone action's log entry; the cookie (HttpOnly, SameSite, 400 days, renewed, cleared); the Phones page (Pi only, a code shown once and never cached, sign out, touch only, linked from the touchscreen); the tables and migration 0012 up from 0009 and back down.
- `tests/test_iphone_app.py`: the hub serves every file with the right type (the manifest as `application/manifest+json`); the Home Screen meta tags, manifest and icons; safe areas and widths; calls only `/api/v1`; nothing from the internet; the number pad; no profile picker; touch targets and contrast.
- `tests/iphone_app/logic.test.mjs` and `tests/iphone_app/app.test.mjs`, run by `node --test` in CI and by `make check`: a signed-in phone opens on its profile; a new phone signs in with the code; a short or wrong code; signing out takes two taps; no Tailscale; an unreachable hub and Try again.
- `tests/test_api_contract.py`: every new route and error status against the running API, with `X-Forwarded-For` standing in for a phone on the tailnet or the home network.
- All values are fake. Nothing reaches xBloom, Tailscale or a machine; the hub runs on the simulated xBloom Studio.

## What follows

- **For Hakim, on both iPhones** (docs/setup.md): with Tailscale on, open `http://finjan.<tailnet>.ts.net:8000/app/` in Safari, **Share > Add to Home Screen**, open Finjan from the icon and check it fills the screen with no Safari bars; on the Pi, tap **Phones**, then your name, and type the code; check the app says "Hello, Hakim" (and the brother's says his name). Then turn Tailscale off and check the app says to turn it on.
- #25 is answered by this default unless Hakim picks another way.
- #34 uses the phone's profile for its brews, and #36 adds the live brew screen to this app.
- Migration 0012 revises 0009. If another ticket's migration (0010 or 0011) merges first, this one's `down_revision` moves to it.
