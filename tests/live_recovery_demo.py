"""Operator-run Compose walkthrough: python -m tests.live_recovery_demo (from repo root)."""

import asyncio
import base64
import json
import os
import secrets
import subprocess
import tempfile
import time
from pathlib import Path
from uuid import UUID, uuid4

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient

from backend.config import Settings
from backend.main import create_app
from backend.mcp_client import DiagnosticClient
from backend.recovery_client import RecoveryClient
from backend.recovery_executor import ApprovalAuthority, Recovery
from backend.recovery_store import RecoveryStore
from diagnostics.recovery_contract import Receipt


def demonstrate() -> None:
    key = Ed25519PrivateKey.generate()
    executor_token = secrets.token_urlsafe()
    project = "opspilot-m4-" + uuid4().hex[:12]
    env = {
        **os.environ,
        "OPSPILOT_EXECUTOR_TOKEN": executor_token,
        "OPSPILOT_TARGET_TOKEN": secrets.token_urlsafe(),
        "OPSPILOT_APPROVAL_PUBLIC_KEY": base64.b64encode(key.public_key().public_bytes_raw()).decode(),
    }
    env.pop("OPSPILOT_APPROVAL_PRIVATE_KEY", None)
    env.pop("OPSPILOT_OPERATOR_TOKEN", None)

    def compose(*args: str) -> str:
        command = [
            "docker",
            "compose",
            "-p",
            project,
            "-f",
            "compose.yaml",
            "-f",
            "compose.recovery.yaml",
            *args,
        ]
        return subprocess.check_output(command, env=env, text=True).strip()

    assert set(compose("config", "--services").splitlines()) == {"order-service", "diagnostics", "recovery"}
    assert not compose("ps", "--all", "--quiet")
    print(f"Disposable project {project}", flush=True)

    class DemoClient(RecoveryClient):
        def __init__(self, scenario: str) -> None:
            super().__init__(executor_token)
            self.scenario = scenario

        async def call(self, execution_id: UUID, grant: str | None = None) -> Receipt | None:
            receipt = await super().call(execution_id, grant)
            if grant and receipt and self.scenario == "lost_response":
                # Drop a real committed response at the control-plane boundary.
                return None
            if grant and receipt and self.scenario == "failed_verification":
                compose("stop", "-t", "1", "diagnostics")
            return receipt

    for case in ("success", "denied", "lost_response", "failed_verification"):
        try:
            compose("up", "--build", "-d")
            for _ in range(30):
                probe = asyncio.run(DiagnosticClient().observe("order-service"))
                if probe.health and probe.health.status == "unhealthy":
                    break
                time.sleep(0.5)
            else:
                raise RuntimeError("Synthetic target did not become ready")
            with tempfile.TemporaryDirectory() as temp:
                settings = Settings(secrets.token_urlsafe(), Path(temp) / "control.db", "http://local")
                app = create_app(settings)
                app.state.recovery = Recovery(
                    RecoveryStore(settings.db_path, time.time),
                    "demo-operator",
                    ApprovalAuthority(key),
                    DemoClient(case),
                    DiagnosticClient(),
                )
                with TestClient(app, headers={"Authorization": "Bearer " + settings.token}) as http:
                    incident = (
                        http.post(
                            "/api/v1/incidents",
                            json={
                                "title": "orders stalled",
                                "symptom": "timeout",
                                "service_id": "order-service",
                            },
                        )
                        .raise_for_status()
                        .json()
                    )
                    path = "/api/v1/incidents/" + incident["incident_id"]
                    run = http.post(path + "/investigations").raise_for_status().json()
                    proposal = (
                        http.post(path + "/recoveries", json={"run_id": run["run_id"]})
                        .raise_for_status()
                        .json()
                    )
                    path += "/recoveries/" + proposal["proposal_id"]
                    decision = "deny" if case == "denied" else "approve"
                    http.post(
                        path + "/decisions",
                        json={"revision": 1, "digest": proposal["digest"], "decision": decision},
                    ).raise_for_status()
                    record = http.get(path).raise_for_status().json()
                    inspect_sql = (
                        "import sqlite3; db=sqlite3.connect('file:/var/lib/opspilot/target.sqlite3?mode=ro',uri=True); "
                        "print(db.execute('select effects,(select count(*) from receipts) from fixture').fetchone())"
                    )
                    counts = compose("exec", "-T", "order-service", "python", "-c", inspect_sql)
                    kinds = [e["kind"] for e in record["events"]]
                    print(
                        json.dumps(
                            {
                                "case": case,
                                "proposal": proposal["proposal_id"],
                                "execution": record["execution_id"],
                                "state": record["state"],
                                "reason": record["reason"],
                                "events": kinds,
                                "effects_and_receipts": counts,
                            }
                        ),
                        flush=True,
                    )
                    expected = {
                        "success": "resolved",
                        "denied": "unresolved",
                        "lost_response": "resolved",
                        "failed_verification": "unresolved",
                    }[case]
                    assert record["state"] == expected and counts == (
                        "(0, 0)" if case == "denied" else "(1, 1)"
                    )
                    if case == "lost_response":
                        assert kinds.count("dispatch") == kinds.count("lookup") == 1
                    if case == "failed_verification":
                        assert record["receipt"]["outcome"] == "applied" and kinds.count("probe") == 2
        finally:
            # Only this invocation's newly allocated disposable target volume is removed.
            compose("down", "--volumes", "--rmi", "local")
            assert not compose("ps", "--all", "--quiet")


if __name__ == "__main__":
    demonstrate()
