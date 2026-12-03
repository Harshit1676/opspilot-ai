from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException

from .api import router
from .auth import protect_incidents
from .config import Settings
from .errors import handle_api_error, handle_http, handle_internal, handle_validation, ApiError
from .repository import IncidentRepository
from .investigator import Investigator
from .mcp_client import DiagnosticClient


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build a configured app. Database initialization occurs once per startup."""
    settings = settings or Settings.from_env()
    repo = IncidentRepository(settings.db_path)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        repo.initialize()
        yield

    app = FastAPI(title="OpsPilot AI", lifespan=lifespan)
    app.state.settings = settings
    app.state.repository = repo
    app.state.investigator = Investigator(DiagnosticClient())
    app.middleware("http")(protect_incidents)
    app.add_exception_handler(ApiError, handle_api_error)
    app.add_exception_handler(RequestValidationError, handle_validation)
    app.add_exception_handler(HTTPException, handle_http)
    app.add_exception_handler(Exception, handle_internal)
    app.include_router(router)
    return app
