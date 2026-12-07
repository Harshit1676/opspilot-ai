from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict
import asyncio

from .errors import ApiError
from .repository import IncidentRepository
from .schemas import Incident, IncidentCreate
from .service import create_incident
from .observations import Observation
from .runs import Run
from .decisions import AdapterFailure
from .decision_store import blocked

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


class InvestigationOptions(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision_mode: Literal["deterministic", "llm"] = "deterministic"


@router.get("/api/v1/local-model")
async def model_status(request: Request, repo: Repo) -> dict:
    adapter = request.app.state.local_adapter
    status = "available"
    try:
        if blocked(repo.path):
            raise AdapterFailure("generation_unconfirmed")
        async with asyncio.timeout(2):
            await adapter.ready()
    except AdapterFailure as exc:
        status = exc.category
    except TimeoutError:
        status = "ollama_unavailable"
    return {"model": adapter.model, "status": status}


@router.post("/api/v1/incidents/{incident_id}/investigations", status_code=201)
async def start_investigation(incident_id: str, request: Request, repo: Repo,
                              options: InvestigationOptions = InvestigationOptions()) -> Run:
    incident = retrieve(incident_id, repo)
    local = options.decision_mode == "llm"
    if local and not request.app.state.settings.local_model:
        raise ApiError(409, "local_mode_disabled", "Local model mode is disabled.")
    return await request.app.state.investigator.investigate(incident.incident_id, incident.service_id, repo,
                                                           local=local, symptom=incident.symptom if local else "")


@router.get("/api/v1/incidents/{incident_id}/investigations")
def list_investigations(incident_id: str, repo: Repo) -> list[UUID]:
    """Find recent run IDs even if the original POST connection was interrupted."""
    return repo.recent_run_ids(retrieve(incident_id, repo).incident_id)


@router.get("/api/v1/incidents/{incident_id}/investigations/{run_id}")
def read_investigation(incident_id: str, run_id: UUID, repo: Repo) -> Run:
    incident = retrieve(incident_id, repo)
    run = repo.read_run(incident.incident_id, run_id)
    if run is None:
        raise ApiError(404, "run_not_found", "Investigation run does not exist.")
    return run
