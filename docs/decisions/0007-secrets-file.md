# 0007: Secrets live in one TOML file on the Pi that only the hub's user can read

- Status: Accepted
- Date: 27 Dec 2026
- Ticket: #13. Spec: NFR-10

## Decision

- xBloom passwords, AI keys and the ChatGPT sign-in token live in **one TOML file**, by default `~/.config/finjan/secrets.toml` in the home of the user the hub runs as (`$XDG_CONFIG_HOME/finjan/secrets.toml`), set by `FINJAN_SECRETS_PATH`. [docs/secrets.example.toml](../secrets.example.toml) shows the layout.
- At start the hub refuses the file, with one message saying how to fix it, if it is:
  - missing or unreadable,
  - inside the code folder,
  - a link, a folder or anything but a regular file,
  - owned by another user, or readable or writable by group or others (anything but mode 600 or 400),
  - not valid TOML, or has an unknown key, a wrong type or an empty value.
- The hub checks the file it opened (`fstat` on the open file, with `O_NOFOLLOW`), not the path, so the file can't be swapped between the check and the read.
- Startup calls `load_secrets_or_exit`. On a problem it prints `Finjan can't start: ...` and exits with code **78** (`EX_CONFIG`). The systemd unit (#21) sets `RestartPreventExitStatus=78`, so a bad file stops the hub once instead of restarting it in a loop.
- Each value is a `Secret`, which prints as `[redacted]` in `str`, `repr` and f-strings, and which JSON and pickle refuse. Code calls `reveal()` only where the value goes to the machine or the AI provider.
- After loading, the hub calls `install_log_redaction`. It replaces the log record factory, so every record from every logger (xbloom-py included) has each secret value replaced with `[redacted]` in its message, traceback and stack.
- Only core may import `finjan.core.secrets`. A layer-check contract keeps the API and the MCP server out of it, so neither can read or return a secret. Settings pages get `Secrets.summary()`, which names what is set and holds no values.
- `finjan-secrets-check [PATH]` checks the file on the Pi and lists what is set, by name only.

## Why

- One small file outside the code folder keeps secrets out of git, the backup (NFR-11, data only) and the database.
- Mode 600 under the hub's own user is the simplest "only the hub can read it" on a single-user Pi, with no extra service or key to manage.
- TOML is in the standard library (`tomllib`), easy to edit by hand on the Pi, and gives a line and column for a typo.
- A crash loop fills the journal and hides the first, useful message. Exit code 78 with `RestartPreventExitStatus` is the standard way to say "fix the config, don't retry".
- Redacting in the record factory catches secrets that reach a log by any path, including a library's own logging or an exception message, which a per-handler filter can miss.

## What follows

- The stage 1 installer (#21) creates the hub's user, `~/.config/finjan` (mode 700) and an empty secrets file (mode 600), and sets `RestartPreventExitStatus=78` in the unit.
- The hub's entry point, when it lands, calls `load_secrets_or_exit()` and then `install_log_redaction(secrets)` before anything else logs.
- Recipe sync (#14) reads `secrets.xbloom[profile]`. The AI tickets (#67, #68) add their keys to `[ai]`; saving a key from the app writes this file with the same mode.
- The API contract tests (#18) check that no response holds a secret value.
