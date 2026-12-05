"""Run Chromium against a real disposable FastAPI server; --compose uses the isolated live stack."""

import argparse
import asyncio
import base64
import json
import os
import secrets
import shutil
import socket
import subprocess
import tempfile
import threading
import time
from contextlib import AsyncExitStack, asynccontextmanager, contextmanager
from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from uuid import UUID, uuid4

import httpx
import uvicorn
from fastapi import FastAPI
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from backend.browser import Browser
from backend.config import Settings
from backend.investigator import Investigator
from backend.main import create_app
from backend.mcp_client import DiagnosticClient
from backend.observations import ProbeResult
from backend.recovery_client import RecoveryClient
from backend.recovery_executor import ApprovalAuthority, Recovery
from backend.recovery_store import RecoveryStore
from diagnostics.recovery_contract import Receipt
from diagnostics.recovery_server import create_gateway
from diagnostics.recovery_target import Target, create_target
from diagnostics.server import create_server


class PacedDiagnostics(DiagnosticClient):
    """Hold only the second read to make intermediate SQLite evidence observable on screen."""

    async def invoke(
        self, name: str, arguments: dict, *, challenge: str | None = None
    ) -> ProbeResult:
        if name == "get_recent_events":
            await asyncio.sleep(2)
        return await super().invoke(name, arguments, challenge=challenge)


def scenario(directory: Path, live: bool, case: str) -> None:
    key = Ed25519PrivateKey.generate()
    hop, target_token = secrets.token_urlsafe(), secrets.token_urlsafe()
    project = "opspilot-m5-" + uuid4().hex[:12]
    compose_env = {k: v for k, v in os.environ.items() if not k.startswith("OPSPILOT_")}
    compose_env.update(
        OPSPILOT_EXECUTOR_TOKEN=hop,
        OPSPILOT_TARGET_TOKEN=target_token,
        OPSPILOT_APPROVAL_PUBLIC_KEY=base64.b64encode(
            key.public_key().public_bytes_raw()
        ).decode(),
    )

    def compose(*args: str) -> str:
        return subprocess.check_output(
            [
                "docker",
                "compose",
                "-p",
                project,
                "-f",
                "compose.yaml",
                "-f",
                "compose.recovery.yaml",
                *args,
            ],
            env=compose_env,
            text=True,
        ).strip()

    class RecoveryWire(RecoveryClient):
        async def call(
            self, execution_id: UUID, grant: str | None = None
        ) -> Receipt | None:
            receipt = await super().call(execution_id, grant)
            if live and case == "unverified" and grant and receipt:
                await asyncio.to_thread(compose, "stop", "-t", "1", "diagnostics")
            return receipt

    @contextmanager
    def serve() -> Iterator[Settings]:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            origin = f"http://127.0.0.1:{sock.getsockname()[1]}"
            settings = Settings(
                secrets.token_urlsafe(),
                directory / "control.db",
                origin,
                browser_mode="loopback",
                operator="demo-operator",
            )
            app = create_app(settings)
            previous = app.router.lifespan_context

            @asynccontextmanager
            async def lifespan(application: FastAPI) -> AsyncIterator[None]:
                async with AsyncExitStack() as stack:
                    diagnostic, recovery_wire = PacedDiagnostics(), RecoveryWire(hop)
                    if not live:
                        peer = httpx.ASGITransport(
                            app=create_target(
                                Target(directory / "target.db"),
                                target_token,
                                key.public_key(),
                            )
                        )
                        recovery_app = create_gateway(
                            hop, target_token, key.public_key(), time.time, peer
                        )
                        diagnostic_app = create_server(peer).streamable_http_app()
                        for gateway in (recovery_app, diagnostic_app):
                            await stack.enter_async_context(
                                gateway.router.lifespan_context(gateway)
                            )
                        diagnostic = PacedDiagnostics(
                            httpx.ASGITransport(app=diagnostic_app)
                        )
                        recovery_wire = RecoveryWire(
                            hop, httpx.ASGITransport(app=recovery_app)
                        )
                    app.state.investigator = Investigator(diagnostic)
                    app.state.recovery = Recovery(
                        RecoveryStore(settings.db_path, time.time),
                        settings.operator,
                        ApprovalAuthority(key),
                        recovery_wire,
                        diagnostic,
                    )
                    await stack.enter_async_context(previous(application))
                    yield

            app.router.lifespan_context = lifespan
            server = uvicorn.Server(
                uvicorn.Config(app, access_log=False, log_level="error")
            )
            thread = threading.Thread(
                target=server.run, kwargs={"sockets": [sock]}, daemon=True
            )
            thread.start()
            try:
                for _ in range(200):
                    if server.started:
                        break
                    if not thread.is_alive():
                        raise RuntimeError("Dashboard server failed to start")
                    time.sleep(0.05)
                else:
                    raise RuntimeError("Dashboard startup timeout")
                yield settings
            finally:
                server.should_exit = True
                thread.join(15)
                if thread.is_alive():
                    raise RuntimeError("Dashboard failed to stop")

    if live:
        assert set(compose("config", "--services").splitlines()) == {
            "order-service",
            "diagnostics",
            "recovery",
        }
        assert not compose("ps", "--all", "--quiet")
    try:
        if live:
            compose("up", "--build", "-d")
            for _ in range(40):
                if asyncio.run(DiagnosticClient().observe("order-service")).health:
                    break
                time.sleep(0.5)
            else:
                raise RuntimeError("Live diagnostics unavailable")
        for phase in ("workflow", "restart"):
            with serve() as settings:
                # The browser child receives only a short-lived pairing code. Masking in Playwright
                # uses a password field; disable traces/video and never print the code.
                env = {
                    k: v for k, v in os.environ.items() if not k.startswith("OPSPILOT_")
                }
                env.update(
                    M5_ORIGIN=settings.origin,
                    M5_PAIR=Browser(settings).issue(),
                    M5_CASE=case,
                    M5_PHASE=phase,
                    M5_LIVE="1" if live else "0",
                )
                subprocess.run(
                    [
                        shutil.which("node"),
                        "node_modules/@playwright/test/cli.js",
                        "test",
                        "--grep",
                        phase,
                    ],
                    cwd="frontend",
                    env=env,
                    check=True,
                )
        if live:
            query = (
                "import sqlite3; db=sqlite3.connect('file:/var/lib/opspilot/target.sqlite3?mode=ro',uri=True); "
                "print(db.execute('select effects,(select count(*) from receipts) from fixture').fetchone())"
            )
            counts = compose("exec", "-T", "order-service", "python", "-c", query)
            assert counts == ("(0, 0)" if case == "denied" else "(1, 1)")
            print(
                json.dumps({"case": case, "effects_and_receipts": counts}), flush=True
            )
    finally:
        if live:
            compose("down", "--volumes", "--rmi", "local")
            assert not compose("ps", "--all", "--quiet")
            print("Cleaned " + project, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--compose", action="store_true")
    live = parser.parse_args().compose
    for case in ("approved", "denied", "unverified") if live else ("approved",):
        with tempfile.TemporaryDirectory() as directory:
            scenario(Path(directory), live, case)
