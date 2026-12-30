# 0054: One AI key for the hub, Gemini by default or Claude, tested when saved

- Status: Accepted; both companies were seen to refuse a made-up key, but no working key has been tried yet.
- Date: 30 Dec 2026
- Ticket: #67. Spec: FR-46, NFR-10, R-08, R-09
- Source: issue #67, decision records 0007 (the secrets file) and 0044 (one AI for the hub).

## Decision

- **The owner saves a key in Setup on the iPhone**, for Google Gemini (the default) or Claude. Every profile uses it. Nobody else can see or change that page's settings.
- **A key is tested before it is saved**, with one short real question. Listing models would be free, but Google says that [doesn't show whether the key can answer](https://aistudio.google.com/docs/troubleshooting). A key that fails is not saved, and an earlier one stays.
- **The key lives only in the secrets file** and the running hub. The API, the log and the database never hold it, and the page only says that one is saved. It can be removed at any time.
- **One interface, `AiProvider.reply`**, in `core/ai`. Chat, voice and the switcher (#91) call it. Every failure is one of three: the key is refused, its limit is used up, or no answer came.
- **With both connected, Gemini answers.** Choosing between them and the switching order come with #86 and #91.
- **No Claude subscription** (R-09). A subscription token (`sk-ant-oat…`) is refused before anything is sent. So is one company's key pasted under the other's name.
- **Gemini is `gemini-helium`**, which has a free tier. It is called through `generateContent` with storing turned off. Google suggests its newer Interactions API, but that keeps conversations by default and `generateContent` stays supported.
- **Claude is `claude-opus-5-6`** at medium effort, through Anthropic's own library. A question its safety check declines goes to another Claude model by itself.

## What the companies keep

- **Gemini's free tier** lets Google use what is sent to improve its products. A key from a project with billing on avoids that ([pricing](https://aistudio.google.com/docs/pricing)). The page says so.
- **Claude Opus 5.6** needs an account that lets Anthropic keep requests for 30 days.

## Known limits

- Finjan can't tell a free Gemini key from a paid one, so the note always shows.
- Each test uses a little of the key's quota or credit.
- Saving a key rewrites the secrets file, so comments in it are lost, as when changing an xBloom login (#192).
- Replies are text only. Tools come with #70.

## Tests

- `tests/test_ai.py`: saving, failing, removing, who may, what each company is sent and what its errors mean, all with fake answers.
- `tests/iphone_app/ai.test.mjs`: the panel.
