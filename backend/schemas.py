from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class IncidentCreate(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    title: str = Field(min_length=1, max_length=120)
    symptom: str = Field(min_length=1, max_length=2000)
    service_id: str

    @field_validator("title", "symptom", mode="after")
    @classmethod
    def trim_text(cls, value: str) -> str:
        """Field length constraints apply to the original submitted string."""
        value = value.strip()
        if not value:
            raise ValueError("Blank text")
        return value


class Incident(BaseModel):
    incident_id: UUID
    title: str
    symptom: str
    service_id: str
    status: Literal["open"]
    created_at: str
    updated_at: str
