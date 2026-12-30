# 0046: Bags list oldest roast first, and the oldest that has finished resting is offered first

- Status: Accepted; the resting range's form, offering a bag past its range, the order of bags with no roast date and the Pi's Change beans button are working defaults for Hakim to confirm. To check on the real Pi and both iPhones.
- Date: 30 Dec 2026
- Ticket: #52. Spec: FR-24
- Source: issue #52, and decision records 0032 (three taps), 0037 (the idle screen) and 0043 (bean bags).

## Decision

- **Oldest roast first.** `GET /beans` lists bags by roast date, oldest first, and bags with no roast date last, in the order they were added.
- **An optional resting range per bag**, from and to in whole days after roast (0 to 365), both or neither. A person types it when adding the bag, from the roaster's card if it has one, and can change or clear it later with **Resting days** (`PUT /beans/bags/{bag_id}/resting`). Migration 0031 adds the two columns; bags already there have no range.
- **A status worked out on each read, never stored:** `resting` before the first day, `ready` from the first day to the last, both included, `past` after it, and `unknown` with no roast date or no range. The API sends the dates with it (`ready_from`, `ready_until`), and every surface shows them.
- **The day is the household's.** The status uses the Pi's own time zone, as its idle clock does, so it changes at midnight at home and not at midnight UTC.
- **The oldest rested bag is offered** (`offered_bag_id`): the oldest with beans left that is ready or past its range. The iPhone's Beans panel shows it with **Use this bag**, and the Pi's **Choose beans** puts it first. Offering changes nothing by itself: a person taps.
- **On the Pi**, the confirm screen shows the bag in use and its status, with **Change beans**. A brew still takes three taps, because nobody has to choose. Guests, tea and xPod recipes don't show it.
- **Sorting and filtering by status** are on the iPhone, over the list it already has. They send nothing to the hub.
- **Advice only.** No status stops a bag from being chosen or brewed, and nothing reminds anyone.
- **The activity log** gets `bean_bag_resting_set`.

## Working defaults

- **A bag past its range is still offered**, because it has finished resting and using the oldest first is the point.
- **A bag with no range isn't offered**, because Finjan can't say it has finished resting. It can still be chosen.
- **No default range.** Roasts differ, so Finjan doesn't guess one.
- **An empty bag** is left out of the Pi's choices unless it is the one in use. The iPhone still lists it.

## Tests

- `tests/test_beans.py`: the order and each status with different roast dates and ranges, none and unknown; the offered bag, and the next one when it is empty; the status changing at midnight in Dubai and not at midnight UTC; setting, changing and clearing a range with nothing else moving; each refusal; a resting bag brewed.
- `tests/iphone_app/beans.test.mjs`, `tests/screen/screen.test.mjs`, `tests/i18n/strings.test.mjs`: the words, sorting, filtering and forms, on fake pages, and Arabic.
- `tests/test_api_contract.py`: the new operation and its errors against the running API.
- All values are fake. Nothing reaches xBloom or a machine.
