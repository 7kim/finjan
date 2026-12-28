# Contributing to Finjan

## Issue flow and labels

Every issue moves through the triage labels below. Each label has one job, and an issue carries one of them at a time.

1. **needs-triage:** a new ticket. The maintainer reads it and adds comments.
2. **needs-info:** the comments are read, and the ticket gets the context, defaults, dependencies and acceptance criteria an agent needs.
3. **ready-for-agent:** fully specified. It goes on the implementer's list in build order.
4. **resolved:** built and merged.
5. **ready-for-human:** developer tests and checks on the real devices (the xBloom Studio, the Pi and the iPhones).

At any step a ticket can leave the flow instead:

- **merged:** its ideas were folded into another issue. It is closed as a duplicate of that issue, with a comment linking it.
- **duplicate:** a true repeat of an issue that already exists.
- **wontfix:** it won't be done.

### Other labels

- **Area:** `area: hub`, `area: iphone`, `area: pi screen`, `area: gahwaji`
- **Type:** `type: feature`, `type: decision`, `bug`

An issue can have more than one area.

### Stages

Build stages live in the milestones (Stage 1 to Stage 6), not in labels. [#1](https://github.com/7kim/finjan/issues/1) lists every ticket by stage.
