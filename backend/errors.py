from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, fields: tuple[str, ...] = ()) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.fields = fields


def error_response(error: ApiError) -> JSONResponse:
    return JSONResponse(
        status_code=error.status,
        content={"error": {"code": error.code, "message": str(error), "fields": list(error.fields)}},
        headers={"WWW-Authenticate": "Bearer"} if error.status == 401 else None,
    )


async def handle_api_error(request: Request, exc: ApiError) -> JSONResponse:
    return error_response(exc)


async def handle_validation(request: Request, exc: RequestValidationError) -> JSONResponse:
    # Only known parameter names are safe to echo. Extra keys can contain secrets.
    known = {"title", "symptom", "service_id", "incident_id"}
    fields = {e["loc"][1] for e in exc.errors() if len(e["loc"]) > 1 and e["loc"][1] in known}
    return error_response(ApiError(422, "validation_error", "Invalid request.", tuple(sorted(fields))))


async def handle_http(request: Request, exc: HTTPException) -> JSONResponse:
    # FastAPI wraps undecodable JSON bytes in HTTPException, unlike invalid JSON syntax.
    if (
        exc.status_code == 400
        and isinstance(exc.__cause__, UnicodeDecodeError)
        and request.method == "POST"
        and request.url.path == "/api/v1/incidents"
    ):
        return error_response(ApiError(422, "validation_error", "Invalid request body."))
    return error_response(ApiError(exc.status_code, "http_error", "Request could not be processed."))


async def handle_internal(request: Request, exc: Exception) -> JSONResponse:
    return error_response(ApiError(500, "internal_error", "The request could not be completed."))
