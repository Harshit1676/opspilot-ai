from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Request

from .errors import ApiError
from .repository import IncidentRepository
from .schemas import Incident, IncidentCreate
from .service import create_incident
from .observations import Observation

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


@router.post("/api/v1/incidents/{incident_id}/runs", status_code=201)
async def investigate(incident_id: str, request: Request, repo: Repo) -> Observation:
    """An explicit operator request creates one terminal run, including failed attempts."""
    incident = retrieve(incident_id, repo)
    return await request.app.state.investigator.run(incident.incident_id, incident.service_id, repo)


@router.get("/api/v1/incidents/{incident_id}/runs/{run_id}")
def read_run(incident_id: str, run_id: UUID, repo: Repo) -> Observation:
    incident = retrieve(incident_id, repo)
    observation = repo.get_observation(incident.incident_id, run_id)
    if observation is None:
        raise ApiError(404, "run_not_found", "Investigation run does not exist.")
    return observation
