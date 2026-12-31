"""The script that connects Claude Code on a computer to Finjan (#247, decision 0083).

The phone app shows one line to run on the computer, short enough to type:
``curl -s http://<the Pi>/connect | bash -s <code>``. The script swaps the one-time code
for the computer's own secret and hands it to Claude Code, so the secret never passes
through the phone and the code is never in an address.
"""

import re

from fastapi import FastAPI, Request
from fastapi.params import Depends
from fastapi.responses import PlainTextResponse

CONNECT_PATH = "/connect"

_HOST = re.compile(r"[A-Za-z0-9.-]+(:[0-9]{1,5})?")
"""What may go into the script as the hub's address: nothing a shell would act on."""

_SCRIPT = """\
# Connects Claude Code on this computer to Finjan, with a one-time code from the phone app.
main() {
  hub="@HUB@"
  case "$1" in
    [0-9][0-9][0-9][0-9][0-9][0-9]) ;;
    *) echo "Add the 6-digit code from the Finjan app at the end of the line." >&2; return 1 ;;
  esac
  if ! command -v claude >/dev/null; then
    echo "Claude Code isn't installed on this computer. Install it, then try again." >&2
    return 1
  fi
  link=$(curl -s -o /dev/null -c - -X POST "$hub/api/v1/phone/sign-in" \\
    -H 'Content-Type: application/json' -H 'Finjan-Surface: mcp' -H 'Finjan-AI: claude' \\
    -d "{\\"code\\":\\"$1\\"}" | awk '$6 == "finjan_phone" { print $7 }')
  if [ -z "$link" ]; then
    echo "That code didn't work. Make a new one in the Finjan app, then try again." >&2
    return 1
  fi
  claude mcp remove --scope user finjan </dev/null >/dev/null 2>&1
  if ! claude mcp add --transport http --scope user finjan "$hub/mcp" \\
    -H "Authorization: Bearer $link" </dev/null >/dev/null; then
    echo "Claude Code didn't take the connection. Remove this computer in the Finjan app." >&2
    return 1
  fi
  echo "Connected. Start Claude Code and ask: What's my usual coffee?"
}
main "$@"
"""


def install_connect_script(app: FastAPI, dependencies: list[Depends]) -> None:
    """Serve the script at :data:`CONNECT_PATH`, with the address the computer used."""

    @app.get(
        CONNECT_PATH,
        include_in_schema=False,
        response_class=PlainTextResponse,
        dependencies=dependencies,
    )
    def connect_script(request: Request) -> PlainTextResponse:
        host = request.headers.get("host", "")
        if not _HOST.fullmatch(host):
            return PlainTextResponse("That isn't an address Finjan can use.\n", 400)
        return PlainTextResponse(_SCRIPT.replace("@HUB@", f"{request.url.scheme}://{host}"))
