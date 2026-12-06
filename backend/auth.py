from secrets import compare_digest
from typing import Awaitable, Callable

from fastapi import Request, Response

from .browser import (
    COOKIE_NAMES,
    SESSION,
    digest,
    effective_expiry,
    forbidden,
    unauthorized,
)
from .errors import ApiError, error_response
from .repository import connection


def authorize(request: Request) -> None:
    browser = request.app.state.browser
    settings = browser.settings
    path = request.url.path
    request.state.session = None
    if browser.enabled and request.headers.getlist("host") != [browser.host]:
        raise forbidden()
    if not path.startswith("/api/"):
        return
    auth = request.headers.getlist("authorization")
    origins = request.headers.getlist("origin")
    cookies = [
        part.strip().partition("=")
        for header in request.headers.getlist("cookie")
        for part in header.split(";")
        if part.strip().partition("=")[0] in COOKIE_NAMES
    ]
    if len(auth) > 1 or len(cookies) > 1 or (auth and cookies):
        raise unauthorized()
    if path == SESSION and request.method == "POST":
        if not browser.enabled or auth or origins != [settings.origin]:
            raise forbidden()
        if [
            v.split(";")[0].lower() for v in request.headers.getlist("content-type")
        ] != ["application/json"]:
            raise ApiError(415, "content_type", "Pairing requires JSON.")
        return
    if auth and path != SESSION:
        scheme, _, value = auth[0].partition(" ")
        if (
            scheme.lower() != "bearer"
            or not value
            or any(c.isspace() for c in value)
            or not compare_digest(value.encode(), settings.token.encode())
        ):
            raise unauthorized()
        if origins and origins != [settings.origin]:
            raise forbidden()
        return
    if not browser.enabled or not cookies or cookies[0][0] != browser.cookie:
        raise unauthorized()
    key = digest(cookies[0][2])
    write = request.method not in ("GET", "HEAD", "OPTIONS")
    if (write or origins) and origins != [settings.origin]:
        raise forbidden()
    with connection(settings.db_path) as db, db:
        passive = (
            request.method == "GET" and request.headers.get("x-opspilot-passive") == "1"
        )
        touch = not path.endswith("/events") and not passive
        if touch:
            db.execute("BEGIN IMMEDIATE")
        csrf = browser.validate(db, key, settings.operator, touch=touch)
        tokens = request.headers.getlist("x-csrf-token")
        if write and (
            len(tokens) != 1 or not compare_digest(csrf.encode(), tokens[0].encode())
        ):
            raise forbidden()
        request.state.expires_at = effective_expiry(db, key)
    request.state.session, request.state.csrf = key, csrf


async def protect_incidents(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    try:
        authorize(request)
    except ApiError as exc:
        response = error_response(exc)
    else:
        response = await call_next(request)
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
        if request.method != "DELETE" and hasattr(request.state, "expires_at"):
            response.headers["X-OpsPilot-Session-Expires"] = str(
                request.state.expires_at
            )
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; connect-src 'self'; script-src 'self'; style-src 'self'; "
        "object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
    )
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response
