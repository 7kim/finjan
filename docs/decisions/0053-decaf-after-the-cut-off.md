# 0053: After a person's caffeine cut-off, Finjan suggests decaf and never stops a brew

- Status: Accepted; the 5:00 end of the evening and 3% for decaf are working defaults.
- Date: 30 Dec 2026
- Ticket: #78. Spec: FR-31
- Source: issue #78, decision records 0043 (beans) and 0049 (caffeine).

## Decision

- **Each person sets their own hour** on their iPhone, from 5:00 to 23:00, or Never, which is the start. It goes by the Pi's own clock.
- **It holds past midnight, until 5:00**, so a cup at 0:30 still counts as late.
- **It is one line on the ready check**, on the Pi and the iPhone. The Brew button never waits for it and no brew is refused for it.
- **A person marks a bag as decaf** on the iPhone. The line then names the oldest decaf bag with beans left, with a button that puts it in use. With no decaf bag it is only the line.
- **No line** for tea, or when the bag in use is already decaf. An xPod gets the line without a bag, since it brings its own coffee.
- **Decaf counts 3% of the usual caffeine** (decision 0049), so 15 g is about 4 mg. Decaffeination takes out about 97%, and a decaf cup is usually given as 2 to 15 mg ([Healthline](https://www.healthline.com/nutrition/caffeine-in-decaf)). Estimates are worked out on each read, so marking a bag corrects its past cups too.
- **Guests have no cut-off**: they keep nothing.

## Known limits

- Beans are shared, so using the decaf bag makes it the bag in use for everyone until someone changes it.
- Finjan can't tell a decaf xPod from a normal one.
- The hour is set on the iPhone only. The Pi shows the suggestion.

## Tests

- `tests/test_decaf.py`: before, at and after the cut-off, past midnight, each kind of recipe, a late brew that still runs, and the estimate.
- `tests/iphone_app/adjust.test.mjs`: the line, the button and the setting.
