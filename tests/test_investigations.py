import json
import secrets
import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

import httpx
import pytest

from backend.config import Settings
from backend.investigator import Investigator, State, Choice, choose, conclude
from backend.main import create_app
from backend.mcp_client import DiagnosticClient
from backend.observations import ProbeResult
from backend.repository import IncidentRepository
from backend.runs import Evidence
from diagnostics.contracts import EVENTS, TOOL, Event, Health, RecentEvents
from test_observations import SERVICE, gateway

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.mark.parametrize("fixture,outcome,calls", [
    ("healthy", "unresolved", [TOOL]),
    ("database-fault", "supported", [TOOL, EVENTS]),
    ("ambiguous", "unresolved", [TOOL, EVENTS]),
])
async def test_graph_and_durable_order(fixture: str, outcome: str, calls: list[str], tmp_path: Path) -> None:
    settings = Settings(secrets.token_urlsafe(), tmp_path / "demo.db", "http://local")
    app = create_app(settings)
    async with gateway(fixture) as (wire, gets):
        async def inspect(request: httpx.Request) -> httpx.Response:
            rpc = json.loads(await request.aread())
            if rpc["method"] == "tools/call":
                with closing(sqlite3.connect(settings.db_path)) as db:
                    assert db.execute("SELECT count(*) FROM runs WHERE status='running'").fetchone()[0] == 1
                    count = db.execute("SELECT count(*) FROM evidence WHERE run_id IN (SELECT run_id FROM runs WHERE status='running')").fetchone()[0]
                    assert count == calls.index(rpc["params"]["name"])
            return await wire.handle_async_request(request)

        app.state.investigator = Investigator(DiagnosticClient(httpx.MockTransport(inspect)))
        async with app.router.lifespan_context(app), httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://local"
        ) as client:
            headers = {"Authorization": "Bearer " + settings.token}
            incident = (await client.post("/api/v1/incidents", headers=headers, json={
                "title": "probe", "symptom": "delayed", "service_id": SERVICE,
            })).json()
            path = f"/api/v1/incidents/{incident['incident_id']}/investigations"
            assert (await client.post(path)).status_code == 401
            assert (await client.post(path, headers={**headers, "Origin": "http://other"})).status_code == 403
            assert wire.methods == []
            previous = set()
            for _ in range(2):
                response = await client.post(path, headers=headers)
                assert response.status_code == 201
                run = response.json()
                assert run["status"] == "completed"
                assert run["conclusion"]["outcome"] == outcome
                assert [e["tool"] for e in run["evidence"]] == calls
                ids = {e["evidence_id"] for e in run["evidence"]}
                assert ids == set(run["conclusion"]["evidence_ids"]) and not ids.intersection(previous)
                previous = ids
                assert (await client.get(path, headers=headers)).json()[0] == run["run_id"]
                lookup = path + "/" + run["run_id"]
                assert (await client.get(lookup)).status_code == 401
                assert (await client.get(lookup, headers=headers)).json() == run
                if outcome == "supported":
                    event = run["evidence"][1]["result"]["events"]["events"][0]
                    assert run["conclusion"]["event_ids"] == [event["event_id"]]
            assert wire.methods.count("tools/call") == wire.methods.count("tools/list") == 2 * len(calls)
            assert all(method.startswith("GET http://order-service:8000/") for method in gets)


@pytest.mark.parametrize("case,reason", [
    ("unknown", "invalid_choice"), ("args", "invalid_choice"), ("repeat", "duplicate_call"),
    ("budget", "step_budget"), ("deadline", "time_budget"), ("unexpected", "unexpected_failure"),
    ("offline", "mcp_unavailable"), ("malformed", "invalid_response"), ("oversized", "invalid_response"),
])
async def test_policy_and_failure_boundaries(case: str, reason: str, tmp_path: Path) -> None:
    app = create_app(Settings(secrets.token_urlsafe(), tmp_path / "policy.db", "http://local"))
    async with gateway("unhealthy", case if case in {"offline","malformed","oversized"} else "") as (wire, _):
        def policy(state: State) -> Choice | None:
            if case == "unknown":
                return {"tool":"other", "arguments":{"service_id":SERVICE}}
            if case == "args":
                return {"tool":EVENTS, "arguments":{"service_id":SERVICE,"limit":True}}
            if case == "repeat":
                return {"tool":TOOL, "arguments":{"service_id":SERVICE}}
            return choose(state)

        async def transport(request: httpx.Request) -> httpx.Response:
            if case == "unexpected":
                raise RuntimeError("private transport diagnostic")
            return await wire.handle_async_request(request)

        app.state.investigator = Investigator(DiagnosticClient(httpx.MockTransport(transport)), policy,
                                              max_steps=1 if case == "budget" else 2,
                                              seconds=0 if case == "deadline" else 8)
        async with app.router.lifespan_context(app), httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://local",
            headers={"Authorization":"Bearer "+app.state.settings.token}
        ) as client:
            incident = (await client.post("/api/v1/incidents", json={
                "title":"probe","symptom":"delayed","service_id":SERVICE})).json()
            result = (await client.post(f"/api/v1/incidents/{incident['incident_id']}/investigations")).json()
            assert result["status"] == "failed"
            assert result["conclusion"]["outcome"] == "unresolved"
            assert result["conclusion"]["reason"] == reason
            assert "private transport diagnostic" not in str(result)
            assert wire.methods.count("tools/call") <= 1


@pytest.mark.parametrize("codes,age", [([], 0), (["database_ok","database_unreachable"], 0),
                                       (["database_unreachable"], 600)])
async def test_missing_contradictory_or_stale_events(codes: list[str], age: int) -> None:
    now = datetime.now(UTC)
    events = [Event(service_id=SERVICE, event_id=f"evt-{i}", code=code, observed_at=now-timedelta(seconds=age))
              for i,code in enumerate(codes)]
    items = [Evidence(tool=TOOL, arguments={"service_id":SERVICE}, result=ProbeResult(outcome="observed", health=Health(
                 service_id=SERVICE,status="unhealthy",observed_at=now))),
             Evidence(tool=EVENTS, arguments={"service_id":SERVICE,"limit":4}, result=ProbeResult(outcome="observed", events=RecentEvents(
                 service_id=SERVICE, events=events)))]
    assert conclude(items).outcome == "unresolved"


async def test_upgrade_m2_and_reconcile_abandoned_run(tmp_path: Path) -> None:
    path = tmp_path / "m2.db"
    incident, legacy_run, observation = (str(uuid4()) for _ in range(3))
    stamp = "2026-12-01T01:02:03Z"
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("CREATE TABLE incidents (incident_id TEXT PRIMARY KEY,title,symptom,service_id,status,created_at,updated_at)")
        db.execute("CREATE TABLE observations (run_id TEXT PRIMARY KEY, observation_id, incident_id, service_id,tool_name,observed_at,outcome,validated,health_status)")
        db.execute("INSERT INTO incidents VALUES (?,?,?,?,?,?,?)",(incident,"old","slow",SERVICE,"open",stamp,stamp))
        db.execute("INSERT INTO observations VALUES (?,?,?,?,?,?,?,?,?)",
                   (legacy_run,observation,incident,SERVICE,TOOL,stamp,"observed",1,"healthy"))
        db.execute("PRAGMA user_version=1")
    repo = IncidentRepository(path)
    repo.initialize()
    assert str(repo.get_observation(UUID(incident),UUID(legacy_run)).observation_id) == observation
    run_id = repo.start_run(UUID(incident), SERVICE)
    item = Evidence(tool=TOOL, arguments={"service_id":SERVICE}, result=ProbeResult(outcome="timeout"))
    repo.append_evidence(run_id,item)
    IncidentRepository(path).initialize()
    run = repo.read_run(UUID(incident),run_id)
    assert run.status == "interrupted" and run.evidence == [item]
    assert run.conclusion.outcome == "unresolved" and run.conclusion.evidence_ids == [item.evidence_id]
    with closing(sqlite3.connect(path)) as db:
        for sql in ("DELETE FROM evidence", "UPDATE evidence SET payload='{}'"):
            with pytest.raises(sqlite3.IntegrityError, match="immutable"):
                db.execute(sql)


@pytest.mark.parametrize("fault", ["malformed", "oversized", "unexpected_content"])
async def test_invalid_event_reply(fault: str) -> None:
    async with gateway("database-fault", fault) as (wire, gets):
        result = await DiagnosticClient(wire).invoke(EVENTS, {"service_id": SERVICE, "limit": 1})
        assert result.outcome == "invalid_response" and result.events is None
        assert gets == ["GET http://order-service:8000/events?limit=1"]


@pytest.mark.parametrize("limit", [0, 5, True, "2", 1.5])
async def test_event_limits_before_dispatch(limit: object) -> None:
    async with gateway() as (wire, _):
        result = await DiagnosticClient(wire).invoke(EVENTS, {"service_id": SERVICE, "limit": limit})
        assert result.outcome == "invalid_request" and wire.methods == []
