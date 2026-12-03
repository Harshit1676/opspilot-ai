"""Opt-in synthetic target. The fixture and authoritative receipts share a transaction."""

import os
import sqlite3
import time
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

import jwt
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.middleware.base import RequestResponseEndpoint
from starlette.responses import Response

from .contracts import (
    MAX_EVENTS,
    UUID4_PATTERN,
    Event,
    Health,
    RecentEvents,
    VerificationHealth,
)
from .recovery_contract import (
    PATH,
    Clock,
    Contract,
    Intent,
    Receipt,
    authenticated,
    key_bytes,
    verify_grant,
)


class Delivery(Contract):
    execution_id: UUID


class Target:
    def __init__(self, path: Path, clock: Clock = time.time) -> None:
        self.path = path
        self.clock = clock
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version not in (0, 1):
                raise RuntimeError("Unsupported target schema")
            if version == 0:
                db.execute("""CREATE TABLE fixture (id INTEGER PRIMARY KEY CHECK(id=1),
                           instance TEXT NOT NULL, active INTEGER NOT NULL CHECK(active IN (0,1)),
                           effects INTEGER NOT NULL CHECK(effects IN (0,1)))""")
                db.execute("INSERT INTO fixture VALUES (1,?,1,0)", (str(uuid4()),))
                db.execute("CREATE TABLE receipts (execution_id TEXT PRIMARY KEY, payload TEXT NOT NULL)")
                for op in ("DELETE", "UPDATE"):
                    db.execute(f"""CREATE TRIGGER immutable_{op} BEFORE {op} ON receipts
                                   BEGIN SELECT RAISE(ABORT,'immutable receipt'); END""")
                db.execute("PRAGMA user_version=1")

    def state(self) -> tuple[str, int, int]:
        with closing(sqlite3.connect(self.path)) as db:
            return db.execute("SELECT instance, active, effects FROM fixture WHERE id=1").fetchone()

    def receipt(self, execution_id: UUID) -> Receipt | None:
        with closing(sqlite3.connect(self.path)) as db:
            row = db.execute(
                "SELECT payload FROM receipts WHERE execution_id=?", (str(execution_id),)
            ).fetchone()
        return Receipt.model_validate_json(row[0]) if row else None

    def apply(self, intent: Intent) -> Receipt:
        with closing(sqlite3.connect(self.path, timeout=2)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            key = str(intent.execution_id)
            existing = db.execute("SELECT payload FROM receipts WHERE execution_id=?", (key,)).fetchone()
            if existing:
                receipt = Receipt.model_validate_json(existing[0])
                if receipt.binding != intent:
                    raise HTTPException(409)
                return receipt
            now = self.clock()
            if not intent.approved_at <= now < intent.dispatch_before:
                raise HTTPException(403)
            changed = db.execute(
                """UPDATE fixture SET active=0, effects=effects+1
                                    WHERE id=1 AND active=1 AND instance=?""",
                (str(intent.proposal.arguments.fault_instance_id),),
            ).rowcount
            receipt = Receipt(
                binding=intent, committed_at=now, outcome="applied" if changed else "precondition_rejected"
            )
            db.execute("INSERT INTO receipts VALUES (?,?)", (key, receipt.model_dump_json()))
            return receipt


def create_target(target: Target, token: str, key: Ed25519PublicKey) -> FastAPI:
    app = FastAPI(openapi_url=None)

    @app.exception_handler(RequestValidationError)
    async def invalid(request: Request, error: RequestValidationError) -> JSONResponse:
        return JSONResponse({"error": "invalid_request"}, status_code=422)

    @app.middleware("http")
    async def protect(request: Request, call_next: RequestResponseEndpoint) -> Response:
        if request.url.path.startswith(PATH) and not authenticated(request, token):
            return JSONResponse({"error": "unauthorized"}, status_code=401)
        return await call_next(request)

    @app.get("/health")
    def health() -> Health:
        _, active, _ = target.state()
        return Health(
            service_id="order-service",
            status="unhealthy" if active else "healthy",
            observed_at=datetime.fromtimestamp(target.clock(), UTC),
        )

    @app.get("/verification/health")
    def verification_health(challenge: str = Query(pattern=UUID4_PATTERN)) -> VerificationHealth:
        return VerificationHealth(**health().model_dump(), challenge=challenge)

    @app.get("/events")
    def events(limit: int = Query(ge=1, le=MAX_EVENTS)) -> RecentEvents:
        instance, active, _ = target.state()
        sampled = datetime.fromtimestamp(target.clock(), UTC).replace(second=0, microsecond=0)
        item = Event(
            service_id="order-service",
            event_id=f"db-{instance}-{int(sampled.timestamp())}",
            code="database_unreachable" if active else "database_ok",
            observed_at=sampled,
        )
        return RecentEvents(service_id="order-service", events=[item])

    @app.post(PATH + "/clear-seeded-database-fault")
    def apply(delivery: Delivery, request: Request) -> Receipt:
        try:
            grant = request.headers.get("x-opspilot-grant", "")
            intent = verify_grant(grant, delivery.execution_id, key, target.clock())
        except (ValueError, jwt.PyJWTError):
            raise HTTPException(403) from None
        return target.apply(intent)

    @app.get(PATH + "/receipts/{execution_id}")
    def lookup(execution_id: UUID) -> Receipt:
        receipt = target.receipt(execution_id)
        if receipt is None:
            raise HTTPException(404)
        return receipt

    return app


def app() -> FastAPI:
    return create_target(
        Target(Path("/var/lib/opspilot/target.sqlite3")),
        os.environ["OPSPILOT_TARGET_TOKEN"],
        Ed25519PublicKey.from_public_bytes(key_bytes("OPSPILOT_APPROVAL_PUBLIC_KEY")),
    )
