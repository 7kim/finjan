"""A simple activity log page for Hakim on the Pi (#27, FR-51).

``/log`` shows the newest entries as a plain table, with links that filter by
profile and by surface. It is one server-made page with no scripts, so it
works in the Pi's browser offline. It reads the same core action as
``GET /api/v1/activity`` and is no part of the API, so it stays out of the
OpenAPI document. Times show in UTC until the screens are designed (#24).

When the newest daily backup failed (#48), the page opens with a warning that
says when, why, and when the last good backup was. When the newest weekly
restore test failed (#49), it opens with one for that too.
"""

from html import escape
from typing import Annotated
from urllib.parse import urlencode

from fastapi import FastAPI, Query, Request
from fastapi.responses import HTMLResponse

from finjan.core.activity import ActivityEntry, Surface
from finjan.core.backup import BackupStatus, RestoreStatus
from finjan.core.hub import Hub

LOG_PATH = "/log"
SHOWN = 100
"""How many entries the page shows."""

_STYLE = """
body { font-family: system-ui, sans-serif; margin: 16px; background: #fff; color: #111; }
h1 { font-size: 24px; margin: 0 0 12px; }
nav { margin: 0 0 12px; line-height: 2.4; }
nav a { display: inline-block; min-height: 48px; padding: 0 12px; margin-right: 4px;
  border: 1px solid #555; border-radius: 6px; color: #111; text-decoration: none;
  line-height: 48px; }
nav a.on { background: #111; color: #fff; }
table { border-collapse: collapse; width: 100%; font-size: 16px; }
th, td { text-align: left; padding: 8px; border-bottom: 1px solid #ccc; vertical-align: top; }
td.failed { color: #8b0000; font-weight: 600; }
p.backup { margin: 0 0 12px; padding: 12px; border: 2px solid #8b0000; border-radius: 6px;
  color: #8b0000; font-weight: 600; font-size: 18px; }
"""
_WHEN = "%Y-%m-%d %H:%M UTC"


def backup_warning(status: BackupStatus | None) -> str:
    """A warning when the newest backup failed, or nothing when it worked or none ran yet."""
    run = None if status is None else status.last_run
    if status is None or run is None or run.ok:
        return ""
    last_ok = "never" if status.last_ok_at is None else status.last_ok_at.strftime(_WHEN)
    text = (
        f"The daily backup failed at {run.finished_at.strftime(_WHEN)}: {run.error} "
        f"Last good backup: {last_ok}."
    )
    return f'<p class="backup" role="alert">{escape(text)}</p>'


def restore_warning(status: RestoreStatus | None) -> str:
    """A warning when the newest restore test failed, or nothing when it passed or none ran."""
    run = None if status is None else status.last_run
    if status is None or run is None or run.ok:
        return ""
    last_ok = "never" if status.last_ok_at is None else status.last_ok_at.strftime(_WHEN)
    text = (
        f"The weekly restore test failed at {run.finished_at.strftime(_WHEN)}: {run.error} "
        f"Last pass: {last_ok}."
    )
    return f'<p class="backup" role="alert">{escape(text)}</p>'


def _link(label: str, query: dict[str, str], *, on: bool) -> str:
    href = LOG_PATH + ("?" + urlencode(query) if query else "")
    css = ' class="on"' if on else ""
    return f'<a href="{escape(href)}"{css}>{escape(label)}</a>'


def _row(entry: ActivityEntry) -> str:
    about = [
        f"recipe {entry.recipe_id}" if entry.recipe_id else "",
        f"request {entry.request_id}" if entry.request_id is not None else "",
        f"brew {entry.brew_id}" if entry.brew_id is not None else "",
        entry.detail or "",
    ]
    outcome = "done" if entry.ok else f"failed: {entry.outcome}"
    cells = [
        entry.at.strftime("%Y-%m-%d %H:%M:%S UTC"),
        entry.action.value.replace("_", " "),
        entry.profile,
        entry.source.surface.value,
        entry.source.ai.value if entry.source.ai is not None else "none",
        outcome,
        ", ".join(part for part in about if part),
    ]
    tds = "".join(f"<td>{escape(cell)}</td>" for cell in cells[:5])
    css = "" if entry.ok else ' class="failed"'
    return f"<tr>{tds}<td{css}>{escape(cells[5])}</td><td>{escape(cells[6])}</td></tr>"


def render_log(  # noqa: PLR0913 - the entries, the filters and each warning
    entries: list[ActivityEntry],
    profiles: list[str],
    profile: str | None,
    surface: Surface | None,
    backup: BackupStatus | None = None,
    *,
    restore: RestoreStatus | None = None,
) -> str:
    """The page for these entries, with the filters as they are set, and any backup or
    restore test warning."""
    keep_surface = {} if surface is None else {"surface": surface.value}
    keep_profile = {} if profile is None else {"profile": profile}
    by_profile = [_link("Everyone", keep_surface, on=profile is None)] + [
        _link(name, {"profile": name, **keep_surface}, on=name == profile) for name in profiles
    ]
    by_surface = [_link("Every surface", keep_profile, on=surface is None)] + [
        _link(each.value, {**keep_profile, "surface": each.value}, on=each is surface)
        for each in Surface
    ]
    rows = "".join(_row(entry) for entry in entries) or (
        '<tr><td colspan="7">Nothing logged yet.</td></tr>'
    )
    return (
        "<!doctype html>"
        '<html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>Finjan activity log</title><style>{_STYLE}</style></head><body>"
        "<h1>Activity log</h1>"
        f"{backup_warning(backup)}"
        f"{restore_warning(restore)}"
        f'<nav aria-label="Profile">{"".join(by_profile)}</nav>'
        f'<nav aria-label="Surface">{"".join(by_surface)}</nav>'
        "<table><thead><tr><th>When</th><th>What</th><th>Profile</th><th>Surface</th>"
        "<th>AI</th><th>Outcome</th><th>About</th></tr></thead>"
        f"<tbody>{rows}</tbody></table></body></html>"
    )


def install_log_view(app: FastAPI) -> None:
    """Serve the activity log page at :data:`LOG_PATH`."""

    @app.get(LOG_PATH, include_in_schema=False, response_class=HTMLResponse)
    def log_page(
        request: Request,
        profile: Annotated[str | None, Query(min_length=1, max_length=32)] = None,
        surface: Annotated[Surface | None, Query()] = None,
    ) -> HTMLResponse:
        hub: Hub = request.app.state.hub
        entries = hub.activity(profile=profile, surface=surface, limit=SHOWN)
        profiles = [each.id for each in hub.profiles()]
        backup = hub.backup_status()
        restore = hub.restore_status()
        return HTMLResponse(
            render_log(entries, profiles, profile, surface, backup, restore=restore)
        )
