"""Operator-facing recovery resources; incident authentication middleware covers this prefix."""

from typing import Literal
from sqlite3 import Connection
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from .errors import ApiError
from .recovery_executor import Recovery

router = APIRouter(prefix="/api/v1/incidents/{incident_id}/recoveries")


class Source(BaseModel):
    model_config = ConfigDict(extra="forbid")
    run_id: UUID


class Change(Source):
    expected_revision: int = Field(ge=1, strict=True)


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: int = Field(ge=1, strict=True)
    digest: str = Field(pattern=r"^[a-f0-9]{64}$")
    decision: Literal["approve", "deny"]


def service(request: Request) -> Recovery:
    recovery = request.app.state.recovery
    if recovery is None:
        raise ApiError(403, "forbidden", "Recovery authorization is unavailable.")
    return recovery


@router.post("", status_code=201)
def propose(incident_id: UUID, body: Source, request: Request) -> dict:
    store = service(request).store
    pid = store.propose(incident_id, body.run_id)
    return store.snapshot(incident_id, pid)


@router.get("/{proposal_id}")
def inspect(incident_id: UUID, proposal_id: UUID, request: Request) -> dict:
    return service(request).store.snapshot(incident_id, str(proposal_id))


@router.post("/{proposal_id}/revisions", status_code=201)
def revise(incident_id: UUID, proposal_id: UUID, body: Change, request: Request) -> dict:
    store = service(request).store
    pid = store.propose(incident_id, body.run_id, str(proposal_id), body.expected_revision)
    return store.snapshot(incident_id, pid)


@router.post("/{proposal_id}/decisions")
async def decide(
    incident_id: UUID,
    proposal_id: UUID,
    body: Decision,
    request: Request,
    response: Response,
    background: BackgroundTasks,
) -> dict:
    recovery = service(request)
    pid = str(proposal_id)
    session = request.state.session
    def guard(db: Connection, operator: str) -> str:
        return request.app.state.browser.validate(db, session, operator)

    recovery.store.decide(incident_id, pid, body.revision, body.digest, body.decision, recovery.operator,
                          guard if session else None)
    snapshot = recovery.store.snapshot(incident_id, pid)
    if body.decision == "approve" and snapshot["state"] in ("ready", "dispatch_reserved", "verifying"):
        response.status_code = 202
        background.add_task(recovery.drive, pid)
    return snapshot
