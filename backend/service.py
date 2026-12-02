from datetime import UTC, datetime
from uuid import uuid4

from .errors import ApiError
from .repository import IncidentRepository
from .schemas import Incident, IncidentCreate


def create_incident(data: IncidentCreate, services: frozenset[str], repository: IncidentRepository) -> Incident:
    """Record a symptom for an exact configured service. Creation has no tool side effects."""
    if data.service_id not in services:
        raise ApiError(422, "validation_error", "Unknown service identifier.", ("service_id",))
    now = datetime.now(UTC).isoformat().replace("+00:00", "Z")
    incident = Incident(**data.model_dump(), incident_id=uuid4(), status="open", created_at=now, updated_at=now)
    repository.insert(incident)
    return incident
