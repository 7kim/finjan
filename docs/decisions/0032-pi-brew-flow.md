# 0032: On the Pi, a person taps their name, and their usual brews in three taps

- Status: Accepted; Hakim confirmed the screens' look in #24 on 29 Dec 2026. Who is on the names screen, when the Pi goes back to it, the "It's ready" label and picking the usual on the Pi are working defaults for Hakim to confirm. To check on the real Pi. The ticks and **It's ready** are replaced by one Confirm in [0085](0085-one-confirm.md).
- Date: 27 Dec 2026
- Ticket: #32. Spec: FR-49, FR-03, NFR-17 (the 3-tap rule, proposed), NFR-19, NFR-02
- Source: the Finjan product spec (version 2, approved 27 Dec 2026), issues #32, #24, #28 and #31, and decision records 0017, 0018, 0020, 0024 and 0029.

## Decision

- **The Pi opens on "Who's brewing?"** with one large button per person, in the hub's order: Hakim, then his brother. A tap of a name is the first tap of the flow (FR-49). Each person's screen then says hello by name, with **Not you?** to go back.
- **The usual is on top.** A person's screen shows **Your usual** as one large card above their own recipes. A tap opens the recipe screen with the ready check (decision 0024): the four ticks for beans, filter, water and cup, **Brew** once all four are ticked, and **It's ready**, the override for this one brew. So brewing the usual is three taps from "Who's brewing?": the name, the usual and **It's ready** (NFR-17, proposed). Ticking the four and tapping Brew is the other way, and takes six.
- **Each person's own recipes.** A person's screen lists only their own synced recipes (`GET /profiles/{id}/recipes`, #41), and **Sync recipes** syncs their own xBloom account. The brother sees the hub's message until his login is added.
- **The cup counts for whoever tapped.** Two new routes, only for the Pi's own touchscreen:
  - `POST /api/v1/profiles/{profile_id}/brews` (`startBrewForProfile`) is `POST /brews` for that profile: the same body, `Idempotency-Key`, queue and ready check, and the brew, its history and its one activity log entry belong to the profile. The recipe must be one of the profile's own.
  - `DELETE /api/v1/profiles/{profile_id}/queue/{request_id}` (`cancelBrewRequestForProfile`) cancels that profile's own waiting brew.
  - Both answer only a request from the Pi itself (loopback) with `Finjan-Surface: pi`. Anything else is refused with `pi_only` (403) before anything is queued, cancelled or logged: from a phone by the network check (decision 0026), and from any other surface by core (`Hub.start_brew_at_the_pi`, `NameTapOnlyOnThePiError`).
  - `POST /brews` and `DELETE /queue/{id}` are unchanged and still act as Hakim (decisions 0016 and 0017) for every other caller.
- **The Pi follows the person who tapped (#31).** A name tap shows that person's language at once, and the language switch saves it to their profile. "Who's brewing?" keeps the language of the last person who tapped, and starts in Hakim's. On it the switch changes only the screen, since nobody has tapped yet. This replaces the `PI_PROFILE` constant decision 0029 named.
- **Back to "Who's brewing?"** after **Done** on a finished brew, after **Not you?**, and after 90 seconds with no tap on a person's own screens (their recipes or a recipe), so the next person never brews as the last one. A brew that is starting, waiting, asking its ready check or running stays on screen. A refused or failed brew goes back to the person's recipes, so they can fix it and brew again.
- **Picking the usual on the Pi.** The recipe screen has **Make this my usual** for a brewable recipe that isn't the usual yet. It calls `PUT /profiles/{id}/usual` (decision 0017). PR 144 (#34) left picking the usual to this ticket.
- **Every word is in the catalog** in English and Arabic (`pi.who`, `pi.hello`, `pi.your_usual`, `pi.make_usual` and the rest).
- **No migration.** Profiles, the usual and the brew's profile already exist (decision 0017).

## Working defaults (spec gaps and open decisions)

- **The look (Q-04, #24, open).** The spec says what each screen does, not how it looks, and no design is approved yet. This keeps the plain look of decision 0020: the same dark theme, colours and 48 px and larger targets, with names as 96 px buttons and the usual as a larger card. "Who's brewing?" is the Pi's idle screen until #37 adds the clock, the next brew and the beans left to it.
- **Who is on "Who's brewing?".** Every profile that keeps its own data: Hakim and his brother. The guest has no button until guest mode (#38) and Q-03 (#23) decide what a guest sees. The guest has no recipes of its own, so a guest brew couldn't start here anyway.
- **"It's ready".** The ticket names the Pi's override "It's ready", so the Pi's override button, before a brew and at a queued brew's turn, now says **It's ready** (Arabic **الآلة جاهزة**, "the machine is ready"). It sends the same override as before, for one brew only, said by a person. The iPhone keeps its own wording.
- **The 90 seconds** before the Pi goes back to the names, checked every 5 seconds.
- **The hub can't see who tapped.** It trusts the Pi's own touchscreen for the name, as it trusts it for the override (decision 0024): the Pi has no AI or voice, and only it can call these routes. The refused requests aren't logged, like every Pi-only refusal (decision 0026).
- **The usual card** shows the usual only when it is one of the person's own synced recipes. A usual that can't brew now shows as a recipe that can't brew, with its reason a tap away.

## Why

- Putting the name in the path of a Pi-only route keeps the stage 1 routes as they are for every other surface, and lets the hub refuse a named profile from anything but the Pi's own screen.
- The usual on top of the person's screen, with the override on the recipe screen, meets the 3-tap rule with the ready check still shown before every brew (FR-03, NFR-02).
- Going back to the names after a brew and after a short wait means one person's tap doesn't count the next person's cup.

## Tests

- `tests/test_pi_brew_flow.py`, on the simulated xBloom Studio through the API: the brother's tap brews into his own history and log; Hakim's usual brews for Hakim; the override is logged for the person who tapped, with the Pi as the surface; no ready check means no brew; a retry with the same key never brews twice; another person's recipe isn't brewed; an unknown profile is refused before the queue; a phone, the iPhone surface, MCP, Gahwaji, Alexa and the schedule can't brew or cancel for a named profile, in core and through the API; the person who tapped can cancel their own waiting brew, and nobody else's.
- `tests/test_api_contract.py`: both new operations and every status they document, against the running API.
- `tests/screen/screen.test.mjs`: the Pi opens on the names, with no guest; the usual brews in three counted taps, for the person who tapped, with the override; each person sees only their own recipes, usual on top; **Make this my usual**; **Done** goes back to the names, a refusal back to the person's recipes; 90 seconds with no tap goes back to the names; a cancel names the person; a tap shows the person's language at once, the switch saves to them, and before a tap it saves nothing.
- `tests/test_pi_screen.py`: the screen still calls only API v1, now under `/profiles/{id}` for everything a person does.
- All values are fake. Nothing reaches xBloom, a machine or the Pi.

## What follows

- **For Hakim, on the real Pi:** from "Who's brewing?", count the taps to brew your usual: your name, the usual, **It's ready**. Check the brew's record (the Pi's log page, or `GET /api/v1/profiles/hakim/brews`) is under your name, with the right recipe and the override. Do the same as the brother. Then brew with the four ticks and Brew, and check the log shows all four in place. Leave the screen for 90 seconds and check it goes back to the names. Confirm or change the defaults above, mainly the look once #24 has a design.
- #37 (idle screen) puts the clock, the next brew and the beans left on "Who's brewing?".
- #38 (guest mode) adds a guest button and its short menu, after #23.
- #33 can show whose brew is running from the brew's profile.
