"""The Phones page on the Pi (#30, Q-12): sign a phone in, or sign one out.

``/phones`` lists each profile that keeps data with a "Make a sign-in code"
button, and every signed-in phone with a "Sign out" button. A code shows once,
large, on the page that made it, and never goes in an address. It is one
server-made page with no scripts and no form fields, so it works by touch alone
in the Pi's browser, offline. It answers only the Pi itself, and calls the same
core actions as the ``/api/v1/phones`` routes. It stays out of the OpenAPI document.

The page is in English or Arabic, right to left (#31): it follows the language
of Hakim's profile, the owner who looks after the phones, as the touchscreen does
until tapping your name on the Pi (#32). See decision 0029.
"""

from datetime import datetime
from html import escape
from typing import Annotated

from fastapi import Depends, FastAPI, Path, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from finjan.core.activity import ActivitySource, Surface
from finjan.core.hub import Hub
from finjan.core.phones import Phone, SignInCode, require_the_pi
from finjan.core.profiles import HAKIM, Language, Profile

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
  min-width: var(--touch-target); padding: 0 20px; margin-block: 4px; margin-inline: 0 8px;
  border: 2px solid #111; border-radius: 10px; background: #fff; color: #111;
  font: inherit; line-height: 60px; text-decoration: none; }
.button:active { background: #111; color: #fff; }
.code { font-size: 64px; font-weight: 700; letter-spacing: 12px; margin: 8px 0; }
ul { list-style: none; padding: 0; margin: 0; }
li { padding: 8px 0; border-bottom: 1px solid #ccc; }
"""


TEXT: dict[Language, dict[str, str]] = {
    Language.ENGLISH: {
        "title": "Finjan phones",
        "heading": "Phones",
        "back": "Back to brewing",
        "code_for": "Code for {name}",
        "code_note": (
            "On the phone, open Finjan from the Home Screen and type this code. "
            "It works once, until {until}."
        ),
        "sign_in_heading": "Sign in a phone",
        "sign_in_note": "Tap a name to show a one-time code for that person's iPhone.",
        "sign_in_button": "Sign in {name}'s phone",
        "signed_in_heading": "Signed-in phones",
        "signed_in_note": (
            "Sign out a phone that is lost, sold or replaced. It needs a new code to come back."
        ),
        "phone_row": "{name}'s phone, signed in {signed_in}, last opened {last_seen}",
        "computer_row": "{name}'s computer with {ai}, connected {signed_in}, last used {last_seen}",
        "sign_out": "Sign out",
        "no_phones": "No phone is signed in yet.",
        "when": "%d %b %Y, %H:%M UTC",
    },
    Language.ARABIC: {
        "title": "هواتف فنجان",
        "heading": "الهواتف",
        "back": "العودة إلى التحضير",
        "code_for": "رمز {name}",
        "code_note": (
            "على الهاتف، افتح فنجان من الشاشة الرئيسية واكتب هذا الرمز. "
            "يعمل مرة واحدة، حتى {until}."
        ),
        "sign_in_heading": "سجّل دخول هاتف",
        "sign_in_note": "اضغط على اسم لعرض رمز يُستخدم مرة واحدة لهاتف ذلك الشخص.",
        "sign_in_button": "سجّل دخول هاتف {name}",
        "signed_in_heading": "الهواتف المسجّلة الدخول",
        "signed_in_note": ("سجّل خروج هاتف ضاع أو بِيع أو استُبدل. سيحتاج إلى رمز جديد ليعود."),
        "phone_row": "هاتف {name}، سُجّل دخوله {signed_in}، وآخر فتح له {last_seen}",
        "computer_row": "حاسوب {name} مع {ai}، وُصل {signed_in}، وآخر استخدام له {last_seen}",
        "sign_out": "تسجيل الخروج",
        "no_phones": "لا يوجد هاتف مسجّل الدخول بعد.",
        # Western digits, as on the touchscreen.
        "when": "%Y-%m-%d، %H:%M UTC",
    },
}
"""Every word on the page, in English and Arabic. A test checks both have every key."""


def page_language(profiles: list[Profile]) -> Language:
    """The page's language: Hakim's, as the touchscreen shows until #32."""
    for profile in profiles:
        if profile.id == HAKIM:
            return profile.language
    return Language.ENGLISH


def _when(moment: datetime, text: dict[str, str]) -> str:
    return moment.strftime(text["when"])


def _button(action: str, label: str) -> str:
    return (
        f'<form method="post" action="{escape(action)}">'
        f'<button class="button" type="submit">{escape(label)}</button></form>'
    )


def render_phones(
    profiles: list[Profile],
    phones: list[Phone],
    made: SignInCode | None = None,
    language: Language = Language.ENGLISH,
) -> str:
    """The Phones page, with the code just made at the top when there is one."""
    text = TEXT[language]
    names = {profile.id: profile.name for profile in profiles}

    def name(profile_id: str) -> str:
        shown = escape(names.get(profile_id, profile_id))
        # A profile's name keeps its own direction inside an Arabic sentence.
        return f"<bdi>{shown}</bdi>" if language is Language.ARABIC else shown

    top = ""
    if made is not None:
        top = (
            '<section aria-live="polite">'
            f"<h2>{text['code_for'].format(name=name(made.profile))}</h2>"
            f'<p class="code">{escape(made.code)}</p>'
            f"<p>{text['code_note'].format(until=escape(_when(made.expires_at, text)))}</p>"
            "</section>"
        )
    makers = "".join(
        _button(
            f"{PHONES_PATH}/code/{profile.id}",
            text["sign_in_button"].format(name=profile.name),
        )
        for profile in profiles
        if profile.keeps_data
    )
    rows = (
        "".join(
            "<li>"
            + text["computer_row" if phone.ai else "phone_row"].format(
                name=name(phone.profile),
                ai=(phone.ai or "").capitalize(),
                signed_in=escape(_when(phone.signed_in_at, text)),
                last_seen=escape(_when(phone.last_seen_at, text)),
            )
            + f" {_button(f'{PHONES_PATH}/{phone.id}/sign-out', text['sign_out'])}</li>"
            for phone in phones
        )
        or f"<li>{text['no_phones']}</li>"
    )
    direction = "rtl" if language is Language.ARABIC else "ltr"
    return (
        "<!doctype html>"
        f'<html lang="{language.value}" dir="{direction}"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>{text['title']}</title><style>{_STYLE}</style></head><body>"
        f"<h1>{text['heading']}</h1>"
        f'<p><a class="button" href="/screen/">{text["back"]}</a></p>'
        f"{top}"
        f"<h2>{text['sign_in_heading']}</h2>"
        f"<p>{text['sign_in_note']}</p>"
        f"<p>{makers}</p>"
        f"<h2>{text['signed_in_heading']}</h2>"
        f"<p>{text['signed_in_note']}</p>"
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
        profiles = hub.profiles()
        return HTMLResponse(render_phones(profiles, hub.phones(), language=page_language(profiles)))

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
        profiles = hub.profiles()
        # The code is on this page only: never in an address, never cached.
        return HTMLResponse(
            render_phones(profiles, hub.phones(), made, page_language(profiles)),
            headers={"Cache-Control": "no-store"},
        )

    @app.post(f"{PHONES_PATH}/{{phone_id}}/sign-out", include_in_schema=False, dependencies=pi_only)
    def sign_out(request: Request, phone_id: Annotated[int, Path(ge=1)]) -> RedirectResponse:
        hub_of(request).remove_phone(phone_id, source=FROM_THE_PI)
        return RedirectResponse(PHONES_PATH, status_code=303)
