# 0045: Q-09, the order the AI switcher tries the connected AIs

- Status: **Accepted**
- Date: 29 Dec 2026
- Ticket: #86. Spec: Q-09, FR-55

## Decision

When the chosen AI hits its limit or fails, Gahwaji tries the connected AIs in this order: Gemini (the free key) first, then OpenAI, then Claude. An AI that isn't connected is skipped.

## Why

Hakim decided this on 29 Dec 2026 when #86 was triaged.

## What follows

- The AI switcher (#91) uses this order. It is set hub-wide, as Q-06 decided (0044).
- #91 still waits on #68 for the OpenAI provider.
