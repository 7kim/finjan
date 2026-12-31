# 0069: A recipe not taken while the tank reads low is a water problem

- Status: Accepted; to be confirmed on the real machine.
- Date: 31 Dec 2026
- Ticket: #224. Spec: NFR-04, NFR-07, NFR-23
- Source: the Pi's log of 31 Dec 2026 and xbloom-py 0.9.0's changelog.

## What happened

On firmware V12.0D.530, two water tests at 14:57 and 14:58 ended with "didn't answer". Just before each, the machine's status reply said its tank was low. It then gave no reply Finjan knew to the first frame of the recipe, `bypass+dose` (8102). Three more tests at 15:02 and 15:03 ended the same way, with a status that said there was water.

xbloom-py 0.9.0 says some machines refuse a step with notification 52000 instead of the step's own code. The pinned 0.8.0 reports that as no answer. The log didn't record notifications, so whether our machine sent 52000 isn't known.

## Decision

- **52000 is a refusal without a reason.** It is logged. With a low tank the brew fails as `low_water`; otherwise as `machine_refused`, with what to check.
- **No answer to a recipe is `low_water` too, if the machine itself reported a low tank and the link is still up.** Nothing was started, because start is a later command.
- **Silence alone never means low water.** With water reported, no reading, or a dropped link, it stays `no_reply`. So does an unanswered start, which may have brewed.
- **Nothing is sent again** (NFR-04), and no check is skipped.
- **xbloom-py stays at 0.8.0.** 0.9.0 is days old and changes more than this, so moving to it is its own decision.
- **Temperatures from an xBloom account or share link are rounded to whole °C.** xBloom keeps 198 °F as 92.22 °C, and the machine takes whole degrees.
- **The firmware warning gives no advice to change firmware.** It asked for V12.0D.500 on a machine with the higher V12.0D.530.

## Known limits

- Why the three tests with water were not taken isn't known. The log will now say whether the machine sent 52000.

## To check on the real machine

With the tank empty, start the water test once. Finjan should say the tank needs water. Fill it and brew again.
