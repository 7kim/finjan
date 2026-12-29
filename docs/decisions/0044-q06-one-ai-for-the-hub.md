# 0044: Q-06, one AI for the whole hub

- Status: **Accepted**
- Date: 29 Dec 2026
- Ticket: #63. Spec: Q-06, FR-46

## Decision

Bring-your-own AI is set once for the whole hub. One AI key or sign-in is kept on the Pi, and every profile uses it. Profiles don't each bring their own key or sign-in.

## Why

Hakim decided this on 29 Dec 2026 when #63 was triaged.

## What follows

- #67 builds the key settings hub-wide only, with no per-profile key.
- #68 and the AI switcher (#91) work from the same hub-wide connections.
