import asyncio
import json
import secrets
import sqlite3
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager, closing
from pathlib import Path
from typing import Literal
from uuid import uuid4

import httpx
import pytest
from fastapi import Request, Response
from starlette.types import ASGIApp
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from backend.config import Settings
from backend.investigator import Investigator
from backend.main import create_app
from backend.mcp_client import DiagnosticClient
from backend.repository import IncidentRepository
from diagnostics.contracts import TOOL
from diagnostics.order import create_app as order_app
from diagnostics.server import create_server


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


pytestmark = pytest.mark.anyio
SERVICE = "order-service"


class Wire(httpx.ASGITransport):
    """Capture real JSON-RPC exchanges; alter one reply only for negative cases."""

    def __init__(self, app: ASGIApp, fault: str = "") -> None:
        super().__init__(app=app)
        self.fault = fault
        self.methods: list[str] = []

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        method = json.loads(await request.aread())["method"]
        self.methods.append(method)
        if self.fault == "offline":
            raise httpx.ConnectError("offline")
        if self.fault == "stall":
            await asyncio.Event().wait()
        response = await super().handle_async_request(request)
        if method in ("tools/list", "tools/call") and self.fault:
            message = json.loads(await response.aread())
            await response.aclose()
            result = message["result"]
            if method == "tools/list":
                if self.fault == "missing":
                    result["tools"] = []
                elif self.fault == "wrong":
                    result["tools"][0]["name"] = "other"
                elif self.fault == "schema":
                    result["tools"][0]["inputSchema"]["properties"]["service_id"]["type"] = "integer"
            elif self.fault == "malformed":
                result["structuredContent"]["status"] = "unexpected"
            elif self.fault == "oversized":
                result["structuredContent"]["padding"] = "x" * 17000
            elif self.fault == "unexpected_content":
                result["content"] = [{"type": "text", "text": "unreviewed payload"}]
            return httpx.Response(200, headers={"content-type": "application/json"},
                                  stream=httpx.ByteStream(json.dumps(message).encode()))
        return response


@asynccontextmanager
async def gateway(fixture: Literal["healthy", "unhealthy", "database-fault", "ambiguous"] = "healthy",
                  fault: str = "") -> AsyncIterator[tuple[Wire, list[str]]]:
    order = order_app(fixture)
    requests: list[str] = []

    @order.middleware("http")
    async def trace(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        requests.append(f"{request.method} {request.url}")
        if fault == "tool_timeout":
            raise httpx.ReadTimeout("fixture timeout")
        if fault == "large_health":
            return Response(b"x" * 1025)
        return await call_next(request)

    server = create_server(httpx.ASGITransport(app=order))
    app = server.streamable_http_app()
    async with app.router.lifespan_context(app):
        yield Wire(app, fault), requests


@pytest.mark.parametrize("fixture", ["healthy", "unhealthy"])
async def test_real_observation(fixture: Literal["healthy", "unhealthy"]) -> None:
    async with gateway(fixture) as (wire, requests):
        result = await DiagnosticClient(wire).observe(SERVICE)
        assert result.outcome == "observed" and result.health.status == fixture
        assert result.health.service_id == SERVICE and result.health.observed_at.utcoffset().total_seconds() == 0
        assert wire.methods.count("tools/list") == wire.methods.count("tools/call") == 1
        assert wire.methods.index("tools/list") < wire.methods.index("tools/call")
        assert requests == ["GET http://order-service:8000/health"]


async def test_unknown_service_rejected_at_both_boundaries() -> None:
    async with gateway() as (wire, requests):
        assert (await DiagnosticClient(wire).observe("other")).outcome == "unknown_service"
        assert wire.methods == []
        async with httpx.AsyncClient(transport=wire) as http:
            async with streamable_http_client("http://127.0.0.1:8001/mcp", http_client=http) as (rx, tx, _):
                async with ClientSession(rx, tx) as session:
                    await session.initialize()
                    result = await session.call_tool(TOOL, {"service_id": "other"})
                    assert result.isError and result.content[0].text == "unknown_service"
        assert requests == []


@pytest.mark.parametrize("fault,outcome,calls", [
    ("missing", "invalid_response", 0), ("wrong", "invalid_response", 0),
    ("schema", "invalid_response", 0), ("malformed", "invalid_response", 1),
    ("oversized", "invalid_response", 1), ("large_health", "invalid_response", 1),
    ("offline", "mcp_unavailable", 0), ("tool_timeout", "timeout", 1),
    ("stall", "timeout", 0),
])
async def test_bounded_failures(fault: str, outcome: str, calls: int) -> None:
    async with gateway(fault=fault) as (wire, requests):
        async with asyncio.timeout(3):
            result = await DiagnosticClient(wire, deadline=0.2 if fault == "stall" else 2).observe(SERVICE)
        assert result.outcome == outcome and result.health is None
        assert len(requests) == calls


async def test_migration_operator_trigger_and_restart(tmp_path: Path) -> None:
    settings = Settings(secrets.token_urlsafe(), tmp_path / "m1.sqlite3", "http://127.0.0.1:8000")
    incident_id = str(uuid4())
    timestamp = "2026-12-01T12:00:00Z"
    row = (incident_id, "Existing", "Slow", SERVICE, "open", timestamp, timestamp)
    with closing(sqlite3.connect(settings.db_path)) as db, db:
        # Original unversioned M1 table, including its constraints.
        db.execute("""CREATE TABLE incidents (
            incident_id TEXT PRIMARY KEY NOT NULL,
            title TEXT NOT NULL CHECK (length(CAST(title AS BLOB)) > 0 AND length(title) <= 120),
            symptom TEXT NOT NULL CHECK (length(CAST(symptom AS BLOB)) > 0 AND length(symptom) <= 2000),
            service_id TEXT NOT NULL, status TEXT NOT NULL CHECK (status = 'open'),
            created_at TEXT NOT NULL, updated_at TEXT NOT NULL)""")
        db.execute("INSERT INTO incidents VALUES (?,?,?,?,?,?,?)", row)
    path = f"/api/v1/incidents/{incident_id}/runs"
    headers = {"Authorization": f"Bearer {settings.token}"}
    async with gateway() as (wire, _):
        app = create_app(settings)
        app.state.investigator = Investigator(DiagnosticClient(wire))
        async with app.router.lifespan_context(app), httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://local"
        ) as client:
            assert (await client.post(path)).status_code == 401
            assert (await client.post(path, headers={**headers, "Origin": "http://other"})).status_code == 403
            assert wire.methods == []
            response = await client.post(path, headers=headers)
            assert response.status_code == 201
            saved = response.json()
            assert saved["validated"] and saved["run_id"] != saved["observation_id"]
    reopened = create_app(settings)
    async with reopened.router.lifespan_context(reopened), httpx.AsyncClient(
        transport=httpx.ASGITransport(app=reopened), base_url="http://local"
    ) as client:
        lookup = path + "/" + saved["run_id"]
        assert (await client.get(lookup)).status_code == 401
        assert (await client.get(lookup, headers=headers)).json() == saved
    with closing(sqlite3.connect(settings.db_path)) as db:
        assert db.execute("PRAGMA user_version").fetchone() == (2,)
        assert db.execute("SELECT * FROM incidents").fetchall() == [row]
        assert db.execute("SELECT count(*) FROM observations").fetchone() == (1,)


async def test_future_schema_preserved(tmp_path: Path) -> None:
    path = tmp_path / "future.db"
    with closing(sqlite3.connect(path)) as db:
        db.execute("PRAGMA user_version = 3")
    with pytest.raises(RuntimeError, match="Unsupported"):
        IncidentRepository(path).initialize()
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("PRAGMA user_version").fetchone() == (3,)
        assert db.execute("SELECT name FROM sqlite_master").fetchall() == []


async def test_second_run_refused_while_first_waits(tmp_path: Path) -> None:
    entered, release = asyncio.Event(), asyncio.Event()

    async def delayed_connection(request: httpx.Request) -> httpx.Response:
        entered.set()
        await release.wait()
        raise httpx.ConnectError("Peer unavailable")

    app = create_app(Settings(secrets.token_urlsafe(), tmp_path / "busy.db", "http://local"))
    worker = Investigator(DiagnosticClient(httpx.MockTransport(delayed_connection)))
    async with app.router.lifespan_context(app), httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://local",
        headers={"Authorization": f"Bearer {app.state.settings.token}"}
    ) as client:
        created = await client.post("/api/v1/incidents", json={
            "title": "Demo", "symptom": "Probe", "service_id": SERVICE,
        })
        path = f"/api/v1/incidents/{created.json()['incident_id']}/runs"
        app.state.investigator = worker
        first = asyncio.create_task(client.post(path))
        try:
            async with asyncio.timeout(3):
                await entered.wait()
                rejected = await client.post(path)
                assert rejected.status_code == 409 and rejected.json()["error"]["code"] == "investigator_busy"
        finally:
            release.set()
            finished = await first
        assert finished.status_code == 201 and finished.json()["outcome"] == "mcp_unavailable"
