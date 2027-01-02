# 0088: Sending a recipe to the Pi is removed

- Status: Accepted
- Date: 3 Jan 2027
- Ticket: #254. Replaces decision 0067.
- Source: issue #254, approved by Hakim on 1 Jan 2027.

## Decision

- **Send to the Pi is gone**, from the phone, the Pi, the API and the hub. A brew is two taps away on either screen (decision 0085), so sending a recipe first saves nothing.
- **Old entries in the activity log still show**, so their three actions stay in the log's list. Nothing writes them any more.
- **No other way of brewing changes.**

## Tests

- `tests/test_no_sending.py`: no page, script, hub file or route mentions it, and an old log entry still shows.
