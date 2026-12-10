"""M4 boundary tests use real SDK sessions, generated signing keys and disposable databases."""

import asyncio
import json
import secrets
import sqlite3
from collections.abc import AsyncIterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager, closing
from datetime import UTC, datetime
from pathlib import Path
from threading import Event as Signal
from uuid import UUID, uuid4

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from backend.config import Settings
from backend.errors import ApiError
from backend.main import create_app
from backend.mcp_client import DiagnosticClient
from backend.observations import Observation, ProbeResult, VerificationResult
from backend.recovery_client import RecoveryClient
from backend.recovery_executor import ApprovalAuthority, Recovery
from backend.recovery_store import RecoveryStore
from backend.repository import IncidentRepository, connection
from backend.runs import Conclusion, Evidence
from backend.schemas import IncidentCreate
from backend.service import create_incident
from diagnostics.contracts import (
    CHALLENGE_META,
    EVENTS,
    TOOL,
    Event,
    Health,
    RecentEvents,
)
from diagnostics.recovery_contract import APPLY, PATH, Intent, Receipt
from diagnostics.recovery_server import create_gateway
from diagnostics.recovery_target import Target, create_target
from diagnostics.server import create_server


class Clock:
    def __init__(self) -> None:
        self.value = 1800000001.0

    def __call__(self) -> float:
        self.value += 0.001
        return self.value


class Rig:
    def __init__(self, directory: Path) -> None:
        self.clock = Clock()
        self.repo = IncidentRepository(directory / "control.db")
        self.repo.initialize()
        self.store = RecoveryStore(self.repo.path, self.clock)
        self.target = Target(directory / "target.db", self.clock)
        self.key = Ed25519PrivateKey.generate()
        self.hop, self.target_token = secrets.token_urlsafe(), secrets.token_urlsafe()
        self.settings = Settings(secrets.token_urlsafe(), self.repo.path, "http://local")
        self.incident = create_incident(
            IncidentCreate(title="orders", symptom="slow", service_id="order-service"),
            self.settings.services,
            self.repo,
        ).incident_id
        self.run = self.seed()
        self.pid = self.store.propose(self.incident, self.run)
        self.service = Recovery(
            self.store, "student", ApprovalAuthority(self.key), RecoveryClient(self.hop), DiagnosticClient()
        )

    def seed(self, legacy: bool = False) -> UUID:
        run_id = self.repo.start_run(self.incident, "order-service")
        stamp = datetime.fromtimestamp(self.clock(), UTC)
        sampled = stamp.replace(second=0, microsecond=0)
        instance = self.target.state()[0]
        event_id = f"db-{instance}-{int(sampled.timestamp())}" if not legacy else "old-fixture"
        health = Health(service_id="order-service", observed_at=stamp, status="unhealthy")
        event = Event(
            service_id="order-service", observed_at=sampled, event_id=event_id, code="database_unreachable"
        )
        observations = [
            Evidence(
                tool=TOOL,
                arguments={"service_id": "order-service"},
                result=ProbeResult(outcome="observed", health=health),
            ),
            Evidence(
                tool=EVENTS,
                arguments={"service_id": "order-service", "limit": 4},
                result=ProbeResult(
                    outcome="observed", events=RecentEvents(service_id="order-service", events=[event])
                ),
            ),
        ]
        for item in observations:
            self.repo.append_evidence(run_id, item)
        self.repo.finish_run(
            run_id,
            "completed",
            Conclusion(
                outcome="supported",
                reason="synthetic_database_unreachable",
                evidence_ids=[e.evidence_id for e in observations],
                event_ids=[event_id],
            ),
            None,
        )
        return run_id

    def snapshot(self) -> dict:
        return self.store.snapshot(self.incident, self.pid)

    def decide(self, decision: str = "approve") -> None:
        proposal = self.snapshot()
        self.store.decide(
            self.incident, self.pid, proposal["revision"], proposal["digest"], decision, "student"
        )

    def intent(self) -> Intent:
        with self.store.transaction() as db:
            return Intent.model_validate_json(
                db.execute("SELECT payload FROM recovery_intents").fetchone()[0]
            )

    def counts(self) -> tuple[int, int]:
        with closing(sqlite3.connect(self.target.path)) as db:
            return db.execute("SELECT effects,(SELECT count(*) FROM receipts) FROM fixture").fetchone()

    @asynccontextmanager
    async def connected(self) -> AsyncIterator[None]:
        target = create_target(self.target, self.target_token, self.key.public_key())
        peer = httpx.ASGITransport(app=target)
        gateway = create_gateway(self.hop, self.target_token, self.key.public_key(), self.clock, peer)
        diagnostics = create_server(peer).streamable_http_app()
        async with gateway.router.lifespan_context(gateway), diagnostics.router.lifespan_context(diagnostics):
            self.service.client = RecoveryClient(self.hop, httpx.ASGITransport(app=gateway))
            self.service.diagnostic = DiagnosticClient(httpx.ASGITransport(app=diagnostics))
            yield


@pytest.fixture
def rig(tmp_path: Path) -> Rig:
    return Rig(tmp_path)


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.mark.parametrize("case", ["deny", "expiry", "revision", "digest", "legacy", "rollback"])
def test_approval_gates(rig: Rig, case: str) -> None:
    p = rig.snapshot()
    baseline = rig.repo.read_run(rig.incident, rig.run)
    if case == "deny":
        rig.decide("deny")
        rig.decide("deny")
    elif case == "expiry":
        rig.clock.value = p["expires_at"]
    elif case == "rollback":
        rig.clock.value = p["created_at"] - 1
    elif case == "revision":
        rig.store.propose(rig.incident, rig.seed(), rig.pid, 1)
    elif case == "legacy":
        with pytest.raises(ApiError):
            rig.store.propose(rig.incident, rig.seed(legacy=True), rig.pid, 1)
        rig.decide("deny")
    with pytest.raises(ApiError):
        rig.store.decide(
            rig.incident, rig.pid, 1, p["digest"] if case != "digest" else "0" * 64, "approve", "student"
        )
    assert rig.counts() == (0, 0) and rig.snapshot()["execution_id"] is None
    assert rig.repo.read_run(rig.incident, rig.run) == baseline


def test_api_access_and_operator_binding(rig: Rig) -> None:
    app = create_app(rig.settings)
    app.state.recovery = rig.service
    path = f"/api/v1/incidents/{rig.incident}/recoveries/{rig.pid}"
    auth = {"Authorization": "Bearer " + rig.settings.token}
    decision = {"revision": 1, "digest": rig.snapshot()["digest"], "decision": "deny"}
    with TestClient(app) as api:
        assert api.post(path + "/decisions", json=decision).status_code == 401
        assert (
            api.post(
                path + "/decisions", json=decision, headers={**auth, "Origin": "http://other"}
            ).status_code
            == 403
        )
        assert (
            api.post(
                path + "/decisions", json={**decision, "operator_id": "pretend"}, headers=auth
            ).status_code
            == 422
        )
        assert (
            api.post(path + "/decisions", json=decision, headers=auth).json()["decision"]["operator_id"]
            == "student"
        )
        assert api.get(path.replace(str(rig.incident), str(uuid4())), headers=auth).status_code == 404
    with pytest.raises(ValueError, match="identity"):
        Recovery(rig.store, " ", rig.service.authority, rig.service.client, rig.service.diagnostic)
    assert rig.counts() == (0, 0)


@pytest.mark.anyio
async def test_shutdown_drains_approved_recovery_and_sse(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    app = create_app(rig.settings)
    app.state.recovery = rig.service
    path = f"/api/v1/incidents/{rig.incident}"
    auth = {"Authorization": "Bearer " + rig.settings.token}
    decision = {"revision": 1, "digest": rig.snapshot()["digest"], "decision": "approve"}
    decisions = f"{path}/recoveries/{rig.pid}/decisions"
    committed, release = asyncio.Event(), asyncio.Event()
    async with rig.connected(), app.router.lifespan_context(app), httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://local", headers=auth,
    ) as api:
        exchange = rig.service.client.call

        async def pending_reply(execution_id: UUID, grant: str | None = None) -> Receipt | None:
            receipt = await exchange(execution_id, grant)
            committed.set()
            await release.wait()
            return receipt

        monkeypatch.setattr(rig.service.client, "call", pending_reply)
        stream = asyncio.create_task(api.get(path + "/events"))
        approval = asyncio.create_task(api.post(decisions, json=decision))
        try:
            await asyncio.wait_for(committed.wait(), 3)
            assert app.state.stream_count == 1
            drain = asyncio.create_task(app.state.shutdown.drain())
            await app.state.shutdown.stopping.wait()
            assert ": connected" in (await asyncio.wait_for(stream, 2)).text
            assert app.state.stream_count == 0 and not drain.done()
            assert rig.snapshot()["state"] == "dispatch_reserved" and rig.counts() == (1, 1)
            assert (await api.get(path + "/events")).status_code == 503
            assert (await api.post(path + "/investigations")).status_code == 503
            assert (await api.post(decisions, json=decision)).status_code == 503
        finally:
            release.set()
        assert (await approval).status_code == 202
        await asyncio.wait_for(drain, 2)
        assert rig.snapshot()["state"] == "resolved" and rig.counts() == (1, 1)


def test_approval_and_intent_are_one_transaction(rig: Rig) -> None:
    with rig.store.transaction() as db:
        db.execute(
            "CREATE TRIGGER crash BEFORE INSERT ON recovery_intents BEGIN SELECT RAISE(ABORT,'disk failure'); END"
        )
    with pytest.raises(sqlite3.IntegrityError):
        rig.decide()
    assert rig.snapshot()["decision"] is None and rig.snapshot()["state"] == "awaiting_approval"
    assert rig.counts() == (0, 0)


def test_concurrent_decisions(rig: Rig) -> None:
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(lambda _: rig.decide(), range(2)))
    with rig.store.transaction() as db:
        assert db.execute("SELECT count(*) FROM recovery_intents").fetchone()[0] == 1
        assert db.execute("SELECT count(*) FROM recovery_decisions").fetchone()[0] == 1
    with pytest.raises(ApiError):
        rig.decide("deny")
    assert rig.counts() == (0, 0)


@pytest.mark.anyio
@pytest.mark.parametrize(
    "case", ["success", "lost", "missing", "wrong_instance", "stale", "unhealthy", "unavailable"]
)
async def test_recovery_paths(rig: Rig, case: str, monkeypatch: pytest.MonkeyPatch) -> None:
    rig.decide()
    original_run = rig.repo.read_run(rig.incident, rig.run)
    async with rig.connected():
        call = rig.service.client.call
        if case in ("lost", "missing"):

            async def interrupted(eid: UUID, grant: str | None = None) -> Receipt | None:
                if case == "missing":
                    return None
                receipt = await call(eid, grant)
                if grant:
                    assert receipt is not None and rig.counts() == (1, 1)
                    raise httpx.ReadError("response lost")
                return receipt

            monkeypatch.setattr(rig.service.client, "call", interrupted)
        if case == "wrong_instance":
            with closing(sqlite3.connect(rig.target.path)) as db, db:
                db.execute("UPDATE fixture SET instance=?", (str(uuid4()),))
        if case in ("stale", "unhealthy", "unavailable"):

            async def observe(service_id: str, *, challenge: str) -> ProbeResult:
                if case == "unavailable":
                    return ProbeResult(outcome="mcp_unavailable")
                when = rig.clock() - (30 if case == "stale" else 0)
                return VerificationResult(
                    challenge=challenge,
                    outcome="observed",
                    health=Health(
                        service_id=service_id,
                        status="unhealthy" if case == "unhealthy" else "healthy",
                        observed_at=datetime.fromtimestamp(when, UTC),
                    ),
                )

            monkeypatch.setattr(rig.service.diagnostic, "observe", observe)
        await rig.service.resume()
    snap = rig.snapshot()
    assert snap["state"] == {
        "success": "resolved",
        "lost": "resolved",
        "missing": "uncertain",
        "wrong_instance": "failed",
    }.get(case, "unresolved")
    assert rig.counts() == ((0, 0) if case == "missing" else (0, 1) if case == "wrong_instance" else (1, 1))
    kinds = [e["kind"] for e in snap["events"]]
    assert kinds.count("dispatch") == 1 and kinds.count("lookup") <= 2 and kinds.count("probe") <= 2
    if case == "missing":
        assert kinds.count("lookup") == 2
        with pytest.raises(ApiError):
            rig.store.propose(rig.incident, rig.seed())
    if case in ("stale", "unhealthy", "unavailable"):
        assert snap["receipt"]["outcome"] == "applied"
        assert len(snap["verification"]) == (1 if case == "unhealthy" else 2)
    assert rig.repo.read_run(rig.incident, rig.run) == original_run


@pytest.mark.anyio
@pytest.mark.parametrize(
    "case", ["signature", "algorithm", "issuer", "audience", "purpose", "binding", "expired", "unsigned"]
)
async def test_independent_grant_checks(rig: Rig, case: str) -> None:
    rig.decide()
    intent = rig.intent()
    grant = rig.service.authority.sign(intent)
    claims = jwt.decode(grant, options={"verify_signature": False})
    if case in ("issuer", "audience", "purpose"):
        claims[{"issuer": "iss", "audience": "aud", "purpose": "purpose"}[case]] = "wrong"
    if case == "binding":
        claims["binding"]["proposal"]["arguments"]["fault_instance_id"] = str(uuid4())
    if case == "expired":
        rig.clock.value = intent.dispatch_before
    if case == "algorithm":
        grant = jwt.encode(claims, secrets.token_bytes(48), algorithm="HS256")
    elif case == "unsigned":
        grant = ""
    else:
        grant = jwt.encode(
            claims, Ed25519PrivateKey.generate() if case == "signature" else rig.key, algorithm="EdDSA"
        )
    target = create_target(rig.target, rig.target_token, rig.key.public_key())
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=target), base_url="http://order-service"
    ) as client:
        path = PATH + "/clear-seeded-database-fault"
        body = {"execution_id": str(intent.execution_id)}
        assert (await client.post(path, json=body, headers={"X-OpsPilot-Grant": grant})).status_code == 401
        assert (
            await client.post(
                path,
                json=body,
                headers={"Authorization": "Bearer " + rig.target_token, "X-OpsPilot-Grant": grant},
            )
        ).status_code == 403
    requests = []

    async def unreachable(request: httpx.Request) -> httpx.Response:
        requests.append(request.method)
        raise httpx.ConnectError("unexpected dispatch")

    gateway = create_gateway(
        rig.hop, rig.target_token, rig.key.public_key(), rig.clock, httpx.MockTransport(unreachable)
    )
    async with gateway.router.lifespan_context(gateway):
        client = RecoveryClient(rig.hop, httpx.ASGITransport(app=gateway))
        assert await client.call(intent.execution_id, grant) is None
    assert requests == [] and rig.counts() == (0, 0)


def test_target_lock_delay_expires_grant(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    rig.decide()
    intent = rig.intent()
    entered = Signal()
    apply = rig.target.apply

    def waiting(binding: Intent) -> Receipt:
        entered.set()  # Signature was verified, but the write transaction cannot begin.
        return apply(binding)

    monkeypatch.setattr(rig.target, "apply", waiting)
    target = create_target(rig.target, rig.target_token, rig.key.public_key())
    headers = {
        "Authorization": "Bearer " + rig.target_token,
        "X-OpsPilot-Grant": rig.service.authority.sign(intent),
    }
    with (
        TestClient(target) as api,
        closing(sqlite3.connect(rig.target.path)) as lock,
        ThreadPoolExecutor() as pool,
    ):
        lock.execute("BEGIN IMMEDIATE")
        pending = pool.submit(
            api.post,
            PATH + "/clear-seeded-database-fault",
            headers=headers,
            json={"execution_id": str(intent.execution_id)},
        )
        try:
            assert entered.wait(1)
            rig.clock.value = intent.dispatch_before
        finally:
            lock.rollback()
        assert pending.result().status_code == 403
    assert rig.counts() == (0, 0)


def test_target_restart_duplicate_and_conflict(rig: Rig) -> None:
    rig.decide()
    intent = rig.intent()
    path = PATH + "/clear-seeded-database-fault"
    body = {"execution_id": str(intent.execution_id)}
    auth = {"Authorization": "Bearer " + rig.target_token}
    signed = {**auth, "X-OpsPilot-Grant": rig.service.authority.sign(intent)}
    with (
        TestClient(create_target(rig.target, rig.target_token, rig.key.public_key())) as api,
        ThreadPoolExecutor() as pool,
    ):
        assert api.post(path, json=body, headers={"Authorization": "Bearer " + rig.hop}).status_code == 401
        results = list(
            pool.map(lambda _: api.post(path, json=body, headers=signed).raise_for_status().json(), range(2))
        )
        assert results[0] == results[1]
    reopened = Target(rig.target.path, rig.clock)
    with TestClient(create_target(reopened, rig.target_token, rig.key.public_key())) as api:
        assert api.post(path, json=body, headers=signed).json() == results[0]
        other_args = intent.proposal.arguments.model_copy(update={"fault_instance_id": uuid4()})
        other_rev = intent.proposal.model_copy(
            update={"arguments": other_args, "event_id": f"db-{other_args.fault_instance_id}-1800000000"}
        )
        other = intent.model_copy(update={"proposal": other_rev, "digest": other_rev.digest()})
        conflict = {**auth, "X-OpsPilot-Grant": rig.service.authority.sign(other)}
        assert api.post(path, json=body, headers=conflict).status_code == 409
        rig.clock.value = intent.dispatch_before
        assert api.get(f"{PATH}/receipts/{intent.execution_id}", headers=auth).json() == results[0]
    assert reopened.state()[1:] == (0, 1) and rig.counts() == (1, 1)


def test_target_rolls_back_effect_when_receipt_insert_fails(rig: Rig) -> None:
    rig.decide()
    with closing(sqlite3.connect(rig.target.path)) as db, db:
        db.execute(
            "CREATE TRIGGER crash BEFORE INSERT ON receipts BEGIN SELECT RAISE(ABORT,'disk failure'); END"
        )
    with pytest.raises(sqlite3.IntegrityError):
        rig.target.apply(rig.intent())
    assert rig.target.state()[1] == 1 and rig.counts() == (0, 0)


@pytest.mark.anyio
@pytest.mark.parametrize(
    "phase",
    [
        "awaiting",
        "ready",
        "ready_expired",
        "reserved",
        "target_committed",
        "lost_until_deadline",
        "receipt_saved",
        "probes_spent",
        "clock_rollback",
    ],
)
async def test_control_restart(rig: Rig, phase: str) -> None:
    original = rig.snapshot()
    if phase != "awaiting":
        rig.decide()
        intent = rig.intent()
        if phase not in ("ready", "ready_expired"):
            assert rig.service._claim(rig.pid)[0] == "dispatch"
        if phase in ("target_committed", "receipt_saved", "probes_spent"):
            receipt = rig.target.apply(intent)
            if phase in ("receipt_saved", "probes_spent"):
                rig.service._save_receipt(rig.pid, intent, receipt)
        if phase == "probes_spent":
            for _ in range(2):
                assert rig.service._claim(rig.pid)[0] == "probe"
        if phase == "lost_until_deadline":
            rig.clock.value = intent.deadline
        if phase == "ready_expired":
            rig.clock.value = intent.dispatch_before
        if phase == "clock_rollback":
            rig.clock.value = intent.approved_at - 2
    saved_id = rig.snapshot()["execution_id"]
    app = create_app(rig.settings)
    async with rig.connected():
        app.state.recovery = Recovery(
            RecoveryStore(rig.repo.path, rig.clock),
            "student",
            rig.service.authority,
            rig.service.client,
            rig.service.diagnostic,
        )
        async with app.router.lifespan_context(app):
            snapshot = app.state.recovery.store.snapshot(rig.incident, rig.pid)
    assert snapshot["state"] == {
        "awaiting": "awaiting_approval",
        "ready_expired": "failed",
        "reserved": "uncertain",
        "lost_until_deadline": "uncertain",
        "probes_spent": "unresolved",
        "clock_rollback": "uncertain",
    }.get(phase, "resolved")
    assert snapshot["execution_id"] == saved_id and snapshot["expires_at"] == original["expires_at"]
    assert rig.counts() == (
        (1, 1) if phase in ("ready", "target_committed", "receipt_saved", "probes_spent") else (0, 0)
    )
    kinds = [e["kind"] for e in snapshot["events"]]
    assert kinds.count("dispatch") <= 1 and kinds.count("probe") <= 2
    if phase == "target_committed":
        assert kinds.count("lookup") == 1


def test_replayed_probe_and_invalid_context(rig: Rig) -> None:
    rig.decide()
    _, intent, _, _, _ = rig.service._claim(rig.pid)
    receipt = rig.target.apply(intent)
    rig.service._save_receipt(rig.pid, intent, receipt)
    _, _, invocation, started, _ = rig.service._claim(rig.pid)
    observed = rig.clock()
    health = Health(
        service_id="order-service", status="healthy", observed_at=datetime.fromtimestamp(observed, UTC)
    )
    # Simulate a repeated cached sample returned to a later, separately reserved invocation.
    rig.service._save_probe(
        rig.pid, intent, invocation, started, ProbeResult(outcome="tool_failure", health=health)
    )
    _, _, next_id, later, _ = rig.service._claim(rig.pid)
    rig.service._save_probe(rig.pid, intent, next_id, later, ProbeResult(outcome="observed", health=health))
    assert rig.service._claim(rig.pid) is None and rig.snapshot()["state"] == "unresolved"
    assert rig.counts() == (1, 1)


@pytest.mark.anyio
async def test_gateway_rejects_wrong_credential_and_extra_arguments(rig: Rig) -> None:
    rig.decide()
    intent = rig.intent()
    grant = rig.service.authority.sign(intent)
    target = create_target(rig.target, rig.target_token, rig.key.public_key())
    gateway = create_gateway(
        rig.hop, rig.target_token, rig.key.public_key(), rig.clock, httpx.ASGITransport(app=target)
    )
    url = "http://127.0.0.1:8002/mcp"
    async with (
        gateway.router.lifespan_context(gateway),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=gateway)) as client,
    ):
        assert (
            await client.post(url, headers={"Authorization": "Bearer " + rig.target_token})
        ).status_code == 401
        client.headers.update({"Authorization": "Bearer " + rig.hop, "X-OpsPilot-Grant": grant})
        async with (
            streamable_http_client(url, http_client=client) as (rx, tx, _),
            ClientSession(rx, tx) as session,
        ):
            await session.initialize()
            result = await session.call_tool(
                APPLY, {"execution_id": str(intent.execution_id), "override": True}
            )
            assert result.isError
            noncanonical = await session.call_tool(APPLY, {"execution_id": intent.execution_id.hex})
            assert noncanonical.isError
    assert rig.counts() == (0, 0)


@pytest.mark.anyio
async def test_unavailable_gateway_before_dispatch(rig: Rig) -> None:
    async def offline(request: httpx.Request) -> httpx.Response:
        assert "x-opspilot-grant" not in request.headers
        raise httpx.ConnectError("unavailable before discovery")

    rig.service.client = RecoveryClient(rig.hop, httpx.MockTransport(offline))
    rig.decide()
    await rig.service.drive(rig.pid)
    snapshot = rig.snapshot()
    assert snapshot["state"] == "failed" and snapshot["reason"] == "mutation_not_sent"
    assert rig.counts() == (0, 0)


def test_approval_pause_keeps_evidence_cutoff_and_clips_dispatch(rig: Rig) -> None:
    proposal = rig.snapshot()
    before = rig.repo.read_run(rig.incident, rig.run)
    rig.clock.value = proposal["expires_at"] - 2
    rig.decide()
    intent = rig.intent()
    assert intent.dispatch_before == proposal["expires_at"]
    assert intent.deadline == intent.approved_at + 20
    assert rig.repo.read_run(rig.incident, rig.run) == before
    assert rig.counts() == (0, 0)


@pytest.mark.anyio
async def test_wrong_receipt_cannot_resolve(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    rig.decide()
    intent = rig.intent()

    async def mismatched(execution_id: UUID, grant: str | None = None) -> Receipt:
        receipt = rig.target.apply(intent)
        other = intent.model_copy(update={"execution_id": uuid4()})
        return receipt.model_copy(update={"binding": other})

    monkeypatch.setattr(rig.service.client, "call", mismatched)
    await rig.service.drive(rig.pid)
    assert rig.counts() == (1, 1)
    record = rig.snapshot()
    assert record["state"] == "uncertain" and record["receipt"] is None and record["verification"] == []


@pytest.mark.anyio
@pytest.mark.parametrize(
    "fault", ["none", "target_missing", "target_mismatch", "wire_missing", "wire_mismatch", "replay"]
)
async def test_verification_challenge_end_to_end(rig: Rig, fault: str) -> None:
    rig.decide()
    challenges: list[str] = []
    saved: dict = {}
    target = create_target(rig.target, rig.target_token, rig.key.public_key())
    peer = httpx.ASGITransport(app=target)

    def reply(body: dict) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "application/json"},
            stream=httpx.ByteStream(json.dumps(body).encode()),
        )

    async def target_wire(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET" and request.url.path == "/verification/health"
        challenge = request.url.params["challenge"]
        with rig.store.transaction() as db:
            assert (
                db.execute("SELECT kind FROM recovery_events WHERE invocation=?", (challenge,)).fetchone()[0]
                == "probe"
            )
        challenges.append(challenge)
        response = await peer.handle_async_request(request)
        body = json.loads(await response.aread())
        assert body["challenge"] == challenge
        if fault == "target_missing":
            del body["challenge"]
        if fault == "target_mismatch":
            body["challenge"] = str(uuid4())
        if fault == "replay":
            if not saved:
                saved.update(body)
                del body["challenge"]  # Force a second independent reservation.
            else:
                body["challenge"] = saved["challenge"]  # Old echo with an otherwise fresh sample.
        return reply(body)

    server = create_server(httpx.MockTransport(target_wire)).streamable_http_app()
    mcp = httpx.ASGITransport(app=server)

    async def mcp_wire(request: httpx.Request) -> httpx.Response:
        response = await mcp.handle_async_request(request)
        if json.loads(await request.aread())["method"] != "tools/call":
            return response
        body = json.loads(await response.aread())
        if fault == "wire_missing":
            del body["result"]["_meta"]
        if fault == "wire_mismatch":
            body["result"]["_meta"][CHALLENGE_META] = str(uuid4())
        return reply(body)

    async with rig.connected(), server.router.lifespan_context(server):
        rig.service.diagnostic = DiagnosticClient(httpx.MockTransport(mcp_wire))
        await rig.service.drive(rig.pid)
    record = rig.snapshot()
    assert record["state"] == ("resolved" if fault == "none" else "unresolved")
    assert [v["invocation"] for v in record["verification"]] == challenges
    assert len(set(challenges)) == len(challenges) == (1 if fault == "none" else 2)
    assert record["receipt"]["outcome"] == "applied" and rig.counts() == (1, 1)


@pytest.mark.parametrize("echo", ["missing", "other"])
def test_executor_requires_own_challenge_even_with_fresh_timestamp(rig: Rig, echo: str) -> None:
    rig.decide()
    _, intent, _, _, _ = rig.service._claim(rig.pid)
    rig.service._save_receipt(rig.pid, intent, rig.target.apply(intent))
    _, _, invocation, started, _ = rig.service._claim(rig.pid)
    health = Health(
        service_id="order-service", status="healthy", observed_at=datetime.fromtimestamp(rig.clock(), UTC)
    )
    result = (
        ProbeResult(outcome="observed", health=health)
        if echo == "missing"
        else VerificationResult(outcome="observed", health=health, challenge=str(uuid4()))
    )
    rig.service._save_probe(rig.pid, intent, invocation, started, result)
    assert rig.snapshot()["state"] == "verifying"
    assert rig.snapshot()["verification"][0]["outcome"] == "invalid_probe"


@pytest.mark.anyio
@pytest.mark.parametrize(
    "defect",
    [
        "page",
        "empty_cursor",
        "missing",
        "duplicate",
        "unexpected",
        "extra_property",
        "constraint",
        "root_constraint",
        "wrong_type",
        "duplicate_required",
        "output_schema",
        "wrong_argument",
    ],
)
async def test_catalog_rejection_precedes_mutation(rig: Rig, defect: str) -> None:
    rig.decide()
    target = create_target(rig.target, rig.target_token, rig.key.public_key())
    gateway = create_gateway(
        rig.hop, rig.target_token, rig.key.public_key(), rig.clock, httpx.ASGITransport(app=target)
    )
    peer = httpx.ASGITransport(app=gateway)
    methods = []
    grant_carriers = []

    async def wire(request: httpx.Request) -> httpx.Response:
        method = json.loads(await request.aread())["method"]
        methods.append(method)
        if "x-opspilot-grant" in request.headers:
            grant_carriers.append(method)
        response = await peer.handle_async_request(request)
        if method != "tools/list":
            return response
        body = json.loads(await response.aread())
        catalog = body["result"]
        tools = catalog["tools"]
        # Corrupt the receipt tool even though the pending call is a mutation.
        tool = next(t for t in tools if t["name"] != APPLY)
        schema = tool["inputSchema"]
        field = schema["properties"]["execution_id"]
        if defect in ("page", "empty_cursor"):
            catalog["nextCursor"] = "more" if defect == "page" else ""
        elif defect == "missing":
            tools.remove(tool)
        elif defect == "duplicate":
            tool["name"] = APPLY
        elif defect == "unexpected":
            tool["name"] = "other"
        elif defect == "extra_property":
            schema["properties"]["other"] = {"type": "string"}
        elif defect == "constraint":
            field["enum"] = ["unsupported"]
        elif defect == "root_constraint":
            schema["additionalProperties"] = False
        elif defect == "wrong_type":
            field["type"] = "integer"
        elif defect == "duplicate_required":
            schema["required"].append("execution_id")
        elif defect == "wrong_argument":
            schema["properties"] = {"id": field}
            schema["required"] = ["id"]
        elif defect == "output_schema":
            tool["outputSchema"] = {"type": "object"}
        return httpx.Response(
            200,
            headers={"content-type": "application/json"},
            stream=httpx.ByteStream(json.dumps(body).encode()),
        )

    async with gateway.router.lifespan_context(gateway):
        rig.service.client = RecoveryClient(rig.hop, httpx.MockTransport(wire))
        await rig.service.drive(rig.pid)
    assert "tools/list" in methods and "tools/call" not in methods and not grant_carriers
    assert rig.snapshot()["reason"] == "mutation_not_sent" and rig.counts() == (0, 0)


def test_foreign_keys_reject_orphan_and_roll_back_finalization(rig: Rig) -> None:
    for _ in range(2):
        with connection(rig.repo.path) as db:
            assert db.execute("PRAGMA foreign_keys").fetchone() == (1,)
    with rig.store.transaction() as db:
        assert db.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    run = rig.repo.start_run(rig.incident, "order-service")
    orphan = Observation.from_result(uuid4(), "order-service", ProbeResult(outcome="timeout"))
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        rig.repo.finish_run(
            run, "failed", Conclusion(outcome="unresolved", reason="test", evidence_ids=[]), orphan
        )
    assert rig.repo.read_run(rig.incident, run).status == "running"
    assert rig.repo.get_observation(orphan.incident_id, orphan.run_id) is None


def test_migration_from_populated_v2_is_additive(rig: Rig, tmp_path: Path) -> None:
    path = tmp_path / "version2.sqlite3"
    # Build a separate v2 fixture using only its four original tables and indexes.
    names = ("incidents", "observations", "runs", "evidence")
    with closing(sqlite3.connect(rig.repo.path)) as source, closing(sqlite3.connect(path)) as old, old:
        for name in names:
            old.execute(
                source.execute(
                    "SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (name,)
                ).fetchone()[0]
            )
            for row in source.execute(f"SELECT * FROM {name}"):
                old.execute(f"INSERT INTO {name} VALUES ({','.join('?' for _ in row)})", row)
        for (sql,) in source.execute(
                "SELECT sql FROM sqlite_master WHERE tbl_name='evidence' AND type IN ('trigger','index') "
                "AND name NOT LIKE 'timeline_%' AND sql IS NOT NULL"
        ):
            old.execute(sql)
        old.execute(
            "INSERT INTO observations VALUES (?,?,?,?,?,?,?,?,?)",
            (
                str(uuid4()),
                str(uuid4()),
                str(rig.incident),
                "order-service",
                TOOL,
                "2026-12-01T00:00:00Z",
                "observed",
                1,
                "healthy",
            ),
        )
        old.execute("PRAGMA user_version=2")
        before = [old.execute(f"SELECT * FROM {n}").fetchall() for n in names]
    for _ in range(2):
        IncidentRepository(path).initialize()
        with connection(path) as db:
            assert db.execute("PRAGMA foreign_keys").fetchone() == (1,)
            assert db.execute("PRAGMA user_version").fetchone() == (5,)
            assert db.execute("PRAGMA foreign_key_check").fetchall() == []
            assert [db.execute(f"SELECT * FROM {n}").fetchall() for n in names] == before
    assert rig.counts() == (0, 0)
