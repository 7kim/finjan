# 0002: Q-11, start stage 1 fresh

- Status: **Accepted**. Hakim confirmed it in #3 on 29 Dec 2026.
- Date: 27 Dec 2026
- Ticket: #3, #8. Spec: Q-11

## Decision

Stage 1 starts fresh. None of the stage 1 code that was set aside is reused in this repo.

## Why

#8 depends on this decision and #3 was still open when #8 was built. Starting fresh was the working default given for the build. It costs nothing to undo: if Hakim decides to reuse parts of the set-aside code, a new record names where it lives and which parts are kept, and that code moves into the right layer.

## What follows

- No later ticket waits on this.
- If #3 decides otherwise, this record is marked as replaced.
