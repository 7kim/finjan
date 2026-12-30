# 0008: The driver opens the Bluetooth link only when needed and reads a held link from the connect error

- Status: Accepted, to check on Hakim's machine. The link is now kept for 15 minutes: see 0063
- Date: 27 Dec 2026
- Ticket: #9. Spec: NFR-05, NFR-07, NFR-24

## Decision

- `finjan.driver.interface.MachineDriver` is the one interface for the real machine and the simulator (#10): `connect`, `disconnect`, `status`, `load_recipe`, `start`, `stop` and `events`.
- `XBloomDriver` owns the link. `session()` opens it for a block of work and lets it go when the last block ends, after `release_after_s` (0 by default). `connect()` holds it until `disconnect()`. This follows homebridge-xbloom, which connects only when needed and hands the link back to the phone.
- Every new link reads the machine's status reply through xbloom-py, logs the firmware and warns when it isn't V12.0D.500.
- A failed connect never fails silently. `classify_connect_error` turns the Bluetooth error into:
  - `MachineHeldError` when the error says the link is busy or in use (the same words xbloom-py reads as busy), or that another program on the hub holds it;
  - `MachineNotFoundError` when no machine answered. Its message names the xBloom app as one likely cause, because a machine held by a phone usually stops advertising and so looks the same as one that is off;
  - `MachineConnectError` for anything else.
- While a link is open the driver checks it every 0.5 s, so a drop sends `LINK_LOST` without anyone calling `status()`. During a brew, 15 s with no notification counts as a drop too (xbloom-py's `LINK_SILENT_S`), and the silent link is closed. One check covers both, so the link needs no disconnect callback (#117).
- Only `finjan.driver.link` imports xbloom-py's Bluetooth client. The layer check enforces it.

## Why

The xBloom Studio takes one Bluetooth connection at a time, and the phone app needs it too (NFR-05). Holding the link only while it is needed keeps the phone usable.

The exact error a held machine gives depends on the Bluetooth stack and has not been seen on Hakim's machine yet, so the held-link reading is a best guess from xbloom-py and the BlueZ wordings.

## What follows

- On the machine: connect the xBloom app first, then ask Finjan to connect, and note the exact error. If it isn't read as held, add its wording to `_HELD_WORDS` in `src/finjan/driver/link.py`.
- Bluetooth comes from xbloom-py's `ble` extra (bleak and bleak-retry-connector), installed with the same 0.8.0 pin as `xbloom-py[ble,cloud]==0.8.0`. If it is ever missing, a connect raises `MachineConnectError` saying Bluetooth support isn't installed.
- `load_recipe`, `start` and `stop` raise `NotImplementedError` until #11.
