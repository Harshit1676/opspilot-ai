from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Request

from .errors import ApiError
from .repository import IncidentRepository
from .schemas import Incident, IncidentCreate
from .service import create_incident

router = APIRouter()


def repository(request: Request) -> IncidentRepository:
    return request.app.state.repository


Repo = Annotated[IncidentRepository, Depends(repository)]


@router.get("/health")
def health() -> dict[str, Literal["ok"]]:
    return {"status": "ok"}


@router.post("/api/v1/incidents", status_code=201)
def create(data: IncidentCreate, request: Request, repo: Repo) -> Incident:
    return create_incident(data, request.app.state.settings.services, repo)


@router.get("/api/v1/incidents/{incident_id}")
def retrieve(incident_id: str, repo: Repo) -> Incident:
    """Accept canonical hyphenated UUIDs, including uppercase hex."""
    try:
        parsed = UUID(incident_id)
    except ValueError:
        parsed = None
    if parsed is None or str(parsed) != incident_id.lower():
        raise ApiError(422, "validation_error", "Invalid incident identifier.", ("incident_id",))
    incident = repo.get(parsed)
    if incident is None:
        raise ApiError(404, "incident_not_found", "Incident does not exist.")
    return incident
