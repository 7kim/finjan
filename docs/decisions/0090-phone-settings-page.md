# 0090: The new phone app has one Settings page, and the owner's phone can change the guest menu

- Status: Accepted
- Date: 3 Jan 2027
- Ticket: #263. Adds to decision 0086. Changes one rule of decision 0038.
- Source: issue #263 and the design in `docs/design/`, approved by Hakim on 1 Jan 2027.

## Decision

- **Settings is one page of four groups**, opened from the gear. Each line says what is set now and opens its own page, at `#machine/settings/<name>`, so the back gesture works.
- **Everything today's app can set is here**, with the same hub routes and the same words: the screensaver's coffees, the rinse, the decaf hour, the language, what Gahwaji remembers, the AI key with its test, Connect Claude, the names and xBloom logins, and signing out.
- **A tap saves at once.** The choice shows as picked while the hub is asked, and goes back to what the hub has if it couldn't be saved, with a line that says so. Only the language stays as picked, as before.
- **The guest menu can now be changed from the owner's phone too.** Decision 0038 allowed it only on the Pi. The ticket asks for it here, and a signed-in phone proves who it is better than a name tap does. It has its own routes, `PUT` and `DELETE /api/v1/phone/guest-menu/{recipe_id}`: over the tailnet, with the phone's cookie, and for the owner only. The Pi's own routes don't change, and the AIs and the brother's phone still can't change the menu.
- **Another person's phone** doesn't show the guest menu, the AI key or the logins. The hub refuses them there anyway.
- **The decaf hour offers every hour the hub takes**, 5:00 to 23:00, as today's app does. The design drew three.

## Left for other tickets

- The Pi's light and dark setting and its recipe order, with the Pi's tickets.
- Your usual, on a recipe's page (#257).
- The list of signed-in phones stays on the Pi: its routes are for the Pi only.

## Tests

- `web/tests/settings.test.tsx`: what each change sends, a change that fails, a page that can't be read, and what another person sees.
- `web/tests/browser/app.spec.ts`: every page in both themes and languages at each iPhone width; each setting changed and read back; one tried with no connection.
- `tests/test_guest_mode.py` and `tests/test_api_contract.py`: only the owner's phone changes the guest menu.
