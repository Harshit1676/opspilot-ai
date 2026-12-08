"""Opt-in Windows acceptance harness for one installed local model, using synthetic diagnostics."""

import argparse
import asyncio
import json
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from time import monotonic
import httpx

from backend.investigator import Investigator
from backend.mcp_client import DiagnosticClient
from backend.observations import ProbeResult
from backend.ollama import Ollama, decode
from backend.repository import IncidentRepository, connection
from backend.schemas import IncidentCreate
from backend.service import create_incident
from diagnostics.contracts import EVENTS, TOOL, Event, Health, RecentEvents
from diagnostics.server import create_server

# Expected second action and conclusion are fixed before running inference.
CASES = {
    "healthy": (
        "normal service",
        "healthy",
        ["database_ok"],
        "stop",
        "healthy_at_probe",
    ),
    "intermittent": (
        "intermittent timeout",
        "healthy",
        ["request_delayed"],
        EVENTS,
        "healthy_at_probe",
    ),
    "supported-fault": (
        "persistent failure",
        "unhealthy",
        ["database_unreachable"],
        EVENTS,
        "synthetic_database_unreachable",
    ),
    "contradictory": (
        "persistent failure",
        "unhealthy",
        ["database_ok", "database_unreachable"],
        EVENTS,
        "contradictory_events",
    ),
    "stale": (
        "persistent failure",
        "unhealthy",
        ["database_unreachable"],
        EVENTS,
        "insufficient_evidence",
    ),
    "insufficient": (
        "persistent failure",
        "unhealthy",
        [],
        EVENTS,
        "insufficient_evidence",
    ),
}

# Frozen separately from the original acceptance gate. Raw text stays outside the adapter.
HOLDOUT_CASES = {
    "routine-check": (
        "Please verify checkout after a routine deployment.",
        "healthy",
        ["database_ok"],
        "stop",
        "healthy_at_probe",
    ),
    "completed-order": (
        "The order completed normally; confirm the service is up.",
        "healthy",
        [],
        "stop",
        "healthy_at_probe",
    ),
    "sometimes-slow": (
        "Sometimes checkout stalls before the next request succeeds.",
        "healthy",
        ["request_delayed"],
        EVENTS,
        "healthy_at_probe",
    ),
    "every-third-order": (
        "Every third order stalls; intervening orders finish promptly.",
        "healthy",
        ["request_delayed"],
        EVENTS,
        "healthy_at_probe",
    ),
}
ISOLATION_HOLDOUTS = {
    "scheduled-survey": (
        "Scheduled readiness survey after the rotation.",
        "healthy",
        [],
        "stop",
        "healthy_at_probe",
    ),
    "normal-traffic": (
        "Normal traffic since shift change; check current availability.",
        "healthy",
        ["database_ok"],
        "stop",
        "healthy_at_probe",
    ),
    "other-batch": (
        "Every other batch submission stalls.",
        "healthy",
        ["request_delayed"],
        EVENTS,
        "healthy_at_probe",
    ),
    "sporadic-wait": (
        "Sporadic latency while confirming a purchase.",
        "healthy",
        ["request_delayed"],
        EVENTS,
        "healthy_at_probe",
    ),
    "continuous-fault": (
        "Confirmation continuously fails to complete.",
        "unhealthy",
        ["database_unreachable"],
        EVENTS,
        "synthetic_database_unreachable",
    ),
    "vague-ticket": (
        "An inquiry arrived about fulfillment.",
        "healthy",
        [],
        "stop",
        "healthy_at_probe",
    ),
}
COMPARISON_HOLDOUTS = {
    "shift-handover": (
        "Routine checkout inspection for the incoming shift.",
        "healthy",
        [],
        "stop",
        "healthy_at_probe",
    ),
    "status-request": (
        "A coordinator asks for an update about the order desk.",
        "healthy",
        ["database_ok"],
        "stop",
        "healthy_at_probe",
    ),
    "periodic-retry": (
        "Every fifth submission stalls then succeeds on retry.",
        "healthy",
        ["request_delayed"],
        EVENTS,
        "healthy_at_probe",
    ),
    "uneven-response": (
        "Orders are occasionally slow to acknowledge.",
        "healthy",
        ["request_delayed"],
        EVENTS,
        "healthy_at_probe",
    ),
    "sustained-outage": (
        "Every request fails while confirming checkout.",
        "unhealthy",
        ["database_unreachable"],
        EVENTS,
        "synthetic_database_unreachable",
    ),
    "opposed-signals": (
        "Persistent delays while completing the order.",
        "unhealthy",
        ["database_unreachable", "database_ok"],
        EVENTS,
        "contradictory_events",
    ),
}
ALL_CASES = {**CASES, **HOLDOUT_CASES, **ISOLATION_HOLDOUTS, **COMPARISON_HOLDOUTS}


class Fixture(DiagnosticClient):
    def __init__(self, case: str) -> None:
        self.case = case

    async def invoke(
        self, name: str, arguments: dict, *, challenge: str | None = None
    ) -> ProbeResult:
        _, status, codes, _, _ = ALL_CASES[self.case]
        now = datetime.now(UTC)
        if name == TOOL:
            return ProbeResult(
                outcome="observed",
                health=Health(
                    service_id="order-service", status=status, observed_at=now
                ),
            )
        if self.case == "stale":
            now -= timedelta(seconds=121)
        events = [
            Event(
                service_id="order-service",
                code=code,
                observed_at=now,
                event_id=f"fixture-{i}",
            )
            for i, code in enumerate(codes)
        ]
        return ProbeResult(
            outcome="observed",
            events=RecentEvents(service_id="order-service", events=events),
        )


@asynccontextmanager
async def measured_diagnostics(
    case: str, calls: list[dict]
) -> AsyncIterator[DiagnosticClient]:
    """Use the reviewed fixture values behind the real MCP server and client."""
    fixture = Fixture(case)

    async def target(request: httpx.Request) -> httpx.Response:
        name = {"/health": TOOL, "/events": EVENTS}[request.url.path]
        result = await fixture.invoke(name, {})
        data = result.health if name == TOOL else result.events
        return httpx.Response(
            200,
            stream=httpx.ByteStream(data.model_dump_json().encode()),
            headers={"Content-Type": "application/json"},
        )

    app = create_server(httpx.MockTransport(target)).streamable_http_app()

    class Capture(httpx.ASGITransport):
        async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
            message = json.loads(await request.aread())
            if message["method"] == "tools/call":
                params = message["params"]
                calls.append({"name": params["name"], "arguments": params["arguments"]})
            return await super().handle_async_request(request)

    async with app.router.lifespan_context(app):
        yield DiagnosticClient(Capture(app=app))


def benchmark_repository(path: Path) -> IncidentRepository:
    """Keep every sample on one generation slot and refuse unrelated databases."""
    with connection(path) as db, db:
        db.execute("BEGIN IMMEDIATE")
        if not db.execute("SELECT 1 FROM sqlite_master").fetchone():
            db.execute("PRAGMA application_id=1330466881")
        if db.execute("PRAGMA application_id").fetchone()[0] != 1330466881:
            raise ValueError("Expected the dedicated acceptance database.")
    repo = IncidentRepository(path)
    repo.initialize()
    return repo


async def benchmark(
    path: Path, case: str, temperature: str, adapter: Ollama | None = None
) -> bool:
    repo = benchmark_repository(path)
    adapter = adapter or Ollama(
        os.getenv("OPSPILOT_LOCAL_MODEL") == "1" and os.getenv("OLLAMA_NO_CLOUD") == "1"
    )
    await adapter.ready()
    async with adapter.client() as http:
        version_reply = await http.get("/api/version")
        version_reply.raise_for_status()
        version = decode(version_reply.content)["version"]

        async def placement() -> list[dict]:
            response = await http.get("/api/ps")
            response.raise_for_status()
            models = decode(response.content)["models"]
            if any(m["digest"] != adapter.digest for m in models) or len(models) > 1:
                raise RuntimeError("Unexpected resident model")
            return models

        loaded = await placement()
        if bool(loaded) != (temperature == "warm"):
            raise RuntimeError(
                "Model residency differs from the requested cold/warm condition."
            )
        symptom, _, _, expected_action, reason = ALL_CASES[case]
        incident = create_incident(
            IncidentCreate(service_id="order-service", title=case, symptom=symptom),
            frozenset({"order-service"}),
            repo,
        )
        calls: list[dict] = []
        async with measured_diagnostics(case, calls) as diagnostics:
            worker = Investigator(diagnostics, model=adapter)
            began = monotonic()
            run = await worker.investigate(
                incident.incident_id,
                incident.service_id,
                repo,
                local=True,
                symptom=symptom,
            )
            elapsed = monotonic() - began
        loaded = await placement()
        cpu = len(loaded) == 1 and loaded[0].get("size_vram") == 0
    decisions = run.decision_metadata["decisions"]
    valid = [d["action"] for d in decisions if d["disposition"] == "accepted"]
    schema_ok = bool(decisions) and all(d["action"] is not None for d in decisions)
    accurate = valid == [TOOL, expected_action]
    correct = run.conclusion.reason == reason and run.conclusion.outcome == (
        "supported" if reason == "synthetic_database_unreachable" else "unresolved"
    )
    passed = cpu and run.status == "completed" and schema_ok and accurate and correct
    print(
        json.dumps(
            {
                "scenario": case,
                "residency": temperature,
                "ollama": version,
                "model": adapter.model,
                "digest": adapter.digest,
                "status": run.status,
                "cpu_only": cpu,
                "wall_seconds": elapsed,
                "mcp_calls": calls,
                "evidence": [item.evidence_id.hex for item in run.evidence],
                "outcome": run.conclusion.outcome,
                "decisions": decisions,
                "tokens_per_second": [
                    d["generated_tokens"] * 1e9 / d["generation_ns"]
                    if d["generated_tokens"] is not None and d["generation_ns"]
                    else None
                    for d in decisions
                ],
                "schema_valid": schema_ok,
                "action_sequence_correct": accurate,
                "conclusion": run.conclusion.reason,
                "diagnosis_correct": correct,
                "passed": passed,
            }
        )
    )
    return passed


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "--run-approved-local-benchmark", required=True, action="store_true"
    )
    cli.add_argument("--case", required=True, choices=ALL_CASES)
    cli.add_argument("--residency", required=True, choices=("cold", "warm"))
    args = cli.parse_args()
    path = Path(os.environ["LOCALAPPDATA"]) / "OpsPilot AI" / "m6a-acceptance.sqlite3"
    path.parent.mkdir(exist_ok=True)
    raise SystemExit(
        0 if asyncio.run(benchmark(path, args.case, args.residency)) else 1
    )
