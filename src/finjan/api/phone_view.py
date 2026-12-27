"""The Phones page on the Pi (#30, Q-12): sign a phone in, or sign one out.

``/phones`` lists each profile that keeps data with a "Make a sign-in code"
button, and every signed-in phone with a "Sign out" button. A code shows once,
large, on the page that made it, and never goes in an address. It is one
server-made page with no scripts and no form fields, so it works by touch alone
in the Pi's browser, offline. It answers only the Pi itself, and calls the same
core actions as the ``/api/v1/phones`` routes. It stays out of the OpenAPI document.
"""

from datetime import datetime
from html import escape
from typing import Annotated

from fastapi import Depends, FastAPI, Path, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from finjan.core.activity import ActivitySource, Surface
from finjan.core.hub import Hub
from finjan.core.phones import Phone, SignInCode, require_the_pi
from finjan.core.profiles import Profile

PHONES_PATH = "/phones"
FROM_THE_PI = ActivitySource(Surface.PI)
"""The page is on the Pi's touchscreen, so its actions come from the Pi."""

_STYLE = """
:root { --touch-target: 64px; }
body { font-family: system-ui, sans-serif; margin: 16px; background: #fff; color: #111;
  font-size: 20px; touch-action: manipulation; }
h1 { font-size: 28px; margin: 0 0 12px; }
h2 { font-size: 22px; margin: 24px 0 8px; }
p { margin: 8px 0; }
form { display: inline; margin: 0; }
.button { display: inline-block; min-height: var(--touch-target);
  min-width: var(--touch-target); padding: 0 20px; margin: 4px 8px 4px 0;
  border: 2px solid #111; border-radius: 10px; background: #fff; color: #111;
  font: inherit; line-height: 60px; text-decoration: none; }
.button:active { background: #111; color: #fff; }
.code { font-size: 64px; font-weight: 700; letter-spacing: 12px; margin: 8px 0; }
ul { list-style: none; padding: 0; margin: 0; }
li { padding: 8px 0; border-bottom: 1px solid #ccc; }
"""


def _when(moment: datetime) -> str:
    return moment.strftime("%d %b %Y, %H:%M UTC")


def _button(action: str, label: str) -> str:
    return (
        f'<form method="post" action="{escape(action)}">'
        f'<button class="button" type="submit">{escape(label)}</button></form>'
    )


def render_phones(
    profiles: list[Profile], phones: list[Phone], made: SignInCode | None = None
) -> str:
    """The Phones page, with the code just made at the top when there is one."""
    names = {profile.id: profile.name for profile in profiles}
    top = ""
    if made is not None:
        top = (
            '<section aria-live="polite">'
            f"<h2>Code for {escape(names.get(made.profile, made.profile))}</h2>"
            f'<p class="code">{escape(made.code)}</p>'
            "<p>On the phone, open Finjan from the Home Screen and type this code. "
            f"It works once, until {escape(_when(made.expires_at))}.</p></section>"
        )
    makers = "".join(
        _button(f"{PHONES_PATH}/code/{profile.id}", f"Sign in {profile.name}'s phone")
        for profile in profiles
        if profile.keeps_data
    )
    rows = (
        "".join(
            f"<li>{escape(names.get(phone.profile, phone.profile))}'s phone, signed in "
            f"{escape(_when(phone.signed_in_at))}, last opened {escape(_when(phone.last_seen_at))} "
            f"{_button(f'{PHONES_PATH}/{phone.id}/sign-out', 'Sign out')}</li>"
            for phone in phones
        )
        or "<li>No phone is signed in yet.</li>"
    )
    return (
        "<!doctype html>"
        '<html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>Finjan phones</title><style>{_STYLE}</style></head><body>"
        "<h1>Phones</h1>"
        '<p><a class="button" href="/screen/">Back to brewing</a></p>'
        f"{top}"
        "<h2>Sign in a phone</h2>"
        "<p>Tap a name to show a one-time code for that person's iPhone.</p>"
        f"<p>{makers}</p>"
        "<h2>Signed-in phones</h2>"
        "<p>Sign out a phone that is lost, sold or replaced. It needs a new code to come back.</p>"
        f"<ul>{rows}</ul></body></html>"
    )


def _only_the_pi(request: Request) -> None:
    require_the_pi(None if request.client is None else request.client.host)


def install_phone_view(app: FastAPI) -> None:
    """Serve the Phones page at :data:`PHONES_PATH`, for the Pi itself only."""
    pi_only = [Depends(_only_the_pi)]

    def hub_of(request: Request) -> Hub:
        hub: Hub = request.app.state.hub
        return hub

    @app.get(
        PHONES_PATH, include_in_schema=False, response_class=HTMLResponse, dependencies=pi_only
    )
    def phones_page(request: Request) -> HTMLResponse:
        hub = hub_of(request)
        return HTMLResponse(render_phones(hub.profiles(), hub.phones()))

    @app.post(
        f"{PHONES_PATH}/code/{{profile_id}}",
        include_in_schema=False,
        response_class=HTMLResponse,
        dependencies=pi_only,
    )
    def make_code(
        request: Request,
        profile_id: Annotated[str, Path(min_length=1, max_length=32)],
    ) -> HTMLResponse:
        hub = hub_of(request)
        made = hub.make_phone_code(profile_id, source=FROM_THE_PI)
        # The code is on this page only: never in an address, never cached.
        return HTMLResponse(
            render_phones(hub.profiles(), hub.phones(), made),
            headers={"Cache-Control": "no-store"},
        )

    @app.post(f"{PHONES_PATH}/{{phone_id}}/sign-out", include_in_schema=False, dependencies=pi_only)
    def sign_out(request: Request, phone_id: Annotated[int, Path(ge=1)]) -> RedirectResponse:
        hub_of(request).remove_phone(phone_id, source=FROM_THE_PI)
        return RedirectResponse(PHONES_PATH, status_code=303)
