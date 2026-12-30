# 0037: "Who's brewing?" is the Pi's idle screen, with the clock, the next brew and the beans left

- Status: Accepted; the clock's size and 24-hour form, the next brew's wording and the beans area left out until #51 are working defaults for Hakim to confirm. To check on the real Pi.
- Date: 27 Dec 2026
- Ticket: #37. Spec: FR-05, NFR-17 (the clock read from about 1 metre and the 3-tap rule, both proposed)
- Source: the Finjan product spec (version 2, approved 27 Dec 2026), issues #37, #32, #51 and #65, and decision records 0020, 0029 and 0032.

## Decision

- **The idle screen is "Who's brewing?".** The Pi already rests on "Who's brewing?" when nobody is brewing: at start, after a finished brew, after **Not you?** and after 90 seconds with no tap (decision 0032). The clock, the next scheduled brew and the beans left now sit on that screen, above the names. So the one tap that leaves the idle screen is a tap of a name (FR-05), and brewing the usual stays three taps from it: the name, the usual and **It's ready** (NFR-17). A separate idle screen with its own tap to leave would have made it four.
- **The clock is the Pi's own.** The screen reads it from the Pi's clock, in the Pi's time zone, and redraws it every second. It reads `HH:MM` in 24 hours, the same in English and Arabic, with Western digits (decision 0029), and the day under it in the screen's language, such as "Sunday 27 December" or "الأحد 27 ديسمبر". The clock needs no hub and keeps going when the hub can't be reached.
- **One hub route for the rest.** `GET /api/v1/idle` (`getIdleScreen`) gives `next_brew` and `beans`. It only reads, needs no `Finjan-Surface` header and writes nothing to the activity log. The screen reads it when it starts, every time it goes back to the names, and every 60 seconds while the names show.
- **A hook in core for each.** `finjan.core.idle` has two small sources the hub asks:
  - `NextBrewSource.next_brew(now)` gives the first `ScheduledBrew` due at or after `now`. The morning schedule (#65) plugs in here, as `Hub(schedule=...)`. Until then the hub uses `NO_SCHEDULE`, which never has one. The hub drops a brew already past, and one for a profile it doesn't have, and adds the profile's name.
  - `BeansLeftSource.beans_left()` gives `BeansLeft(grams, low)`. Bean bags (#51) plug in here, as `Hub(beans=...)`, and decide when stock is low. Until then the hub uses `NO_BEAN_STOCK`, which counts nothing.
- **Nothing scheduled, and the beans left out.** With no next brew the screen says **Nothing scheduled** (Arabic **لا يوجد تحضير مجدول**). With `beans` `null`, the beans line is hidden, as the ticket asks, rather than showing a count Finjan doesn't keep. Once #51 counts beans, the line shows the grams, such as **182.5 g**, and **40 g, running low** in the warning colour when bags say so. A count below zero shows as 0.
- **The next brew in words.** **Today at 07:00**, **Tomorrow at 07:00**, a weekday within the week (**Wednesday at 07:00**), or else a date (**6 Jan at 07:00**), then the recipe and whose brew it is: **Tomorrow at 07:00 · House omni for Hakim**.
- **Every word is in the catalog** in English and Arabic (`pi.idle_next`, `pi.idle_nothing`, `pi.idle_today`, `pi.idle_tomorrow`, `pi.idle_on_day`, `pi.idle_brew`, `pi.idle_beans`, `pi.idle_beans_low`).
- **No migration.** Nothing new is stored.

## Working defaults (spec gaps and open decisions)

- **The clock from about a metre (NFR-17, proposed).** The clock's digits are set at 180 px, about 11 mm tall on the 5-inch Touch Display 2 (1280 x 720), more than twice what a person reads from a metre. Bold, in the screen's light text on its dark background (well over 4.5:1). The look still waits on Q-04 (#24).
- **24 hours.** One form in both languages, with no AM or PM to translate. Hakim may prefer 12 hours.
- **What counts as idle.** "Who's brewing?" shows the idle details whenever it shows, also while a brew from an iPhone runs; the busy line at the top already says the machine is busy then.
- **The beans area.** Left out until #51, as the ticket's notes say, rather than an empty "no beans" line.
- **No dimming or screen saver.** The spec asks for neither; the screen stays as bright as the rest of the Pi. Changed by [0063](0063-screensaver-and-kept-link.md).

## Why

- Putting the idle details on the names screen meets "one tap leaves the idle screen" and the 3-tap rule together, with no screen in between.
- The clock is the Pi's own because the screen runs on the hub's own machine, so the two can't disagree, and a clock that waits for the hub would stop when the hub does.
- Two read-only sources in core keep #65 and #51 from touching the screen or the API: each only hands the hub a source, and the route, the model and the screen already show what it gives.

## Tests

- `tests/test_idle_screen.py`: by default nothing is scheduled and beans aren't counted; the next brew comes from the schedule with the person's name; a brew already past, or for an unknown profile, is left out; one due now is kept; the beans left come from bean stock; the route gives both, never a count below zero, and logs nothing.
- `tests/test_api_contract.py`: `getIdleScreen` against the running API.
- `tests/screen/screen.test.mjs`: "Who's brewing?" shows the clock, **Nothing scheduled** and no beans by default; a scheduled brew and the beans left show when the hub has them; low beans say so; one tap of a name leaves the idle screen; the clock keeps time, and the screen reads the hub again only while the names show; the idle screen in Arabic. The existing test still brews the usual in three counted taps from it.
- `tests/screen/logic.test.mjs` and `tests/i18n/strings.test.mjs`: the clock, the day, the next brew's wording and the beans line, in both languages, with Western digits.
- `tests/test_pi_screen.py`: the clock is at least 160 px and sits above the names, and the screen still calls only API v1.
- All values are fake. Nothing reaches xBloom, a machine or the Pi.

## What follows

- **For Hakim, on the real Pi:** leave the Pi on "Who's brewing?" and read the clock from about a metre away; check it shows the right time for your time zone. Check it says **Nothing scheduled**, and that there is no beans line yet. Tap your name once and check you're on your own screen. Brew your usual and count the taps from the idle screen: your name, the usual, **It's ready**. Confirm or change the defaults above: the clock's size, 24 hours, and the beans area left out.
- #65 (morning schedule) passes its schedule to `Hub(schedule=...)` as a `NextBrewSource`.
- #51 (bean bags) passes its stock to `Hub(beans=...)` as a `BeansLeftSource`, and sets `low`.
