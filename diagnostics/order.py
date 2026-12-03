import os
from datetime import UTC, datetime
from typing import Literal

from fastapi import FastAPI

from .contracts import Health


def create_app(fixture: Literal["healthy", "unhealthy"] = "unhealthy") -> FastAPI:
    """Fix the synthetic condition at startup. The service exposes one GET route."""
    if fixture not in ("healthy", "unhealthy"):
        raise ValueError("Unknown health fixture")
    app = FastAPI(openapi_url=None)

    @app.get("/health")
    def health() -> Health:
        return Health(service_id="order-service", status=fixture, observed_at=datetime.now(UTC))

    return app


def from_env() -> FastAPI:
    return create_app(os.environ.get("ORDER_FIXTURE", "unhealthy"))
