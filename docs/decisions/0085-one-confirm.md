# 0085: One Confirm before a brew says that everything is in place

- Status: Accepted. Not tried on the Pi or the iPhones yet.
- Date: 1 Jan 2027
- Ticket: #251
- Asked for by Hakim: "A brew should be only two taps away: the recipe, then Confirm." Changes the screens in decisions 0024, 0030, 0032, 0057 and 0062. The hub's rule in 0024 stays.

## Decision

- **Tapping a recipe opens one Confirm screen**, on the Pi and the phone. It shows the coffee, the water and the target temperatures, then what must be in place: beans, a filter and a cup, with the ice for an iced recipe. There is nothing to tick.
- **Confirm answers the hub's ready check** with all four in place, said by a person. The hub still refuses an answer an AI decided alone.
- **No screen skips the check any more.** The API still takes an override from the Pi and the iPhone, as 0024 says.
- **Each recipe in the phone's list has Brew**, so any of them is two taps away, not only the usual.
- **Gahwaji's brew card lists the same things**, and its Confirm starts the brew. "Save it and brew it" first saves, then shows the brew's card, which waits for its own Confirm.
- **A queued brew asks for a new Confirm at its turn**, and first says to take out the cup before it.
- **Confirm waits while a filter rinse runs.** On the phone, a card confirmed meanwhile opens the Confirm screen, which waits too.
- **A double tap is one brew.** The first tap leaves the screen or locks the button. A double tap on a recipe doesn't press the Confirm that opens under it: this is checked in Chromium, as on the Pi, but not on an iPhone.

## Known limits

- Confirm also tells the hub that there is water in the tank, but the list doesn't name water. The Pi shows how much is left, and the low-water warning still asks before a brew that needs more.
- The list names a filter for an xPod or tea too, as the ticks did.
- A brew from Gahwaji's card shows no decaf suggestion and offers no filter rinse, because it has no Confirm screen of its own.
- A blind test's cup shows only its water, so the screen can't give it away.

## Tests

- `tests/screen/screen.test.mjs` and `tests/iphone_app/app.test.mjs`: two taps and a double tap start one brew, the rinse, a queued brew's turn, the card and Arabic.
- `tests/iphone_app/adjust.test.mjs`: a listed recipe, a changed cup, ice and decaf. `tests/iphone_app/chat.test.mjs`: the card's words.
- `tests/test_ready_check.py` and `tests/test_cards.py`, unchanged: an AI's own answer is refused.
