# 0067: A recipe sent from the iPhone waits on the Pi, and only the Pi brews it

- Status: Accepted; not tried on the real Pi and iPhones yet.
- Date: 31 Dec 2026
- Ticket: #179
- Source: issue #179 with the defaults Hakim agreed on 28 Dec 2026, and decision records 0026 (phones), 0032 (the name tap) and 0052 (one cup's changes).

## Decision

- **Sending only shows a recipe.** It starts nothing and holds no place in the queue. The person taps their name on the Pi, then the recipe, then Brew.
- **One waits per person, for 15 minutes.** A new send replaces it. The iPhone shows until when, and Cancel.
- **The version on the phone's screen is what the Pi shows and brews.** The phone sends the recipe's id and its `changed_at`. If the recipe changed since the phone read it, the send is refused and the list is read again. If it changes after the send, the Pi still brews the version sent, and says a newer one exists.
- **It is brewed by the number of the send**, so a replaced, cancelled or expired one can't be brewed from an old screen.
- **It is an ordinary brew**, with the same ready check, limits check, low-water warning, queue and rating. A brew that didn't start leaves the recipe waiting.
- **Only the Pi and the person's own phone can read it.** The Pi asks once that person taps their name, so the names, the screensaver and guests show nothing of it.
- **It is kept in memory.** Nothing about it is worth a table for 15 minutes.

## Known limits

- The phone reaches the hub over Tailscale, at home too, as for everything tied to a signed-in phone. No internet is needed once Tailscale is connected.
- A hub restart drops a waiting recipe, with no log entry. Send it again.
- A sent recipe that joins the queue has left the waiting place. If its turn then ends in a low-water warning, **Brew anyway** says it isn't waiting any more, so send it again.
- It can't be changed for one cup on the Pi. Open the recipe itself for that.

## Tests

- `tests/test_sent_recipe.py`: replace, expiry, cancel, a changed recipe and one brew per send, on the simulator.
- `tests/iphone_app/sent.test.mjs` and `tests/screen/screen.test.mjs`: both screens.
