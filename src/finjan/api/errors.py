"""Turn every error into the API's one format (NFR-25).

A :class:`~finjan.core.errors.CoreError` keeps its code and message. A request
that doesn't match the models, an unknown address and an unexpected failure
get their own codes. Nothing else ever reaches a client: no tracebacks and no
framework error shapes.
"""

import logging
from collections.abc import Mapping, Sequence
from http import HTTPStatus
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from finjan.api.models import ErrorBody, ErrorField, ErrorResponse
from finjan.core.errors import CoreError, ErrorCode, FieldProblem

log = logging.getLogger(__name__)

HTTP_STATUS: dict[ErrorCode, HTTPStatus] = {
    ErrorCode.RECIPE_OUTSIDE_LIMITS: HTTPStatus.UNPROCESSABLE_ENTITY,
    ErrorCode.RECIPE_NOT_BREWABLE: HTTPStatus.CONFLICT,
    ErrorCode.RECIPE_NOT_FOUND: HTTPStatus.NOT_FOUND,
    ErrorCode.RECIPE_VERSION_NOT_FOUND: HTTPStatus.NOT_FOUND,
    ErrorCode.NOT_ON_STANDBY: HTTPStatus.CONFLICT,
    ErrorCode.MACHINE_HELD: HTTPStatus.CONFLICT,
    ErrorCode.LOW_WATER: HTTPStatus.CONFLICT,
    ErrorCode.LOW_WATER_WARNING: HTTPStatus.CONFLICT,
    ErrorCode.SYNC_FAILED: HTTPStatus.BAD_GATEWAY,
    ErrorCode.BREW_REQUEST_NOT_FOUND: HTTPStatus.NOT_FOUND,
    ErrorCode.NOT_YOUR_BREW_REQUEST: HTTPStatus.FORBIDDEN,
    ErrorCode.BREW_REQUEST_NOT_WAITING: HTTPStatus.CONFLICT,
    ErrorCode.MACHINE_UNAVAILABLE: HTTPStatus.SERVICE_UNAVAILABLE,
    ErrorCode.MACHINE_BUSY: HTTPStatus.CONFLICT,
    ErrorCode.MACHINE_REFUSED: HTTPStatus.CONFLICT,
    ErrorCode.MACHINE_NO_REPLY: HTTPStatus.GATEWAY_TIMEOUT,
    ErrorCode.RECIPE_NOT_SUPPORTED: HTTPStatus.UNPROCESSABLE_ENTITY,
    ErrorCode.NOT_READY: HTTPStatus.CONFLICT,
    ErrorCode.DRIVER_ERROR: HTTPStatus.BAD_GATEWAY,
    ErrorCode.IDEMPOTENCY_KEY_REUSED: HTTPStatus.UNPROCESSABLE_ENTITY,
    ErrorCode.BREW_NOT_FOUND: HTTPStatus.NOT_FOUND,
    ErrorCode.PROFILE_NOT_FOUND: HTTPStatus.NOT_FOUND,
    ErrorCode.PROFILE_KEEPS_NOTHING: HTTPStatus.CONFLICT,
    ErrorCode.INVALID_ACTIVITY_SOURCE: HTTPStatus.UNPROCESSABLE_ENTITY,
    ErrorCode.NO_XBLOOM_ACCOUNT: HTTPStatus.CONFLICT,
    ErrorCode.READY_CHECK_NEEDS_A_PERSON: HTTPStatus.FORBIDDEN,
    ErrorCode.READY_CHECK_NOT_ASKED: HTTPStatus.CONFLICT,
    ErrorCode.PHONE_NOT_SIGNED_IN: HTTPStatus.UNAUTHORIZED,
    ErrorCode.SIGN_IN_CODE_WRONG: HTTPStatus.FORBIDDEN,
    ErrorCode.PHONE_NOT_FOUND: HTTPStatus.NOT_FOUND,
    ErrorCode.PI_ONLY: HTTPStatus.FORBIDDEN,
    ErrorCode.NOT_OVER_TAILSCALE: HTTPStatus.FORBIDDEN,
    ErrorCode.NO_USUAL: HTTPStatus.CONFLICT,
    ErrorCode.BREW_NOT_RUNNING: HTTPStatus.CONFLICT,
    ErrorCode.NOT_YOUR_BREW_TO_STOP: HTTPStatus.FORBIDDEN,
    ErrorCode.BREW_NOT_STOPPED: HTTPStatus.BAD_GATEWAY,
    ErrorCode.BEAN_BAG_NOT_FOUND: HTTPStatus.NOT_FOUND,
    ErrorCode.BEAN_BAG_INVALID: HTTPStatus.UNPROCESSABLE_ENTITY,
    ErrorCode.CARE_INVALID: HTTPStatus.UNPROCESSABLE_ENTITY,
    ErrorCode.SUPPLY_CHANGED: HTTPStatus.CONFLICT,
    ErrorCode.WATER_NOT_FOUND: HTTPStatus.NOT_FOUND,
    ErrorCode.WATER_INVALID: HTTPStatus.UNPROCESSABLE_ENTITY,
    ErrorCode.BREW_NOT_RATEABLE: HTTPStatus.CONFLICT,
    ErrorCode.NOT_YOUR_BREW: HTTPStatus.FORBIDDEN,
    ErrorCode.RATING_OUT_OF_RANGE: HTTPStatus.UNPROCESSABLE_ENTITY,
    ErrorCode.SHARE_LINK_INVALID: HTTPStatus.UNPROCESSABLE_ENTITY,
    ErrorCode.SHARED_RECIPE_NOT_FOUND: HTTPStatus.NOT_FOUND,
    ErrorCode.XBLOOM_UNAVAILABLE: HTTPStatus.BAD_GATEWAY,
    ErrorCode.QR_CODE_UNREADABLE: HTTPStatus.UNPROCESSABLE_ENTITY,
    ErrorCode.SHARED_RECIPE_UNREADABLE: HTTPStatus.UNPROCESSABLE_ENTITY,
    ErrorCode.NOT_ON_GUEST_MENU: HTTPStatus.NOT_FOUND,
    ErrorCode.GUEST_MENU_FULL: HTTPStatus.CONFLICT,
    ErrorCode.OWNER_ONLY: HTTPStatus.FORBIDDEN,
    ErrorCode.OWNER_SETUP_INVALID: HTTPStatus.UNPROCESSABLE_ENTITY,
    ErrorCode.TASTE_NOTE_NOT_FOUND: HTTPStatus.NOT_FOUND,
    ErrorCode.TASTE_NOTE_INVALID: HTTPStatus.UNPROCESSABLE_ENTITY,
    ErrorCode.CONFIRM_NEEDED: HTTPStatus.FORBIDDEN,
    ErrorCode.CARD_CLOSED: HTTPStatus.CONFLICT,
    ErrorCode.UNDO_TOO_LATE: HTTPStatus.CONFLICT,
    ErrorCode.DIAL_IN_NOT_NOW: HTTPStatus.CONFLICT,
    ErrorCode.BLIND_TEST_NOT_NOW: HTTPStatus.CONFLICT,
    ErrorCode.RINSE_NOT_NOW: HTTPStatus.CONFLICT,
    ErrorCode.RECIPE_CHANGED: HTTPStatus.CONFLICT,
    ErrorCode.SENT_RECIPE_GONE: HTTPStatus.CONFLICT,
    ErrorCode.AI_NOT_CONNECTED: HTTPStatus.CONFLICT,
    ErrorCode.AI_KEY_REFUSED: HTTPStatus.UNPROCESSABLE_ENTITY,
    ErrorCode.AI_LIMIT_REACHED: HTTPStatus.BAD_GATEWAY,
    ErrorCode.AI_UNAVAILABLE: HTTPStatus.BAD_GATEWAY,
    ErrorCode.INVALID_REQUEST: HTTPStatus.UNPROCESSABLE_ENTITY,
    ErrorCode.NOT_FOUND: HTTPStatus.NOT_FOUND,
    ErrorCode.METHOD_NOT_ALLOWED: HTTPStatus.METHOD_NOT_ALLOWED,
    ErrorCode.INTERNAL_ERROR: HTTPStatus.INTERNAL_SERVER_ERROR,
}
"""The HTTP status for each code. A test checks every code has one."""

_INTERNAL_MESSAGE = "Something went wrong in the hub. The details are in the hub's log."


def error_response(
    code: ErrorCode,
    message: str,
    details: Sequence[str] = (),
    headers: Mapping[str, str] | None = None,
    fields: Sequence[FieldProblem] = (),
) -> JSONResponse:
    """The JSON response for one error, with the status its code maps to."""
    body = ErrorResponse(
        error=ErrorBody(
            code=code,
            message=message,
            details=list(details),
            fields=[ErrorField(field=found.field, message=found.message) for found in fields],
        )
    )
    return JSONResponse(
        status_code=HTTP_STATUS[code],
        # `fields` is left out when no field is named, so other errors keep their shape.
        content=body.model_dump(mode="json", exclude_defaults=True),
        headers=headers,
    )


def documented(*codes: ErrorCode) -> dict[int | str, dict[str, Any]]:
    """The ``responses`` entry of a route for the error codes it can return.

    Every route can also return ``internal_error``, so it is always listed.
    """
    by_status: dict[HTTPStatus, list[ErrorCode]] = {}
    for code in (*codes, ErrorCode.INTERNAL_ERROR):
        by_status.setdefault(HTTP_STATUS[code], []).append(code)
    return {
        int(status): {
            "model": ErrorResponse,
            "description": f"{status.phrase}. Codes: " + ", ".join(f"`{c}`" for c in found),
        }
        for status, found in sorted(by_status.items())
    }


async def _core_error(_request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, CoreError)  # noqa: S101 - registered for CoreError only
    return error_response(exc.code, exc.message, exc.details, fields=exc.fields)


async def _invalid_request(_request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)  # noqa: S101 - registered for it only
    details = []
    fields = []
    for problem in exc.errors():
        loc = tuple(str(part) for part in problem.get("loc", ()))
        message = str(problem.get("msg", "invalid"))
        details.append(f"{'.'.join(loc)}: {message}")
        # A field of the body, such as dose_g or pours.0.water_ml, for a screen to show (#42).
        if len(loc) > 1 and loc[0] == "body":
            fields.append(FieldProblem(field=_body_field(loc[1:]), message=message))
    return error_response(
        ErrorCode.INVALID_REQUEST,
        "The request doesn't match what the API expects.",
        details,
        fields=fields,
    )


def _body_field(loc: tuple[str, ...]) -> str:
    """The field's path in the body, without the type names a union adds to it.

    A union such as a temperature's number or setting adds a step per type it
    tried (``float``, ``enum``); a screen wants only the field.
    """
    kept = [part for part in loc if not part.startswith(("float", "int", "enum", "literal["))]
    return ".".join(kept)


async def _http_error(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, StarletteHTTPException)  # noqa: S101 - registered for it only
    if exc.status_code == HTTPStatus.METHOD_NOT_ALLOWED:
        return error_response(
            ErrorCode.METHOD_NOT_ALLOWED,
            f"{request.url.path} doesn't take {request.method}.",
            headers=exc.headers,
        )
    if exc.status_code == HTTPStatus.NOT_FOUND:
        return error_response(ErrorCode.NOT_FOUND, f"There is nothing at {request.url.path}.")
    log.error("Unexpected HTTP error %s on %s", exc.status_code, request.url.path)
    return error_response(ErrorCode.INTERNAL_ERROR, _INTERNAL_MESSAGE)


async def _unexpected(request: Request, exc: Exception) -> JSONResponse:
    log.error("Unexpected error on %s %s", request.method, request.url.path, exc_info=exc)
    return error_response(ErrorCode.INTERNAL_ERROR, _INTERNAL_MESSAGE)


def install_error_handlers(app: FastAPI) -> None:
    """Make every error from ``app`` use the one format."""
    app.add_exception_handler(CoreError, _core_error)
    app.add_exception_handler(RequestValidationError, _invalid_request)
    app.add_exception_handler(StarletteHTTPException, _http_error)
    app.add_exception_handler(Exception, _unexpected)
