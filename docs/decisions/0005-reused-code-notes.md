# 0005: Copied code carries a one-line note of where it came from

- Status: Accepted. Changed on 28 Dec 2026, when Hakim made the repo public
- Date: 27 Dec 2026
- Ticket: #8. Spec: NFR-29, R-11

## Decision

Code copied from a project in section 10 of the spec may be reused only if its license allows publishing it, because this repo is public. That replaces NFR-29 and R-11, which let any code in because Finjan was private. Code from a project with no license or a paid tier stays out.

[THIRD_PARTY_NOTICES.md](../../THIRD_PARTY_NOTICES.md) carries the copyright and license text of every project code was copied from. Add a project there in the same pull request as its code. Each copied block, function or file carries **one line** above it:

```python
# From <project> (<repository URL>), commit <short hash>, <path in that repo>
```

Put the note above the first line of what was copied. If the code was changed after copying, add `, changed` at the end.

## Why

- The note lets a later update find the source and compare.
- MIT and similar licenses ask for their copyright and license text in every copy, and a public repo is a copy anyone can take.
- On 28 Dec 2026 the only blocks marked as copied came from xbloom-py, which is MIT.

## What follows

- No code was copied in #8.
- Code used as a pinned library (decision 0003) needs no note; the pin is the record.
