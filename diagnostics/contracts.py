from datetime import UTC, datetime
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, field_validator

TOOL = "get_service_health"


class Health(BaseModel):
    model_config = ConfigDict(extra="forbid")
    service_id: Literal["order-service"]
    status: Literal["healthy", "unhealthy"]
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
