"""Wire contracts shared by the two independent grant verifiers. Times are UTC Unix seconds."""

import base64
import hashlib
import json
import math
import os
import secrets
from collections.abc import Callable
from typing import Annotated, Literal
from uuid import UUID

import jwt
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from pydantic import BaseModel, ConfigDict, Field, model_validator
from starlette.requests import Request

Clock = Callable[[], float]
Operator = Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")]
ISSUER = "opspilot-approval"
AUDIENCE = "opspilot-order-recovery"
PURPOSE = "apply-approved-recovery"
ACTION = "clear_seeded_database_fault"
APPLY = "apply_approved_recovery"
LOOKUP = "get_recovery_receipt"
PATH = "/internal/recovery"
EFFECT = "Clear this seeded database fault on order-service."


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)


class Arguments(Contract):
    fault_instance_id: UUID


class Revision(Contract):
    proposal_id: UUID
    revision: int = Field(strict=True, ge=1)
    incident_id: UUID
    run_id: UUID
    evidence_ids: tuple[UUID, UUID]
    event_id: str = Field(max_length=64)
    service_id: Literal["order-service"] = "order-service"
    action: Literal["clear_seeded_database_fault"] = ACTION
    arguments: Arguments
    expected_effect: Literal["Clear this seeded database fault on order-service."] = EFFECT
    created_at: float
    expires_at: float

    @model_validator(mode="after")
    def check_instance(self) -> "Revision":
        prefix = f"db-{self.arguments.fault_instance_id}-"
        if not self.event_id.startswith(prefix) or not self.event_id[len(prefix) :].isdigit():
            raise ValueError("Fault event binding mismatch")
        if not self.created_at < self.expires_at <= self.created_at + 120:
            raise ValueError("Invalid proposal window")
        return self

    def digest(self) -> str:
        data = json.dumps(self.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(b"opspilot:recovery-revision:v1:" + data.encode()).hexdigest()


class Intent(Contract):
    execution_id: UUID
    proposal: Revision
    digest: str = Field(pattern=r"^[a-f0-9]{64}$")
    operator_id: Operator
    approved_at: float
    dispatch_before: float
    deadline: float

    @model_validator(mode="after")
    def check_binding(self) -> "Intent":
        if (
            self.digest != self.proposal.digest()
            or not self.proposal.created_at <= self.approved_at < self.proposal.expires_at
            or self.dispatch_before != min(self.approved_at + 5, self.proposal.expires_at)
            or self.deadline != self.approved_at + 20
        ):
            raise ValueError("Invalid execution binding")
        return self


class Receipt(Contract):
    binding: Intent
    outcome: Literal["applied", "precondition_rejected"]
    committed_at: float

    @model_validator(mode="after")
    def check_time(self) -> "Receipt":
        if not self.binding.approved_at <= self.committed_at < self.binding.dispatch_before:
            raise ValueError("Receipt outside authorization window")
        return self


def key_bytes(name: str) -> bytes:
    return base64.b64decode(os.environ[name], validate=True)


def authenticated(request: Request, token: str) -> bool:
    headers = request.headers.getlist("authorization")
    return bool(
        token
        and len(headers) == 1
        and secrets.compare_digest(headers[0].encode(), ("Bearer " + token).encode())
    )


def verify_grant(grant: str, execution_id: UUID, key: Ed25519PublicKey, now: float) -> Intent:
    """Check all claims, including fractional expiry against the caller's clock."""
    if len(grant) > 8192:
        raise ValueError("Oversized grant")
    claims = jwt.decode(
        grant,
        key,
        algorithms=["EdDSA"],
        issuer=ISSUER,
        audience=AUDIENCE,
        options={"verify_exp": False, "strict_aud": True},
    )
    if set(claims) != {"iss", "aud", "purpose", "binding", "exp"} or claims["purpose"] != PURPOSE:
        raise ValueError("Unexpected grant claims")
    intent = Intent.model_validate(claims["binding"])
    if (
        claims["binding"] != intent.model_dump(mode="json")
        or intent.execution_id != execution_id
        or claims["exp"] != intent.dispatch_before
        or not math.isfinite(now)
        or not intent.approved_at <= now < intent.dispatch_before
    ):
        raise ValueError("Grant outside authorized context")
    return intent
