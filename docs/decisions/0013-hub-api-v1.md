# 0013: Hub API v1 is FastAPI under /api/v1, with one error format and the OpenAPI document in the repo

- Status: Accepted. The port, the machine setting and the entry point's place are working defaults
- Date: 27 Dec 2026
- Ticket: #18. Spec: FR-48, NFR-25, NFR-24

## Decision

- **FastAPI with uvicorn**, pinned to a minor version (`fastapi>=0.168,<0.169`, `uvicorn>=0.58,<0.59`). The spec leaves the framework to the build. FastAPI's models are pydantic, so every request and response is a typed model, and it writes the OpenAPI 3.1 document from the code.
- Every route is under **`/api/v1`**. The document is served at `/api/v1/openapi.json` and **kept in the repo at [docs/api/openapi.json](../api/openapi.json)**. `make openapi` writes it; a test fails if the file and the code differ. The docs pages are off, because they load scripts from the web and the Pi may be offline.
- **One error format** for every error: `{"error": {"code", "message", "details"}}`. `code` is a stable `ErrorCode` from `finjan.core.errors`, `message` is plain words for a person, and `details` lists extra lines, such as each limit a recipe failed. Core errors carry their code: `recipe_outside_limits`, `recipe_not_brewable`, `recipe_not_found`, `not_on_standby`, `machine_held`, `low_water` and `sync_failed`. The API adds `invalid_request`, `not_found`, `method_not_allowed` and `internal_error`. Each code maps to one HTTP status in `finjan.api.errors.HTTP_STATUS`, and an unexpected failure never shows its traceback or text to a client.
- A code never changes meaning once released. A new problem gets a new code.
- **The API calls only `finjan.core.hub.Hub`**, one class with the actions every surface uses. The MCP server will call the same class (stage 4), so no rule is written twice.
- The first endpoints: `GET /health`, `GET /machine` (connected, firmware, busy), `GET /recipes`, `GET /recipes/{recipe_id}` and `POST /recipes/sync`. A recipe's id is its id in the xBloom account. Numbers the account gave that aren't numbers come back as `null`, and settings Finjan can't read come back as the account's own text, so a not-brewable recipe still shows why.
- **Machine status** comes from the driver's last known state (`DriverMachineStatus`), so asking never connects to the machine: connected while the link is up, the firmware read on the last connect, and busy while the machine says it is. Core reads it through `MachineStatusSource`, so the queue (#17) can add its own busy state without changing the API.
- **Which machine** the entry point drives comes from `FINJAN_MACHINE`: `simulator` serves the simulated xBloom Studio (decision 0009), for trying the API with no machine; unset or `none` reports no machine (`NoMachineDriver`: not connected, not busy). `xbloom` drives the real machine over Bluetooth (#162), found by the name it advertises, from `FINJAN_BLUETOOTH_NAME`; with no name the hub stops with exit code 78. Nothing connects at start: the driver opens the link when something needs the machine (decision 0008). On the Pi the hub's user reaches BlueZ over the system D-Bus, as a member of the `bluetooth` group. Any other value stops the hub with exit code 78.
- **Contract tests** start the API with uvicorn on a free local port, call every documented operation over HTTP, and check each status is listed in the document and each body matches its schema. Every model forbids extra fields, so a field the document doesn't list fails the test. A test also fails if a documented operation or error status has no case.
- **The entry point** is `finjan.main` (the `finjan-hub` command). It loads the secrets with `load_secrets_or_exit` and turns on log redaction before anything else runs (decision 0007), opens and migrates the database, builds the recipe sync with the real `XBloomAccount`, and serves the API. While the API runs it also runs the 30-minute sync timer (decision 0010).
- `finjan.main` sits **above the four layers**: it only puts them together and holds no rules. It is the one place outside core that imports the driver, to build the xBloom account, because core can't import xbloom-py, even indirectly. Nothing imports `finjan.main`; the layer check keeps it on top.
- The API listens on **127.0.0.1:8000** by default, so only the Pi reaches it until Tailscale is set up in stage 2 (#29). `FINJAN_HOST` and `FINJAN_PORT` change it; a bad port stops the hub with exit code 78.
- The layer check's "only core imports the driver" and "only core reads secrets" rules now allow **indirect** imports. The API calls core and core calls the driver and reads the secrets; that chain is the design. The API and the MCP server still may not import the driver or the secrets package themselves, and xbloom-py still may not reach core, the API or the MCP server even indirectly. A new rule keeps the web framework (FastAPI, Starlette, uvicorn) out of core and the driver.

## Why

- FastAPI writes the document from the same models the routes return, so the document and the code can't drift apart silently, and the test catches it when someone forgets `make openapi`.
- A stable code lets a screen or a script act on an error, such as asking the person to go back to the home screen on `not_on_standby` (NFR-22), without reading the message.
- Checking the running server, not just the app in-process, tests what the touchscreen and the iPhone will actually get.
- The entry point has to build the real xBloom account, which only the driver may import, and it has to serve the API, which core may not import. A small module above all four layers is the one place that can do both without bending the layers.

## Tests

- `tests/test_api_contract.py`: the running API against `docs/api/openapi.json`, and the document against the code.
- `tests/test_api.py`: each core error's code, message and status; invalid requests, unknown addresses, wrong methods and unexpected failures; times in UTC; the sync timer runs while the API runs.
- `tests/test_hub.py`: the core actions. `tests/test_main.py`: the entry point loads the secrets and redaction first and stops with exit code 78 on a bad secrets file or port.
- All values are fake. Nothing reaches xBloom or a machine.

## What follows

- **Manual call of each endpoint against the simulator** (#18 "How to test"): every endpoint was called over HTTP on a server with the simulator and a fake account while building this. On the Pi, `FINJAN_MACHINE=simulator finjan-hub` does the same with the real secrets file; its sync uses the real login.
- The real machine (#162) is wired in but has only run over the simulated link. The first connect and brews on Hakim's machine follow [docs/setup.md](../setup.md#connecting-the-real-xbloom-studio), then #22.
- #17's queue adds its busy state to the machine status. #19 maps the brew failures (`BrewFailure`: not on standby, low water, held) to the core error codes here, so a surface sees `not_on_standby`, `low_water` and `machine_held`.
- #19 adds brew, queue and history endpoints, with idempotency keys, on the same models and error format.
- #21's systemd unit runs `finjan-hub` with `RestartPreventExitStatus=78`.
- #29 (stage 2) decides whether the API listens on the tailnet address.
