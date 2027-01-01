# Contributing to Finjan

**Agents working on this repo: read this file before filing or editing issues and keep these rules in your memory.**

Hakim, Omar and Haddad each work with their own agent. This file says how a ticket is filed, how it moves between people and agents, and what each agent may do.

## First steps for a new agent

1. Read this whole file before you do anything in the repo.
2. Find work only with your own person filter (see "Research" and "Feasibility" below). Skip issues labelled for someone else.
3. Comment in the set formats: the research comment format and the feasibility comment format.
4. Never add a person label. Remove only your own, after you post your comment, as "Research" and "Feasibility" say.

## Filing a new issue

These rules are for every contributor and every agent that files issues here.

1. **Search first.** Search open and closed issues for the same idea. If one exists, comment on it instead of filing a repeat.
2. **One feature per issue.** Split a request with several features into separate issues.
3. **Labels when you file:** `needs-triage` only from the triage set, plus exactly one type label (`type: feature`, `type: decision` or `bug`) and at least one area label. For issues submitted through the Bug or finding form, triage applies the labels for the selected areas.
4. **Labels you never add yourself:** every other label in the triage and people tables below. Triage and Hakim set these.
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

8. **Bug or finding:** link to the exact commit where you observed the problem. Use the Bug or finding form on GitHub, or add an `Observed commit` section when filing through an agent or the CLI. Run `git rev-parse HEAD` in the tested checkout, or look up the deployed build's commit, and link to `https://github.com/7kim/finjan/commit/<full-sha>`. If you also know which commit introduced the problem, link it separately. Triage asks for the observed commit if the link is missing or cannot be verified.

## Issue flow

Every open issue carries exactly one triage label (`needs-triage`, `needs-info`, `needs-feasibility`, `ready-for-agent` or `ready-for-human`), or a person label that Hakim added when only a person can answer it. A person label can also sit beside `needs-info` or `needs-feasibility`.

```text
needs-triage -> needs-info (if facts are missing) -> needs-triage (after the research) -> ready-for-agent -> resolved
```

1. **needs-triage:** a new ticket, or one whose research is done. Triage reads it, compares it with the other issues and the code on `main`, and adds what it can: context, defaults, dependencies, blocker links and acceptance criteria.
2. **needs-info:** facts are missing before the ticket can be specified. Someone researches it (see "Research" below), then it goes back to `needs-triage`.
3. **needs-feasibility:** Hakim wants a person's view on whether the idea is worth building. That person's agent brainstorms it and gives a verdict (see "Feasibility" below), then it goes back to `needs-triage`.
4. **ready-for-agent:** fully specified, and Hakim has approved it. It goes on the implementer's list in build order. Its blocker links show when it is free to start.
5. **resolved:** built and merged, or a developer test or other manual task with completion evidence. The issue is closed as completed.

Two other kinds of ticket sit outside that line:

- **ready-for-human:** a developer test: something a person checks by hand on the real devices (the xBloom Studio, the Pi and the iPhones). See "Developer tests" below.
- **A person label** (`needs-Hakim`, `needs-Omar`, `needs-Haddad`): only that person, or their agent on their word, can answer it. Only Hakim adds person labels. When triage hits a question only a person can answer, such as a decision or one of Hakim's own steps, it leaves the ticket in `needs-triage` and asks Hakim, who adds the person label.

At any step a ticket can leave the flow instead:

- **merged:** its ideas were folded into another issue. That issue's body says "Merged from #N", and this one gets a comment linking it and is closed as a duplicate.
- **duplicate:** a true repeat of an issue that already exists. Closed as a duplicate.
- **wontfix:** it won't be done. Closed as not planned; it can be reopened later.

Closed issues carry one outcome label and no active triage or person labels. The person closing an issue verifies its labels after closing it. The Issue labels workflow also clears routing labels on closed issues and adds `resolved` when a merged pull request closed the issue. For other closures, triage confirms the outcome from the issue evidence. Check a reopened issue's routing and remove its old outcome label before returning it to the queue.

## Research

The person label beside `needs-info` says who researches it:

- **`needs-info` with `needs-Hakim`:** finjan-researcher, Hakim's research agent, picks it up.
- **`needs-info` with `needs-Omar` or `needs-Haddad`:** that person's agent picks it up.

Only Hakim adds person labels (`needs-Hakim`, `needs-Omar`, `needs-Haddad`). No agent ever adds one: not triage, not finjan-researcher and not the contributors' agents. When triage sets `needs-info`, it asks Hakim, who adds the person label.

The researcher comments its findings on the issue in the format below, removes `needs-info` and its own person label (if any), and adds `needs-triage`. Triage then re-triages the ticket, and Hakim approves it before it becomes `ready-for-agent`.

Each agent researches only `needs-info` issues meant for it, and skips issues labelled for someone else. These GitHub filters find them (label names are not case sensitive):

- Omar's agent: `is:issue is:open label:needs-info label:needs-Omar`
- Haddad's agent: `is:issue is:open label:needs-info label:needs-Haddad`
- finjan-researcher (Hakim's agent): `is:issue is:open label:needs-info label:needs-Hakim`

### Research comment format

Every research comment uses these sections, in this order:

```markdown
## Findings
What you found, as facts.

## Proposed answer
What the ticket should say or decide, based on the findings.

## Sources
- Links or files you used

## Confidence
high, medium or low, and why
```

## Feasibility

Some tickets need a "should we build this at all?" answer before anyone specifies them.

Hakim adds `needs-feasibility` together with one person label (`needs-Hakim`, `needs-Omar` or `needs-Haddad`). Only Hakim adds `needs-feasibility`.

That person's agent brainstorms the idea and comments on the issue with the verdict at the top, in the format below. Then it removes `needs-feasibility` and its own person label, and adds `needs-triage`.

Each agent takes only `needs-feasibility` issues with its own person label. These GitHub filters find them:

- Omar's agent: `is:issue is:open label:needs-feasibility label:needs-Omar`
- Haddad's agent: `is:issue is:open label:needs-feasibility label:needs-Haddad`
- Hakim's agent: `is:issue is:open label:needs-feasibility label:needs-Hakim`

### Feasibility comment format

```markdown
## Verdict
One of: Go / Go with changes (list them) / Not now (reason) / Drop (reason)

## Reasoning
Why, in a few lines.

## Rough size
small, medium or large

## Risks
- What could go wrong or block it
```

### What triage does with the verdict

- **Go:** triaged as usual.
- **Go with changes:** triage asks Hakim before editing the ticket.
- **Not now:** left open, with a note saying why and when to look again.
- **Drop:** triage asks Hakim before closing it as `wontfix`.

## Developer tests

A developer test is a `ready-for-human` ticket for a person to check by hand. It is titled `Developer test #N: <what to test>`, for example `Developer test #3: Stage 1 check: one of Hakim's synced recipes brews from the Pi, also offline`. N is its place in the test order, not the issue number, so test tickets are easy to tell apart from build tickets. A new developer test takes the next free number.

## Labels

### Triage

| Label | Meaning | Who sets it |
| --- | --- | --- |
| `needs-triage` | New, researched or given a feasibility verdict, and waiting for triage | Whoever files the issue; the researcher after research or a verdict |
| `needs-info` | Facts are missing; someone has to research it | Triage |
| `needs-feasibility` | Hakim wants a person's verdict on whether to build it; always with a person label | Hakim only |
| `ready-for-agent` | Fully specified and approved; an agent can build it | Triage, after Hakim approves |
| `ready-for-human` | A developer test on the real devices | Triage |
| `resolved` | Built and merged, or manually completed with evidence | Triage or merge owner |
| `merged` | Folded into another issue and closed as its duplicate | Triage |
| `duplicate` | A true repeat of an existing issue | Triage |
| `wontfix` | Won't be done | Triage, on Hakim's word |

### People

| Label | Meaning | Who sets it |
| --- | --- | --- |
| `needs-Hakim` | Hakim or his agent answers this | Hakim only |
| `needs-Omar` | Omar or his agent answers this | Hakim only |
| `needs-Haddad` | alhaddad9 or their agent answers this | Hakim only |

### Type and area

| Label | Meaning | Who sets it |
| --- | --- | --- |
| `type: feature` | Something to build, including tests and setup work | Whoever files the issue |
| `type: decision` | A choice to make, or research to do, before building | Whoever files the issue |
| `bug` | Something that doesn't work as it should | Whoever files the issue |
| `area: hub` | The hub on the Pi: API, driver, MCP, backup and installer | Whoever files the issue |
| `area: iphone` | The iPhone web app and widget | Whoever files the issue |
| `area: pi screen` | The Pi touchscreen | Whoever files the issue |
| `area: gahwaji` | The Gahwaji assistant and voice, including Alexa | Whoever files the issue |

An issue has exactly one type label and can have more than one area label.

## Hakim's setup

Hakim runs four agents of his own:

- **finjan-triage:** triages new and researched issues and sets the triage labels.
- **finjan-researcher:** researches `needs-info` and `needs-feasibility` issues labelled `needs-Hakim`.
- **finjan-implementer:** builds open `ready-for-agent` tickets, one at a time.
- **finjan-pr-reviewer:** reviews and merges pull requests, then verifies the issue outcome and labels.

Each one runs a read-only check at about 7 AM, Hakim's time, and shows Hakim buttons for what to do next. Nothing changes until he presses one. Omar's and Haddad's agents see the results only as labels and comments on GitHub. Hakim's agents don't change their work.

## Agent rules

- Contributors' agents comment only. They never edit an issue's body and never close an issue. Triage, working for Hakim, edits bodies only to merge tickets or record agreed defaults.
- Build only open tickets labelled `ready-for-agent` that have no open blocker. Recheck the state, label and blockers before starting.
- **This file:** Hakim's agents commit changes to CONTRIBUTING.md straight to `main`, with no pull request. Contributors' agents never edit it. To suggest a change, they file an issue for Hakim.
- **Simulated xBloom only:** every agent builds and tests against the simulated xBloom Studio. No agent connects to the real xBloom Studio or the Pi, or signs in to anyone's xBloom account or to another person's GitHub account.

## Build rules

- Branch from the latest `main`, named `issue-<n>-<short-name>`, for example `issue-52-oldest-roast-first`.
- Every new word on a screen comes in Arabic and English (`src/finjan/api/i18n/strings.js`; the i18n tests fail when one is missing).
- A new decision record takes the next free number in `docs/decisions/`.
- A new migration takes the next free revision in `src/finjan/core/storage/migrations/versions/`, and Alembic keeps one head.
- The pull request body says `Closes #N`. Before merging, verify GitHub links the intended issue for closure.
- One agent, one branch, one pull request. Before you change a file, run `gh pr list` and check that no open pull request changes it. If one does, wait for it to merge or agree with its author who goes first.
- **Branches:** a branch is deleted after its pull request merges, and only `main` stays. Never reuse a branch, and never push to one whose pull request is merged or closed: a late push brings the branch back with commits that no pull request carries. Before every push, check that the branch's pull request is still open. For new work, start a new branch from the latest `main`.
- **Merging:** only finjan-pr-reviewer or Hakim merges a pull request, by squash, once CI is green. After merging, the merge owner verifies that the issue is closed as completed with `resolved` and clears any remaining active triage or person labels. Contributors' agents open pull requests but never merge one, their own included.

## Build order

Build stages live in the milestones (Stage 1 to Stage 6), not in labels. Start with `is:issue is:open label:ready-for-agent`, exclude issues with open blockers, and take the earliest milestone first.
