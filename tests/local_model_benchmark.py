"""Opt-in Windows acceptance harness for one installed local model, using synthetic diagnostics."""

import argparse
import asyncio
import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from time import monotonic

from backend.config import Settings
from backend.investigator import Investigator
from backend.mcp_client import DiagnosticClient
from backend.observations import ProbeResult
from backend.ollama import DIGEST, MODEL, Ollama, decode
from backend.repository import IncidentRepository, connection
from backend.schemas import IncidentCreate
from backend.service import create_incident
from diagnostics.contracts import EVENTS, TOOL, Event, Health, RecentEvents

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


class Fixture(DiagnosticClient):
    def __init__(self, case: str) -> None:
        self.case = case

    async def invoke(
        self, name: str, arguments: dict, *, challenge: str | None = None
    ) -> ProbeResult:
        _, status, codes, _, _ = CASES[self.case]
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


async def benchmark(path: Path, case: str, temperature: str) -> bool:
    repo = benchmark_repository(path)
    adapter = Ollama(Settings.from_env().local_model)
    await adapter.ready()
    async with adapter.client() as http:
        version_reply = await http.get("/api/version")
        version_reply.raise_for_status()
        version = decode(version_reply.content)["version"]

        async def placement() -> list[dict]:
            response = await http.get("/api/ps")
            response.raise_for_status()
            return [
                m for m in decode(response.content)["models"] if m["digest"] == DIGEST
            ]

        loaded = await placement()
        if bool(loaded) != (temperature == "warm"):
            raise RuntimeError(
                "Model residency differs from the requested cold/warm condition."
            )
        symptom, _, _, expected_action, reason = CASES[case]
        incident = create_incident(
            IncidentCreate(service_id="order-service", title=case, symptom=symptom),
            frozenset({"order-service"}),
            repo,
        )
        worker = Investigator(Fixture(case), model=adapter)
        began = monotonic()
        run = await worker.investigate(
            incident.incident_id, incident.service_id, repo, local=True, symptom=symptom
        )
        elapsed = monotonic() - began
        loaded = await placement()
        cpu = len(loaded) == 1 and loaded[0].get("size_vram") == 0
    decisions = run.decision_metadata["decisions"]
    valid = [d["action"] for d in decisions if d["disposition"] == "accepted"]
    schema_ok = bool(decisions) and all(d["action"] is not None for d in decisions)
    accurate = valid == [TOOL, expected_action]
    correct = run.conclusion.reason == reason and run.conclusion.outcome == (
        "supported" if case == "supported-fault" else "unresolved"
    )
    passed = cpu and run.status == "completed" and schema_ok and accurate and correct
    print(
        json.dumps(
            {
                "scenario": case,
                "residency": temperature,
                "ollama": version,
                "model": MODEL,
                "digest": DIGEST,
                "cpu_only": cpu,
                "wall_seconds": elapsed,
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
    cli.add_argument("--case", required=True, choices=CASES)
    cli.add_argument("--residency", required=True, choices=("cold", "warm"))
    args = cli.parse_args()
    path = Path(os.environ["LOCALAPPDATA"]) / "OpsPilot AI" / "m6a-acceptance.sqlite3"
    path.parent.mkdir(exist_ok=True)
    raise SystemExit(
        0 if asyncio.run(benchmark(path, args.case, args.residency)) else 1
    )
