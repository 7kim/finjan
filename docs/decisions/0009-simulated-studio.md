# 0009: A simulated xBloom Studio stands in for the machine behind the driver interface

- Status: Accepted, to check against the machine's behaviour as #7 and #11 record it
- Date: 27 Dec 2026
- Ticket: #10. Spec: NFR-27, NFR-21, NFR-22, NFR-23, NFR-12

## Decision

- `finjan.driver.simulator` holds the simulator. It lives in the driver layer, not in `tests/`, so the restore test (#49) can start a hub against it (NFR-12). Nothing in it touches Bluetooth or imports xbloom-py; the layer check enforces this.
- `SimulatedStudio` is the machine. Tests script it:
  - states: standby, busy (a brew, or `busy_elsewhere`), not on the standby screen (`leave_standby()`), held by another device (`hold_link()`), low water (`water_low`), and switched off (`switch_off()`, which a connect sees as "not found");
  - `firmware_version`, which the machine reports on every connect;
  - `refuse_next()` for refusals no state gives, such as "not ready" after a power cut;
  - `at_pour()` and `fault_at_pour()` to act at a point in a brew, and `play_whole_bean_path()`;
  - `BrewTiming` for how long a brew takes. By default a brew runs as fast as the event loop allows; `wall_s_per_s=1.0` runs it in real time.
- `SimulatedDriver` implements `MachineDriver` on it, with the real driver's link rules: open the link only when needed, read and check the firmware on every new link, hold the link while a brew runs, let it go afterwards.
- `simulated_link_factory(studio)` gives the real `XBloomDriver` a link to the simulator, so its connect, firmware and held-link code runs against it too. Brew commands over that link come with #11.
- The interface gains what both drivers need for a brew: `MachineState`, `machine_state` and `water_low` on `MachineStatus`, the brew events (grinder started and ran, watering started, pour, weight, time left, finished, stopped, error with a reason), `MachineRefusedError` with `CommandRefusal`, and `BrewErrorReason`.
- `finjan.driver.refusals` holds the machine's refusal codes, copied from xbloom-py 0.8.0 with a source note (decision 0005). A refusal sets every bit that applies, ORed into one field, and the reason is read bit by bit in the machine app's order. A test checks the table still matches the pinned xbloom-py, so an update that changes the codes fails the build.

## Why

NFR-27 asks that every hub action can be tested without the real Studio, and the machine takes one Bluetooth link that the phone app also needs. A simulator behind the same interface lets core, the API and the restore test run with no hardware, while the refusal codes and faults stay the machine's own, so a test that passes here sees what the machine would send.

## What follows

- The simulator reads recipes in Finjan's field names from #12 (`dose_g`, `grind`, and `pours` with `water_ml`, `flow_ml_s` and `pause_s`). If #11 settles a different shape for `RecipeData`, the simulator follows it.
- Brew timing and the order of events are a model, not a recording. When #7 and #11 record the machine's real timings and notification order, adjust `BrewTiming` and the brew loop to match.
- After a fault the simulator goes back to standby. If the machine turns out to stay on an error screen, make the simulator do the same.
- The whole-bean path pours the first pour, then grinds, then pours the rest, with no error. #16 uses it to test the hub's own stop.
