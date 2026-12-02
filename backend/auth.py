from secrets import compare_digest
from typing import Awaitable, Callable

from fastapi import Request, Response

from .errors import ApiError, error_response


async def protect_incidents(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
    """Authenticate incident paths before FastAPI attempts to parse the body."""
    path = request.url.path
    if path == "/api/v1/incidents" or path.startswith("/api/v1/incidents/"):
        settings = request.app.state.settings
        headers = request.headers.getlist("authorization")
        scheme, _, supplied = (headers[0] if len(headers) == 1 else "").partition(" ")
        if (scheme.lower() != "bearer" or not supplied or any(c.isspace() for c in supplied)
                or not compare_digest(supplied.encode(), settings.token.encode())):
            return error_response(ApiError(401, "unauthenticated", "Valid bearer authentication required."))
        origins = request.headers.getlist("origin")
        if origins and (not settings.origin or origins != [settings.origin]):
            return error_response(ApiError(403, "forbidden", "Origin is not allowed."))
    return await call_next(request)
