# 0091: Brewing in the new phone app: two taps, one key for each brew, and a phone cancels its own

- Status: Accepted
- Date: 3 Jan 2027
- Ticket: #256. Adds to decision 0086. Keeps the rules of 0030, 0034, 0036, 0039, 0077 and 0085.
- Source: issue #256 and the design in `docs/design/`, approved by Hakim on 1 Jan 2027.

## Decision

- **Brew, then Confirm.** The Brew tab shows your usual with its coffee, water and target temperature, then **What should I brew?** and the two recipes you brewed last. Each opens Confirm, and only Confirm asks for a brew. Confirm ignores a tap in its first 0.7 seconds, so a double tap on Brew never brews.
- **A brew is kept above the tabs** (`web/src/brew/brew.tsx`), so it goes on while you look at another page, and the Brew tab leads back to it. Other pages will open Confirm the same way, with a *plan*: what to show and how to ask for it. After the app was closed, it finds your own brew in the queue again. If you have two waiting, the one whose turn comes first opens.
- **One key for each Confirm.** When the answer is lost, **Try again** sends the same request with the same key, so the hub gives back the brew it already has. Only a new tap that means a new brew gets a new key: **Brew anyway**, and **Try again** when the machine never began.
- **After a brew that did begin, Try again opens Confirm**, as the cup and the filter are used. So does a turn nobody answered, as the cup before yours may still be there. The screen says to look at the machine and empty the cup first.
- **The screens are one shape**: one thing said in the middle, the main button lowest. That covers waiting, your turn, low water, no machine, a failed brew and a stopped one. The live brew and the outcome come from two places, as today: the numbers from the hub's stream, and how it ended from the brew request.
- **The ring is the design's oval**: one arc for each pour, as long as its water. It fills clockwise in both languages.
- **The taste comes after the rating**, on its own page. Tapping a taste's score again takes it off.
- **A phone can cancel its own person's waiting brew.** The design has **Cancel my brew**, and until now only the Pi could do it. New: `DELETE /api/v1/phone/queue/{request_id}`, over the tailnet, with the phone's cookie. The queue's rule is the same: only the person who asked, and only while it waits. At your turn there is nothing to cancel: a turn nobody answers runs out, as before.

## Left for other tickets

- **Change this cup** and making a recipe your usual: a recipe's page (#257).
- A cup with a change of its own, found again after the app was closed, is not offered **Brew anyway**: the queue doesn't say what the change was. #257 brings those changes to this app.
- Gahwaji's cards (#259), the dial-in and the blind test open Confirm with plans of their own.

## Tests

- `web/tests/brew.test.tsx`: what each answer shows, what each Try again sends, and the double tap.
- `web/tests/browser/brew.spec.ts`: on the simulated machine, one cup from Brew to its taste scores, and each screen above at every iPhone width. One test loses the hub's answer and counts the brews. `tests/phone_hub.py` has a switch, for tests only, that sets the machine's water, speed and faults.
- `tests/test_api_contract.py`: every answer of the new cancel.
