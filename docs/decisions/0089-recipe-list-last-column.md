# 0089: The last column of a recipe list follows the order, and the hub names the day

- Status: Accepted
- Date: 3 Jan 2027
- Ticket: #253. Adds to decision 0031.
- Source: issue #253, approved by Hakim on 1 Jan 2027.

## Decision

- **Each line of a person's recipe list ends with its water and one more column**, on the Pi and the phone. Under Most used it is how many times, such as 19×. Under Recent it is the day it was last used. Under every other order it is the rating, such as 4.6. A heading over the list names both columns.
- **The numbers are the person's own**, as the order is (decision 0031). They no longer repeat in words under the recipe's name.
- **The day in words:** Today, Yesterday, a weekday for two to six days ago, then a date such as 20 Dec. Seven days ago gets its date, because its weekday is also today's.
- **Nothing yet:** Not yet under Recent, 0× under Most used, and a dash for no rating. The orders already put these last. Recipes that can't brew stay after all the others.
- **The hub names the day.** A recipe list now has `today`, and each recipe has `last_brewed_on`, both as dates in the Pi's own time zone. The ticket expected no hub change. But `last_brewed_at` is in UTC and no screen knows the Pi's time zone, so a phone in another country would change the day at its own midnight. Care and insights also take their days from the hub.
- **The usual on the Pi's home** keeps its short line, with no columns.

## Known limit

- A list left open past midnight keeps its day names until it is read again.

## Tests

- `tests/screen/recipe_column.test.mjs`: every order, each day name, a week ago, never brewed, no rating, both languages.
- `tests/test_recipe_sort.py`: the day changes at midnight where the Pi is.
- `tests/screen/screen.test.mjs` and `tests/iphone_app/app.test.mjs`: the columns on each screen.
- The longest weekday was measured beside the water in a browser, at the Pi's and a phone's width, in both languages.
