"""Durable M3 run and evidence records, scoped to one incident and run."""
from datetime import UTC, datetime
from typing import Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, Field

from .observations import ProbeResult


class Evidence(BaseModel):
    evidence_id: UUID = Field(default_factory=uuid4)
    invocation_id: UUID = Field(default_factory=uuid4)
    tool: str
    arguments: dict
    recorded_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    result: ProbeResult


class Conclusion(BaseModel):
    outcome: Literal["supported", "unresolved"]
    reason: str
    evidence_ids: list[UUID]
    event_ids: list[str] = Field(default_factory=list)


class Run(BaseModel):
    run_id: UUID
    incident_id: UUID
    service_id: str
    status: Literal["running", "completed", "failed", "interrupted"]
    evidence: list[Evidence]
    conclusion: Conclusion | None
    decision_metadata: dict | None = None
