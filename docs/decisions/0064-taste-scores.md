# 0064: A cup's sweetness, acidity, bitterness and body are scored 1 to 5, and only what was tapped is kept

- Status: Accepted; the Pi's real 5-inch screen is still to check
- Date: 31 Dec 2026
- Ticket: #178. Extends decision 0034, whose one-tap rating stays as it is. The scale and the four tastes are Hakim's defaults of 28 Dec 2026.

## Decision

- **Under the one-tap rating**, a finished brew offers four rows: 1 (a little) to 5 (a lot), and Skip. Each tap saves at once. **Skip taste** hides all four. Nothing waits on any of it, and the guest is never asked.
- **Not scored is never a number.** A row nobody tapped is `null` in the API and the database. With all four `null` the cup has no row at all.
- **A save sends all four and replaces what was there**, one at a time, so quick taps can't arrive out of order.
- **The scores point at the brew** (`cup_tastes.brew_id`, migration 0038). The brew already keeps its profile, its bag and its recipe exactly as sent, so nothing is copied.
- **My cups**, on the Pi and the iPhone, lists the person's own last 10 cups with their scores, to change or remove. The same brews count as for the rating, so a stopped brew's cup can be scored there too.
- **One person's scores stay theirs.** A phone reads and writes only its own person's (`/phone/cups`, `/phone/brews/{brew_id}/taste`). The routes that name a profile or any brew answer only the Pi itself, where anyone in the house can tap a name. The shared activity log says a taste was scored, never the scores.
- **Gahwaji was told the scores later**, with the recipe coach (0065). Dial-in mode (#93) will use them too.

## To check on the real Pi

- The buttons are easy to hit on the 5-inch screen, and Done stays in reach.
