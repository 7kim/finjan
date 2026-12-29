# 0038: Guest mode on the Pi is a Guest button with a short menu Hakim picks, and guest brews count in nobody's history

- Status: Accepted; Hakim confirmed in #23 on 29 Dec 2026 that guest mode stays on the Pi, with a short menu he picks, and guest brews count in nobody's history. The menu's size and where it is picked are working defaults for Hakim to confirm. To check on the real Pi.
- Date: 27 Dec 2026
- Ticket: #38. Spec: FR-06, US-06, Q-03, FR-03, FR-51, NFR-17, NFR-19
- Source: the Finjan product spec (version 2, approved 27 Dec 2026), issues #38, #23 and #1, and decision records 0017, 0018, 0024, 0029 and 0032.

## Decision

- **A Guest button on "Who's brewing?"**, under the names. It shows once Hakim has put at least one recipe on the guest menu that can brew now, so a visitor never opens an empty menu.
- **The guest screen** says Welcome and lists the guest menu: only the recipes on it that can brew now, in the order Hakim added them. It shows no names, no usual, no history, no sync, no sort, no favourites and no Phones link (FR-06). **Back** goes to the names.
- **A guest brew** opens the same recipe screen as a person's, with the ready check (decision 0024): the four ticks and **Brew**, or **It's ready** for this one brew. It goes through the one queue and goes to the activity log as the guest's, with the Pi as the surface (FR-03, FR-51). It uses `POST /api/v1/profiles/guest/brews`, the Pi-only route of decision 0032, so a guest brew is three taps from the names, like the usual: Guest, the recipe, **It's ready**.
- **The guest brews Hakim's copy.** The guest has no recipes of its own, so the brew action brews the owner's local copy of a recipe on the guest menu, while the brew record belongs to the guest (`brewing_profile_for` in `finjan.core.guest`). A recipe that isn't on the menu is refused before anything is queued, with the new code `not_on_guest_menu` (404). If Hakim takes a recipe off the menu while a guest's brew waits, that brew fails at its turn as a recipe with no local copy.
- **Whose history counts guest brews: nobody's** (Q-03). This keeps the working default of decision 0017: `GET /profiles/guest/brews` stays `profile_keeps_nothing`, and a guest brew never moves Hakim's "most used" or "recent" sorts (decision 0031). The brews are still in `GET /brews` and in the activity log.
- **Hakim picks the menu in settings on the Pi.** His own screen (and only his, as the owner) has a **Guest menu** button. It lists his brewable recipes; one tap puts a recipe on the menu or takes it off, and the screen shows how many are on it.
  - `GET /api/v1/guest/menu` (`getGuestMenu`): the menu, brewable or not, and `most`.
  - `PUT` and `DELETE /api/v1/profiles/{profile_id}/guest-menu/{recipe_id}` (`addToGuestMenu`, `removeFromGuestMenu`): only from the Pi itself with `Finjan-Surface: pi`, as for the name tap (decision 0032), and only for the owner. Anything else is `pi_only` (403), and a profile that isn't the owner is the new code `owner_only` (403). Each change writes one activity log entry for Hakim (`guest_menu_added`, `guest_menu_removed`).
  - The recipe must be one of Hakim's own synced recipes and brewable (`recipe_not_found`, `recipe_not_brewable`). Adding one already on the menu, or taking off one that isn't, is harmless.
- **A short menu holds at most 6 recipes.** A seventh is the new code `guest_menu_full` (409).
- **The guest's language.** As decision 0029 said, guest mode shows the language the Pi was in. The language switch still changes the screen, and saves nothing for the guest.
- **Migration 0024** adds `guest_menu`: whose recipe it is (`recipe_profile`, a foreign key to `profiles.id`), its id in that account, and when it was added. It revises 0027 (the xBloom writes, #44), the newest migration on main when this was written. The menu starts empty.
- **Every new word is in the catalog** in English and Arabic (`pi.guest`, `pi.guest_title`, `pi.guest_settings` and the rest, `title.not_on_guest_menu`, and the three new `hub.` codes).

## Working defaults (spec gaps and open decisions)

- **Q-03 (#23, open): keep guest mode on the Pi.** The ticket builds it, so this takes "keep" until Hakim answers. Dropping it later is one migration down and removing the button.
- **Q-03: which recipes are on the menu.** The spec says "recipes Hakim chose" and names none, so the menu starts empty and Hakim picks it on the Pi.
- **Q-03: whose history counts guest brews.** Nobody's, as above. Counting them in Hakim's would be a change to `brewing_profile_for` and the brew's owner, with a new record.
- **The size of a short menu: 6.** The spec says "short" and gives no number.
- **Settings on the Pi, not the iPhone.** No settings screen exists yet; the Pi's own screen is where Hakim taps his name, and only the Pi can change the menu. Like every Pi action, the hub trusts the Pi's touchscreen for who tapped (decision 0032), so anyone who taps Hakim's name on the Pi can change the guest menu.
- **The Guest button hides while the menu has nothing that can brew**, and the guest screen leaves out a menu recipe that can't brew now: a guest can't fix a recipe.
- **The look (Q-04, #24, open).** It keeps the plain look of decisions 0020 and 0032: the Guest button is a full-width 96 px button under the names, and a recipe on the menu has a highlighted border in Hakim's settings.

## Why

- Using the Pi-only name-tap route for the guest keeps one way to brew on the Pi, with the queue, the ready check and the log written once (NFR-24).
- Brewing the owner's copy instead of copying recipes into the guest's profile means a sync of Hakim's account updates the guest menu too, and the guest still keeps nothing of its own.
- Owner-only changes from the Pi only match how the hub already trusts the Pi's touchscreen, and keep phones, MCP and the AIs away from what guests are offered.

## Tests

- `tests/test_guest_mode.py`, on the simulated xBloom Studio through core and the API: the menu starts empty; Hakim adds and removes his recipes, in order, harmlessly twice, each logged; only a brewable recipe of his own goes on; only the owner, only on the Pi, never from a phone, MCP or the iPhone; a full menu; a guest brew passes the ready check, is the guest's in history and the log, and counts in nobody's history or sort; no ready check means no brew; the override for one brew; a recipe off the menu is refused before the queue; the menu shows nothing personal; migration 0024 up from 0027 and back down.
- `tests/test_api_contract.py`: the three new operations, the guest's brew and every status they document, against the running API.
- `tests/screen/screen.test.mjs`: no Guest button with nothing on the menu; the guest sees only brewable menu recipes, with no names, usual, Phones link or call for any profile's data; a guest brew in three taps names the guest and ends on the names; a refusal goes back to the guest menu; the guest's language switch saves nothing; 90 seconds with no tap goes back to the names; only Hakim sees **Guest menu**, and one tap puts a recipe on or takes it off.
- `tests/test_restore.py`: the older-backup case now takes a copy of the live database back down to 0013 with the migrations, so it holds as more migrations land.
- All values are fake. Nothing reaches xBloom, a machine or the Pi.

## What follows

- **For Hakim, on the real Pi:** tap your name, open **Guest menu**, put two or three recipes on it, and tap **Back**, then **Not you?**. Check **Guest** shows under the names. Tap it, check no names, history, sync or Phones show, then brew one with **It's ready**. Check the activity log (the Pi's log page) has the guest's brew from the Pi, and that your own history (`GET /api/v1/profiles/hakim/brews`) doesn't. Then answer #23: keep guest mode or drop it, which recipes, and whose history counts guest brews, and confirm or change the defaults above.
- #23 closes once Hakim answers, with this record updated or replaced.
- #37 (idle screen) puts the clock, the next brew and the beans left on "Who's brewing?", above the Guest button.
