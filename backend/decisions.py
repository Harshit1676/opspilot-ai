"""Provider-independent decision inputs and public audit records."""

from datetime import UTC, datetime
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field

from .recurrence import Recurrence, recurrence
from .runs import Evidence

Action = Literal["get_service_health", "get_recent_events", "stop"]


class Closed(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class Service(Closed):
    service_id: Literal["order-service"]


class Window(Service):
    limit: int = Field(ge=4, le=4)


class Empty(Closed):
    pass


class HealthChoice(Closed):
    tool: Literal["get_service_health"]
    arguments: Service


class EventsChoice(Closed):
    tool: Literal["get_recent_events"]
    arguments: Window


class Stop(Closed):
    tool: Literal["stop"]
    arguments: Empty


class Decision(Closed):
    decision: HealthChoice | EventsChoice | Stop = Field(discriminator="tool")


class DecisionInput(Service):
    allowed: tuple[Action, ...]
    recurrence: Recurrence = "unknown"
    symptom_category: Literal[
        "intermittent_timeout", "persistent_failure", "unspecified"
    ]
    outcome: Literal["observed"] | None
    health: Literal["healthy", "unhealthy"] | None
    freshness: Literal["fresh", "stale", "unavailable"]


def project(symptom: str, evidence: list[Evidence]) -> DecisionInput:
    text = symptom.casefold()
    category = (
        "intermittent_timeout"
        if any(word in text for word in ("intermittent", "sometimes"))
        else "persistent_failure"
        if any(word in text for word in ("persistent", "unavailable", "always"))
        else "unspecified"
    )
    health = evidence[0].result.health if evidence else None
    if evidence and (
        len(evidence) != 1
        or not health
        or health.service_id != "order-service"
        or evidence[0].tool != "get_service_health"
        or evidence[0].arguments != {"service_id": "order-service"}
        or evidence[0].result.events is not None
        or evidence[0].result.outcome != "observed"
    ):
        raise ValueError("Expected one validated health observation")
    return DecisionInput(
        service_id="order-service",
        symptom_category=category,
        recurrence=recurrence(symptom),
        allowed=("get_recent_events", "stop")
        if health
        else ("get_service_health", "stop"),
        outcome="observed" if health else None,
        health=health.status if health else None,
        freshness=(
            "unavailable"
            if not health
            else "fresh"
            if 0 <= (datetime.now(UTC) - health.observed_at).total_seconds() <= 120
            else "stale"
        ),
    )


class Measurements(Closed):
    prompt_tokens: int | None = Field(default=None, ge=0, le=2048)
    generated_tokens: int | None = Field(default=None, ge=0, le=128)
    load_ns: int | None = Field(default=None, ge=0, le=2**63 - 1)
    generation_ns: int | None = Field(default=None, ge=0, le=2**63 - 1)


class Reply(Closed):
    proposal: Decision
    metrics: Measurements


class AdapterFailure(Exception):
    def __init__(
        self,
        category: str,
        *,
        uncertain: bool = False,
        metrics: Measurements | None = None,
    ) -> None:
        if category not in {
            "local_mode_disabled",
            "generation_unconfirmed",
            "request_too_large",
            "model_missing",
            "digest_mismatch",
            "ollama_unavailable",
            "invalid_catalog",
            "model_timeout",
            "model_transport_failure",
            "invalid_model_response",
        }:
            category = "unexpected_failure"
            uncertain = True
        super().__init__(category)
        self.category = category
        self.uncertain = uncertain
        self.metrics = metrics or Measurements()


class DecisionAdapter(Protocol):
    provider: str
    model: str
    digest: str
    version: str

    async def ready(self) -> None: ...
    async def decide(self, payload: DecisionInput) -> Reply: ...
