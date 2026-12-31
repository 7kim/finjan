# 0071: A five-second animation covers the Pi's screen when it starts

- Status: Accepted; not tried on the Pi yet
- Date: 31 Dec 2026
- Ticket: #225. The two clips and the text layout are Omar's kit, attached there. Hakim approved a preview first.

## Decision

- **It only covers the screen.** The names, the machine's status and the live brew load and work underneath, so the animation never makes anyone wait.
- **Once each time the browser starts.** Coming back from **Phones**, a reload, a lost connection and the screensaver don't play it again.
- **It always goes**, at most five seconds after the page started: on a tap, when a brew runs, when the hub can't be reached, and when the clip can't play. The stylesheet takes it away too, in case no script runs. With reduced motion on it never shows.
- **The tap presses nothing underneath**, like the one that wakes the screensaver. As the first touch, it also opens the machine's link (decision 0063).
- **The two clips take turns.** The kit's other idea, First Roast on the first start of the day, would nearly always show the same clip, because the Pi seldom restarts.
- **The coffee is one of the kit's 12 examples**, at random, never the same twice in a row. It isn't the bag in use: that could read as a promise about what is in the hopper, and a bag often has no variety or process.
- **The firmware warning doesn't end it.** The warning stays on the screen underneath, and would otherwise hide the animation at every start.
- The kit's optional line for a station's own name is left out until someone wants one.
- The clips and two fonts, Jost and Noto Naskh Arabic, are in `src/finjan/api/pi_screen/splash/`, not in a separate assets folder, because the hub serves the screen's files from there and the Pi loads nothing from the internet.

## To check on the Pi

- Both clips play smoothly, and the words look right on the 5-inch screen.
