# 0063: A touch wakes the Pi and opens the Bluetooth link, which goes after 15 quiet minutes

- Status: Accepted; not tried on the real xBloom Studio yet. The look of the screensaver is changed by decision 0072
- Date: 31 Dec 2026
- Ticket: #217. Changes decisions 0008 (the link was let go at once) and 0037 (no screen saver).

## Decision

- **Screensaver.** After 2 minutes with no touch the Pi shows the clock, the next brew and the beans left on a dark screen. The clock moves every minute. It stays away while the machine is busy, while a queued brew asks the ready check, and while a failure can still be tried again. A brew from any surface takes it away.
- **The first touch only wakes.** The screensaver takes the whole tap, so nothing under it is pressed. From the screensaver the usual is four taps, not three.
- **The same touch opens the link.** `POST /api/v1/machine/connect` connects and never starts anything. A machine that can't be reached is a 200 whose `link` says why, because it isn't an error for the person: a brew tries again itself.
- **The link is kept for 15 minutes** (`LINK_KEPT_S`) after the last brew, however it ended, or the last touch. Touches ask again at most once a minute.
- **Disconnect** (`POST /api/v1/machine/disconnect`) lets the link go at once, for the xBloom app. Touches don't undo it: the link opens again on **Connect**, on a brew, or on the first touch after the screensaver.
- **A brew reads the machine again on a kept link**, since the water and the machine's state may have changed. A link that no longer answers is replaced before any command is sent, so nothing is ever sent twice (NFR-04).
- **The hub lets the link go when it stops.** It waits 3 seconds at most for open requests, because the touchscreen's live stream never ends by itself.
- Both routes answer only the Pi itself. They aren't in the activity log: they change nothing a person would look up.

## Why

On the real machine a brew started in about 1.4 seconds with the link open and 3.6 seconds without it, and a machine that doesn't answer now shows before anyone taps **Brew**. The cost is that the xBloom app can't connect while Finjan holds the link, which the 15 minutes and **Disconnect** limit.

## To check on the real machine

- The link stays up for 15 minutes, and what the Studio's own display does meanwhile.
- The xBloom app can connect right after **Disconnect**.
