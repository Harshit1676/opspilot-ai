from datetime import UTC, datetime
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator

TOOL = "get_service_health"
EVENTS = "get_recent_events"
MAX_EVENTS = 4


class Timestamped(BaseModel):
    model_config = ConfigDict(extra="forbid")
    service_id: Literal["order-service"]
    observed_at: AwareDatetime

    @field_validator("observed_at", mode="before")
    @classmethod
    def require_timestamp(cls, value: object) -> object:
        if not isinstance(value, (str, datetime)) or isinstance(value, str) and "T" not in value:
            raise ValueError("Expected a timestamp")
        return value

    @field_validator("observed_at")
    @classmethod
    def normalize_utc(cls, value: datetime) -> datetime:
        return value.astimezone(UTC)


class Health(Timestamped):
    status: Literal["healthy", "unhealthy"]


class Event(Timestamped):
    event_id: str = Field(pattern=r"^[a-z0-9-]{1,64}$")
    code: Literal["database_unreachable", "database_ok", "request_delayed"]


class RecentEvents(BaseModel):
    model_config = ConfigDict(extra="forbid")
    service_id: Literal["order-service"]
    events: list[Event] = Field(max_length=MAX_EVENTS)

    @field_validator("events")
    @classmethod
    def distinct_events(cls, events: list[Event]) -> list[Event]:
        if len({event.event_id for event in events}) != len(events):
            raise ValueError("Duplicate event IDs")
        return events
