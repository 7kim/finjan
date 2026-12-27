# 0005: Copied code carries a one-line note of where it came from

- Status: Accepted
- Date: 27 Dec 2026
- Ticket: #8. Spec: NFR-29, R-11

## Decision

Code copied from a project in section 10 of the spec may be reused whatever its license and without credits, because Finjan is private (NFR-29). Each copied block, function or file carries **one line** above it:

```python
# From <project> (<repository URL>), commit <short hash>, <path in that repo>
```

Put the note above the first line of what was copied. If the code was changed after copying, add `, changed` at the end.

## Why

- The note lets a later update find the source and compare.
- Some of these projects have no license or a paid tier (R-11), so the repo stays private and is never published.

## What follows

- No code was copied in #8.
- Code used as a pinned library (decision 0003) needs no note; the pin is the record.
