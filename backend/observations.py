from datetime import UTC, datetime
from typing import Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, Field

from diagnostics.contracts import TOOL, Health, RecentEvents

Outcome = Literal["observed", "mcp_unavailable", "tool_failure", "timeout", "invalid_response", "unknown_service", "invalid_request", "unexpected_failure"]


class ProbeResult(BaseModel):
    outcome: Outcome
    health: Health | None = None
    events: RecentEvents | None = None


class VerificationResult(ProbeResult):
    challenge: str


class Observation(BaseModel):
    run_id: UUID = Field(default_factory=uuid4)
    observation_id: UUID = Field(default_factory=uuid4)
    incident_id: UUID
    service_id: str
    tool_name: str = TOOL
    observed_at: datetime
    outcome: Outcome
    validated: bool
    health_status: Literal["healthy", "unhealthy"] | None

    @classmethod
    def from_result(cls, incident_id: UUID, service_id: str, result: ProbeResult) -> "Observation":
        health = result.health
        return cls(
            incident_id=incident_id, service_id=service_id, outcome=result.outcome,
            observed_at=health.observed_at if health else datetime.now(UTC),
            validated=health is not None, health_status=health.status if health else None,
        )
