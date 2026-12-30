# 0049: A cup's caffeine and cost are estimated from its dose and its bag's price

- Status: Accepted; 9 mg of caffeine per gram, counting the whole cup, no estimate for tea and not showing guests the cost are working defaults for Hakim to confirm.
- Date: 30 Dec 2026
- Ticket: #57. Spec: FR-30
- Source: issue #57, decision records 0043 (beans) and 0048 (insights), and the study below.

## Decision

- **Caffeine = dose in grams × 9 mg.** A 15 g dose is 135 mg.
- **Cost = dose × the bag's price ÷ the bag's weight.** 15 g from a 250 g bag that cost 65 is 3.90. It is a number in the household's own currency, as the price is (decision 0043).
- **Both are called estimates** wherever they show: the finished cup on the Pi and the iPhone, and the period's totals in **Your coffee**.
- **Unknown stays unknown, never 0.** Tea has no caffeine estimate, because leaves vary too much. A cup with no bag, or from a bag with no price, has no cost. A total says how many cups it covers when it leaves some out.
- **Worked out on each read, never stored.** Nothing is added to the database, and changing the 9 mg corrects past cups too.
- **A guest isn't told the cost** of their cup on the Pi.

## Where 9 mg per gram comes from

Lindsey and others measured filter brews of two Ethiopian coffees at 15 g of water to 1 g of coffee: 134 to 165 mg of caffeine per 8 oz cup, across roasts ([Scientific Reports 14, 29126, 2024](https://www.nature.com/articles/s41598-024-80385-3)). The study doesn't give a figure per gram. An 8 oz cup (237 g) takes about 16 g of coffee by the water poured in, or about 18 g by the coffee that comes out, which gives roughly 7.5 to 10.5 mg per gram. 9 is the middle.

## Known limits

- **Decaf shows as normal coffee**, because a bag can't be marked decaf yet. #78 (suggest decaf) needs that mark.
- **Robusta has about twice the caffeine**, and a bag doesn't say what it is.
- **A brew stopped early** counts its whole dose. That is right for the cost, and too high for the caffeine.

## Tests

- `tests/test_estimates.py`: the maths against numbers worked out by hand, then real brews on the simulated xBloom Studio with two priced bags, one with no price and none, on each cup and in the week's totals.
- `tests/iphone_app/insights.test.mjs` and `tests/i18n/strings.test.mjs`: the words on both screens, in both languages, and the guest.
