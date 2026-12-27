# 0015: The hub stops a brew at the first pour when water starts before the grinder has run

- Status: Accepted; the notifications it reads are to check on the machine (#22)
- Date: 27 Dec 2026
- Ticket: #16. Spec: NFR-21, NFR-04

## Decision

- The whole-bean check lives in core, in `finjan.core.brewing.whole_beans.WholeBeanCheck`. It reads only the driver's brew events, so it is the same on the real machine and on the simulator, and the driver stays a plain reporter of what the machine said.
- The brew action (decision 0012) arms it between load and start, for every recipe that grinds (grind above 0). It is never armed for grind 0.
- While armed, the first `watering_started` or `pour` event before `grinder_ran` trips it. `grinder_ran` disarms it: from then on water is the normal path. It trips at most once per brew.
- When it trips, the brew action first saves the reason (`stop_reason = whole_beans`) on the brew, then sends the machine one stop. The stop is never sent again (NFR-04).
- When the machine takes the stop, the brew ends as `stopped` with the reason and the message: water started before the grinder had run, Finjan stopped the brew at the first pour, and to empty the dripper and check the grinder and the beans before brewing again.
- When the machine refuses the stop or doesn't answer, the brew ends as `failed` with `stop_failed`, the same reason, and a message that says Finjan couldn't stop it and to stop it at the machine now. Finjan stops following that brew.
- The brew history API (decision 0016) shows it as `stop_reason` on each brew, beside the message. `stop_failed` only happens after a brew has started, so it is no start error and has no error code of its own.
- In the one-brew queue (decision 0014), a whole-bean stop and a stop the machine didn't take both hold back the requests waiting, as a machine fault does: the dripper holds wet whole beans, or the machine may still be brewing, so nothing starts until the person has checked it and asks again (NFR-04).
- The reason is a new `brews.stop_reason` column (migration 0006) and `BrewRecord.stop_reason`, a `StopReason`. `failure` stays for failures only, so a stopped brew keeps `failure` empty.

## Why

NFR-21 asks the hub to catch the machine pouring onto whole beans, because the machine reports no error for it. The spec's reuse list points to xBloom Native's check, which stops on the machine's watering event; the hub does the same with the events #11 already gives. Arming between load and start means the check is in place before the first event of the brew. Saving the reason before the stop goes out keeps it in history even if the stop or the hub fails.

## What follows

- On the real machine the check rests on two notifications, read by the driver's `BrewTracker` from xbloom-py's notes, not from Hakim's machine: 40507 (grinder stopped) for grinder ran, and 40510 (first pour) or 40523 (water poured) for watering started. The real brew (#22) should confirm that 40507 comes before any water on a normal brew, and that the whole-bean case really shows water before 40507. Adjust `BrewTracker` and this record if not.
- How quickly the machine stops after the stop command, and how much water has reached the beans by then, are only known from a real brew.
- The screens show the saved message when the history screens exist (#19).
