# 0003: Q-14, build on xbloom-py as a pinned library

- Status: **Accepted**. Hakim confirmed it in #4 on 29 Dec 2026.
- Date: 27 Dec 2026
- Ticket: #4, #8. Spec: Q-14, R-12, NFR-29

## Decision

Finjan depends on [xbloom-py](https://github.com/Alshekhi/xbloom-py) (MIT) as a library, **pinned to exactly version 0.8.0** in `pyproject.toml` and `uv.lock`. Its code is not copied into Finjan.

Only the driver layer (`src/finjan/driver`) may import `xbloom`. The layer check enforces this.

## The update rule (R-12)

Update xbloom-py **on purpose, after a test**:

1. Read its changelog for the new version.
2. Change the pin in `pyproject.toml` and run `uv lock`.
3. Change `PINNED_XBLOOM_PY` in `tests/test_about.py`. The test fails until you do, so an update can't happen by accident.
4. Run `make check`, then test a brew on Hakim's xBloom Studio (or the simulator, #10, until the driver exists).
5. Record the version and the test in `CHANGELOG.md`.

## Why

#8 depends on this decision and #4 was still open when #8 was built. A pinned library was the working default given for the build. It keeps xbloom-py's fixes one update away, and the pin stops its fast changes (R-12) from breaking the hub.

0.8.0 is the newest release on PyPI on 27 Dec 2026. It has not yet been tested on Hakim's machine; that happens in the driver tickets (#9, #11) and the limits test (#7).

## What follows

- The driver tickets add the extras they need, `xbloom-py[ble]` and `xbloom-py[cloud]`, at the same pinned version.
- If #4 decides to copy the code instead, the copied files go in `src/finjan/driver` with a source note naming the commit (decision 0005), and this record is marked as replaced.
- This confirms the hub's language (decision 0001).
