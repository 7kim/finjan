# 0074: A blind test's cups are saved under stand-ins until both are rated

- Status: Accepted; not tried on the real machine yet.
- Date: 31 Dec 2026
- Ticket: #102. Spec: FR-22
- Source: issue #102 with Omar's verdict on it, and decision records 0014 (the queue), 0022 (the live status), 0034 (ratings) and 0066 (dial-in).

## Decision

- **Each cup is brewed under a stand-in.** The brew is saved with the id `blind-7-a` and the name "Cup A", with no settings. History, ratings, the queue, the log, insights and Gahwaji all read what is saved, so nothing has to remember to hide it. Only `blind_tests` (migration 0041) holds the order, and no route or AI reads it out.
- **The hub picks the order at random** and doesn't send it. The phone gets the two names in alphabetical order.
- **The live screen shows no numbers** for a hidden cup: pours, target temperature, weight and time would tell the two apart. Weight, time and the water a warning names stay out of its history too, until the reveal. Stop still works.
- **Both recipes need the same dripper and dose.** The dripper to put in, and the grams that leave the bag, would give them away.
- **The tank and the low-water warning go by the larger recipe** for both cups, so they read the same. The tank is corrected at the reveal.
- **The reveal comes with the second rating**, from the Pi or the iPhone. It puts the real recipes on the saved brews, ratings and log entries, so the cups count for their recipes from then on. The result is kept, and a rating changed later doesn't change it.
- **Each cup is an ordinary brew**, asked for by a person, with its own ready check and the one queue. The second is never started by itself. A cup that failed or was stopped is brewed again.
- **Stopping the test gives no result.** A cup waiting in the queue is taken out, the cups already brewed get their real names, and the other cup can't be brewed.
- **Both recipes are kept as they were at the start**, so a sync in between changes neither.

## Known limits

- The machine's own screen, its sounds and the pours can still give a cup away. The app asks the person not to look.
- The hidden cups' caffeine counts in Your coffee only after the reveal, and the decaf suggestion isn't shown for them.
- One open test for each person, on the iPhone only.
- Someone who reads the database file can see the order.

## Tests

- `tests/test_blind_test.py`: a whole test in both orders, where everything any screen can show has to be the same until the reveal; the reveal, stopping, the queue and low water.
- `tests/iphone_app/blind_test.test.mjs`: the screen, and the live panel for a hidden cup.
