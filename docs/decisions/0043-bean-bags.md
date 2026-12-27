# 0043: Bean bags are typed in, shared, and each started brew takes its dose from the bag in use

- Status: Accepted; the bag in use, when a dose is taken, the drinks that take none, the 50 g low level, the required fields, the price's currency and the iPhone as the place to add bags are working defaults for Hakim to confirm. To check on the real machine and both iPhones.
- Date: 27 Dec 2026
- Ticket: #51. Spec: FR-23, FR-25
- Source: issue #51 and the index issue #1, the Finjan product spec (version 2, approved 27 Dec 2026) as the ticket quotes it, and decision records 0017 (shared beans) and 0037 (the idle screen's beans line). The spec's own text isn't in the repo, so where it leaves a choice open, the choice here is written down as a working default.

## Decision

- **A shared stock.** Beans belong to nobody's profile (decision 0017): every profile sees the same bags, and every profile's brews take from the same bag. A bag records who typed it in (`added_by`), only for the record.
- **Three tables**, written by migration 0029 (after 0024):
  - `bean_bags`: name, origin, roast date, weight, price, the grams left, who added it and when.
  - `bean_draws`: one row per brew that took beans, with the bag and the grams. A brew takes at most once.
  - `bean_stock`: one row with the bag in use and the low level.
- **Add a bag by typing.** Name and weight are needed; origin, roast date and price may be left out, since a bag's label doesn't always have them. Core checks each field and refuses one that can't be right with `bean_bag_invalid`, naming the field in `fields`: a name of 1 to 200 characters, an origin up to 200, a weight above 0 g and at most 5000 g, a roast date no more than one day after the hub's own (UTC) date, so today in the household still counts, and a price from 0 to 100000. Adding needs no internet: it only writes to the Pi's database.
- **One bag in use.** The first bag added becomes the bag in use. A person picks another with **Use this bag**, and every brew then takes from it. Adding another bag doesn't change the bag in use.
- **The dose is taken when the machine starts the brew.** The brew action (decision 0012) takes the recipe's `dose_g` from the bag in use right after the machine acknowledges the start, because the grinder runs from then on, so a brew stopped or cut short later has still used its beans. A brew that fails before the machine starts takes nothing. Counting beans never stops a brew: if the count fails, the brew goes on and the hub logs the problem.
- **What takes no beans.** An xPod recipe brings its own coffee and a tea recipe its own leaves, so neither takes from a bag. Every other recipe does, including one that skips the grinder (pre-ground coffee still comes from a bag).
- **Never below zero.** A brew from a bag with less left than its dose still brews; the bag shows 0 g, and the draw keeps the full dose.
- **Low below a level that can be changed.** A bag with fewer grams left than the level is low. The level starts at 50 g, about three cups at a 15 g dose, and can be set from 0 g (never low) to 5000 g. The stock is low when the bag in use is low.
- **Where it shows.** The Pi's idle screen (decision 0037) shows the grams left in the bag in use, such as **205 g**, and **45 g, running low** in the warning colour when it is low. With no bag yet the line stays hidden. The iPhone home has a **Beans** panel: the bag in use and what it has left, a "Running low" line in the warning colour and in words, every bag with what it has left of its weight and its roast date, **Use this bag**, **Add a bag**, and the low level.
- **Endpoints** under `/api/v1`, all through `Hub`:
  - `GET /beans` (`getBeanStock`): every bag, the bag in use, its grams left, `low` and the level. Only reads, so nothing is logged.
  - `POST /beans/bags` (`addBeanBag`) and `GET /beans/bags/{bag_id}` (`getBeanBag`).
  - `PUT /beans/in-use` (`chooseBeanBag`), body `{"bag_id"}`.
  - `PUT /beans/low-level` (`setLowBeansLevel`), body `{"grams"}`.
  - Each change takes `profile_id` in its body for the log (Hakim's by default, as the recipe sync does) and needs the `Finjan-Surface` header, like every other change (decision 0018).
- **The activity log** gets three actions: `bean_bag_added`, `bean_bag_chosen` and `low_beans_level_set`, one entry each, for the profile that did it.
- **New error codes:** `bean_bag_not_found` (404) and `bean_bag_invalid` (422). Every new word on the screens, and both codes, are in English and Arabic.
- **The restore test** counts `bean_draws` as a table that only grows.

## Working defaults (spec gaps and open decisions)

- **One bag in use, rather than a bag picked at every brew.** Picking a bag at each brew would add a tap and break the three-tap rule from the idle screen (NFR-17, decision 0032). Listing bags oldest roast first and offering the oldest is #52.
- **The dose comes off at the start.** Taking it only when a brew finishes would leave the beans of a stopped brew counted as still in the bag.
- **xPod and tea take no beans.** Hakim may want tea leaves tracked too; that would be its own stock.
- **The 50 g level.** Hakim may prefer another; it can be changed on the iPhone at any time.
- **The price has no currency.** It is the household's own currency (AED), as a number.
- **Adding bags on the iPhone only.** The Pi stays a brewing screen; it shows the grams left and the warning. Adding from a photo of the label is #53, and from chat #77.
- **No editing or removing a bag yet.** A wrong count is put right by adding the bag again and choosing it. Changing the grams by hand can come with #52.

## Why

- A shared table with no profile column follows decision 0017, so one person's coffee and another's come from the same bag, as they do in the kitchen.
- Taking the dose inside the brew action, at the point the machine starts, means every surface's brews count, from the Pi, an iPhone, and later the schedule and the MCP server, with no surface able to skip it.
- The idle screen's hook (decision 0037) already took a `BeansLeftSource`; the hub now gives it the bag in use, so the Pi screen needed no change.

## Tests

- `tests/test_beans.py`: three brews of a 15 g recipe from a 250 g bag on the simulated xBloom Studio leave 205 g; a 60 g bag, once chosen, goes to 45 g after one brew and is low, on the stock and on the idle screen; the level changes; Hakim's and his brother's brews take from the same bag; each field's edges and each refusal, naming the field; a dose taken once per brew; xPod and tea take nothing; never below 0 g; no bag, no count, and the beans line hidden; a brew that never started takes nothing; a failing count doesn't stop a brew; one log entry per change and none for reading; the API; migration 0029 up and down.
- `tests/test_api_contract.py`: every new operation and error status against the running API, and the idle screen with the bag in use.
- `tests/iphone_app/beans.test.mjs`: the panel's lines in both languages, the low warning in words, **Use this bag**, adding a bag and its refusal shown next to the field, and the low level.
- `tests/i18n/strings.test.mjs` and `tests/test_languages.py`: every new word and both new codes in English and Arabic.
- All values are fake. Nothing reaches xBloom, a machine or the Pi.

## What follows

- **For Hakim, on the real machine and both iPhones:** on your iPhone, add the bag you're brewing from (name and weight, and the rest if you like), and check the Pi's idle screen shows its grams. Brew your usual and check the grams go down by the recipe's dose; check your brother's brews count down the same bag. Set the low level above what's left and check the Pi shows **running low** and the iPhone says so. Check an xPod or tea brew leaves the bag as it was. Confirm or change the defaults above.
- #52 lists bags oldest roast first and offers the oldest when choosing beans.
- #53 and #77 add a bag from a photo, through the same `add_bean_bag`.
- Ratings per bag (the spec's reuse of xbloom-studio's bag tracking) can join `bean_draws` to each brew's rating (#55).
