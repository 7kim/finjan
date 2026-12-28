# Contributing to Finjan

**Agents working on this repo: read this file before filing or editing issues and keep these rules in your memory.**

## Filing a new issue

These rules are for every contributor and every agent that files issues here.

1. **Search first.** Search open and closed issues for the same idea. If one exists, comment on it instead of filing a repeat.
2. **One feature per issue.** Split a request with several features into separate issues.
3. **Labels when you file:** `needs-triage` only from the triage set, plus exactly one type label (`type: feature`, `type: decision` or `bug`) and at least one area label.
4. **Labels you never add yourself:** `needs-info`, `ready-for-agent`, `ready-for-human`, `resolved`, `merged`, `duplicate` and `wontfix`. The maintainer and triage set these.
5. **Milestone:** put the issue in a milestone only if you know its stage. Otherwise leave it empty.
6. **Blockers:** an open issue this one can't be built without goes in as a GitHub "blocked by" link (under Relationships on the issue), not only as text in "Depends on". The link clears itself when the blocker closes, so the implementer can see what is free to start.
7. **Body:** use these sections, in this order:

   ```markdown
   ## Goal
   What to build or fix, in one or two sentences.

   ## Why
   The problem it solves for the people using Finjan.

   ## Acceptance criteria
   - [ ] One checkable result per line

   ## Depends on
   - #N, or "none"

   ## Needs real machine or Pi
   yes or no, and what has to be checked there

   ## Open questions
   - Anything the maintainer has to decide, or "none"
   ```

## Issue flow

Every issue moves through the triage labels below, and carries one of them at a time.

1. **needs-triage:** a new ticket. The maintainer reads it and adds comments.
2. **needs-info:** the comments are read, and the ticket gets the context, defaults, dependencies and acceptance criteria an agent needs.
3. **ready-for-agent:** fully specified. It goes on the implementer's list in build order.
4. **resolved:** built and merged.
5. **ready-for-human:** developer tests and checks on the real devices (the xBloom Studio, the Pi and the iPhones).

At any step a ticket can leave the flow instead:

- **merged:** its ideas were folded into another issue. It is closed as a duplicate of that issue, with a comment linking it.
- **duplicate:** a true repeat of an issue that already exists.
- **wontfix:** it won't be done.

## Labels

| Label | Meaning | Who sets it |
| --- | --- | --- |
| `needs-triage` | New ticket, waiting for the maintainer to look at it | Whoever files the issue |
| `needs-info` | Being filled in with context, defaults, dependencies and acceptance criteria | Maintainer or triage |
| `ready-for-agent` | Fully specified; an agent can build it | Maintainer or triage |
| `ready-for-human` | Needs a person: developer tests, real-device checks or a decision to confirm | Maintainer or triage |
| `resolved` | Built and merged | Maintainer or triage |
| `merged` | Folded into another issue and closed as its duplicate | Maintainer or triage |
| `duplicate` | A true repeat of an existing issue | Maintainer or triage |
| `wontfix` | Won't be done | Maintainer or triage |
| `type: feature` | Something to build, including tests and setup work | Whoever files the issue |
| `type: decision` | A choice to make, or research to do, before building | Whoever files the issue |
| `bug` | Something that doesn't work as it should | Whoever files the issue |
| `area: hub` | The hub on the Pi: API, driver, MCP, backup and installer | Whoever files the issue |
| `area: iphone` | The iPhone web app and widget | Whoever files the issue |
| `area: pi screen` | The Pi touchscreen | Whoever files the issue |
| `area: gahwaji` | The Gahwaji assistant and voice, including Alexa | Whoever files the issue |

An issue can have more than one area label.

## Stages

Build stages live in the milestones (Stage 1 to Stage 6), not in labels. [#1](https://github.com/7kim/finjan/issues/1) lists every ticket by stage.
