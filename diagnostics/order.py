import os
from datetime import UTC, datetime
from typing import Literal

from fastapi import FastAPI, Query

from .contracts import Event, Health, MAX_EVENTS, RecentEvents


Fixture = Literal["healthy", "unhealthy", "database-fault", "ambiguous"]


def create_app(fixture: Fixture = "unhealthy") -> FastAPI:
    """Fix the synthetic condition at startup. The service exposes one GET route."""
    if fixture not in ("healthy", "unhealthy", "database-fault", "ambiguous"):
        raise ValueError("Unknown health fixture")
    app = FastAPI(openapi_url=None)

    @app.get("/health")
    def health() -> Health:
        status = "healthy" if fixture == "healthy" else "unhealthy"
        return Health(service_id="order-service", status=status, observed_at=datetime.now(UTC))

    # Synthetic events represent the current minute's sample. Re-reading it preserves IDs.
    @app.get("/events")
    def recent_events(limit: int = Query(ge=1, le=MAX_EVENTS)) -> RecentEvents:
        sampled = datetime.now(UTC).replace(second=0, microsecond=0)
        codes = {
            "database-fault": ["database_unreachable"],
            "ambiguous": ["request_delayed"],
            "unhealthy": ["request_delayed"],
            "healthy": ["database_ok"],
        }
        events = [
            Event(event_id=f"{fixture}-{int(sampled.timestamp())}-{index}", observed_at=sampled,
                  service_id="order-service", code=code)
            for index, code in enumerate(codes[fixture][:limit])
        ]
        return RecentEvents(service_id="order-service", events=events)

    return app


def from_env() -> FastAPI:
    return create_app(os.environ.get("ORDER_FIXTURE", "unhealthy"))
