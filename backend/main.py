from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import UUID

from fastapi import Depends, FastAPI
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException
from starlette.responses import FileResponse
from starlette.staticfiles import StaticFiles

from .api import router
from .browser import Browser, router as session_router
from .dashboard import router as dashboard_router
from .recovery_api import router as recovery_router
from .recovery_executor import Recovery
from .auth import protect_incidents
from .config import Settings
from .errors import handle_api_error, handle_http, handle_internal, handle_validation, ApiError
from .repository import IncidentRepository
from .investigator import Investigator
from .mcp_client import DiagnosticClient
from .ollama import Ollama
from .shutdown import Shutdown, admit


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build a configured app. Database initialization occurs once per startup."""
    settings = settings or Settings.from_env()
    repo = IncidentRepository(settings.db_path)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        repo.initialize()
        if app.state.recovery is not None:
            await app.state.recovery.resume()
        yield

    app = FastAPI(title="OpsPilot AI", lifespan=lifespan,
                  dependencies=[Depends(admit, scope="request")])
    app.state.shutdown = Shutdown()
    app.state.settings = settings
    app.state.browser = Browser(settings)
    app.state.stream_count = 0
    app.state.repository = repo
    app.state.local_adapter = Ollama(settings.local_model, model=settings.model_tag)
    app.state.investigator = Investigator(DiagnosticClient(), model=app.state.local_adapter)
    app.middleware("http")(protect_incidents)
    app.add_exception_handler(ApiError, handle_api_error)
    app.add_exception_handler(RequestValidationError, handle_validation)
    app.add_exception_handler(HTTPException, handle_http)
    app.add_exception_handler(Exception, handle_internal)
    app.state.recovery = Recovery.configured(settings)
    app.include_router(router)
    app.include_router(recovery_router)
    app.include_router(session_router)
    app.include_router(dashboard_router)
    dist = Path(__file__).resolve().parents[1] / "frontend" / "dist"
    if app.state.browser.enabled and (dist / "index.html").is_file():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

        @app.get("/", include_in_schema=False)
        def dashboard_index() -> FileResponse:
            return FileResponse(dist / "index.html", headers={"Cache-Control": "no-store"})

        @app.get("/incidents/{incident_id}", include_in_schema=False)
        def incident_page(incident_id: UUID) -> FileResponse:
            return dashboard_index()
    return app
