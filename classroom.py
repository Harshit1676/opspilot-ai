"""Windows classroom launcher. All control files live in this user's private demo directory."""

import asyncio
import base64
import csv
import hashlib
import json
import os
import secrets
import socket
import sqlite3
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import TypeVar
from uuid import uuid4

import httpx
import uvicorn
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from backend.browser import Browser
from backend.config import Settings
from backend.main import create_app
from backend.mcp_client import DiagnosticClient
from diagnostics.recovery_contract import APPLY, LOOKUP

T = TypeVar("T")
ROOT = Path(__file__).resolve().parent
HOME = (
    Path(os.environ["LOCALAPPDATA"])
    / "OpsPilot AI"
    / ("classroom-" + hashlib.sha256(str(ROOT).lower().encode()).hexdigest()[:10])
)
URL = "http://127.0.0.1:8000"
IMAGE = "opspilot-classroom:demo"


@contextmanager
def lock(name: str) -> Iterator[None]:
    import msvcrt

    with (HOME / name).open("a+b") as handle:
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        try:
            yield
        finally:
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)


def running() -> bool:
    try:
        with lock("server.lock"):
            return False
    except PermissionError:
        return True


def settings() -> dict[str, str]:
    path = HOME / "classroom.json"
    if not path.exists():
        key = Ed25519PrivateKey.generate()
        data = {
            k: secrets.token_urlsafe(32)
            for k in ("OPERATOR_TOKEN", "EXECUTOR_TOKEN", "TARGET_TOKEN")
        }
        data.update(
            APPROVAL_PRIVATE_KEY=base64.b64encode(key.private_bytes_raw()).decode(),
            APPROVAL_PUBLIC_KEY=base64.b64encode(
                key.public_key().public_bytes_raw()
            ).decode(),
            project="opspilot-class-" + uuid4().hex[:12],
        )
        temp = path.with_suffix(".tmp")
        temp.write_text(json.dumps(data), encoding="utf-8")
        temp.replace(path)
    return json.loads(path.read_text(encoding="utf-8"))


def compose(*args: str) -> str:
    data = settings()
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("OPSPILOT_", "COMPOSE_"))
    }
    for k in ("EXECUTOR_TOKEN", "TARGET_TOKEN", "APPROVAL_PUBLIC_KEY"):
        env["OPSPILOT_" + k] = data[k]
    cmd = [
        "docker",
        "compose",
        "--env-file",
        "NUL",
        "-p",
        data["project"],
        "-f",
        "compose.yaml",
        "-f",
        "compose.recovery.yaml",
        "-f",
        "compose.classroom.yaml",
        *args,
    ]
    return subprocess.check_output(cmd, env=env, text=True, timeout=100).strip()


def counts() -> str:
    return compose(
        "exec",
        "-T",
        "order-service",
        "python",
        "-c",
        "import sqlite3; c=sqlite3.connect('file:/var/lib/opspilot/target.sqlite3?mode=ro',uri=True); print(c.execute('select active,effects,(select count(*) from receipts) from fixture').fetchone())",
    )


async def check_gateways() -> str:
    result = await DiagnosticClient().observe("order-service")
    if not result.health:
        raise RuntimeError("Diagnostic MCP is not ready")
    async with httpx.AsyncClient(
        trust_env=False,
        headers={"Authorization": "Bearer " + settings()["EXECUTOR_TOKEN"]},
    ) as http:
        async with (
            streamable_http_client("http://127.0.0.1:8002/mcp", http_client=http) as (
                rx,
                tx,
                _,
            ),
            ClientSession(rx, tx) as session,
        ):
            await session.initialize()
            if {t.name for t in (await session.list_tools()).tools} != {APPLY, LOOKUP}:
                raise RuntimeError("Unexpected recovery catalog")
    return result.health.status


def wait_for(check: Callable[[], T], label: str, seconds: int = 60) -> T:
    end = time.monotonic() + seconds
    while True:
        try:
            return check()
        except Exception as exc:
            if time.monotonic() >= end:
                raise RuntimeError(
                    f"{label} did not become ready ({type(exc).__name__})"
                ) from exc
            time.sleep(1)


def docker_ready() -> None:
    def engine() -> None:
        subprocess.run(
            ["docker", "info", "--format", "{{.ServerVersion}}"],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=8,
        )

    try:
        engine()
    except subprocess.SubprocessError:
        print("Starting Docker Desktop; waiting for the Linux engine...", flush=True)
        subprocess.Popen(
            [str(Path(os.environ["ProgramFiles"]) / "Docker/Docker/Docker Desktop.exe")]
        )
        wait_for(engine, "Docker Desktop Linux engine", 120)


def dashboard() -> None:
    with httpx.Client(base_url=URL, trust_env=False, timeout=2) as http:
        if (
            not running()
            or http.get("/health").json() != {"status": "ok"}
            or 'id="root"' not in http.get("/").text
        ):
            raise RuntimeError("Classroom API or dashboard unavailable")


async def serve() -> None:
    # Hold the ownership lock only while we own the actual loopback listener.
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 8000))
        listener.listen()
        listener.setblocking(False)
        with lock("server.lock"):
            await serve_listener(listener)


async def serve_listener(listener: socket.socket) -> None:
    app = create_app(Settings.from_env())

    class ClassroomServer(uvicorn.Server):
        async def shutdown(self, sockets: list[socket.socket] | None = None) -> None:
            # Start the Uvicorn fallback clock only after admitted writes (and
            # their recovery background tasks) have released their request scopes.
            await app.state.shutdown.drain()
            await super().shutdown(sockets)

    server = ClassroomServer(
        uvicorn.Config(
            app, host="127.0.0.1", port=8000, access_log=False,
            timeout_graceful_shutdown=5,
        )
    )

    async def monitor() -> None:
        while not (HOME / "stop.request").exists():
            await asyncio.sleep(0.25)
        server.should_exit = True

    task = asyncio.create_task(monitor())
    try:
        await server.serve(sockets=[listener])
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        (HOME / "stop.request").unlink(missing_ok=True)


def stop_server() -> None:
    if running():
        (HOME / "stop.request").touch()
        for _ in range(120):
            if not running():
                break
            time.sleep(0.25)
        else:
            raise RuntimeError("Backend is still draining. Containers preserved. Retry stop.bat.")
    (HOME / "stop.request").unlink(missing_ok=True)


def pair() -> None:
    dashboard()
    print(
        "Single-use code (5 minutes; keep private):",
        Browser(Settings.from_env()).issue(),
        flush=True,
    )


GATEWAYS = {"diagnostics": 8001, "recovery": 8002}


def containers() -> dict[str, dict]:
    """Compose scopes ps to the private project. Support array and JSON-lines output."""
    raw = compose("ps", "--all", "--format", "json")
    rows = json.loads(raw) if raw.startswith("[") else [json.loads(row) for row in raw.splitlines()]
    return {row["Service"]: row for row in rows}


def owns_binding(row: dict, port: int) -> bool:
    return row.get("State") == "running" and any(
        p.get("URL") == "127.0.0.1" and p.get("Protocol") == "tcp"
        and p.get("PublishedPort") == port and p.get("TargetPort") == port
        for p in row.get("Publishers") or []
    )


def check_bindings(before: dict[str, dict], backend: bool) -> None:
    for service, port in {"backend": 8000, **GATEWAYS}.items():
        if service == "backend" and backend:
            dashboard()
            continue
        if service in GATEWAYS and owns_binding(before.get(service, {}), port):
            continue
        if backend or before.get(service, {}).get("State") == "running":
            raise RuntimeError(f"Classroom {service} does not own its expected port {port}.")
        with socket.socket() as sock:
            try:
                sock.bind(("127.0.0.1", port))
                sock.listen()
            except OSError as exc:
                raise RuntimeError(f"Loopback port {port} for {service} is unavailable.") from exc


def rollback_services(before: dict[str, dict]) -> None:
    # Never delete target data. Keep any previously running or stopped services.
    if not before:
        compose("down")
        return
    after = containers()
    created = [name for name in after if name not in before]
    started = [name for name, row in after.items() if row["State"] == "running"
               and before.get(name, {}).get("State") != "running"]
    if started:
        compose("stop", *started)
    if created:
        compose("rm", "-f", *created)


def start_services() -> None:
    marker = HOME / "stop.request"
    backend = running()
    if backend and marker.exists():
        raise RuntimeError("Backend is stopping. Retry stop.bat before startup.")
    if not backend:
        marker.unlink(missing_ok=True)
    before = containers()
    check_bindings(before, backend)
    child = None
    try:
        if not backend:
            print("Starting project services (offline)...", flush=True)
            compose("up", "-d", "--no-recreate", "--no-build", "--pull", "never")
        live = containers()
        if not all(owns_binding(live.get(name, {}), port) for name, port in GATEWAYS.items()):
            raise RuntimeError("Classroom gateway port ownership could not be verified.")
        status = wait_for(
            lambda: asyncio.run(asyncio.wait_for(check_gateways(), 5)), "MCP services"
        )
        print("Target:", status, "(active fault, effects, receipts):", counts(), flush=True)
        if status == "healthy":
            print("Fixture already repaired. Use reset-demo.bat before the next demonstration.")
        if not backend:
            with (HOME / "server.log").open("ab") as log:
                child = subprocess.Popen(
                    [sys.executable, __file__, "serve"], stdin=subprocess.DEVNULL,
                    stdout=log, stderr=log, creationflags=subprocess.CREATE_NO_WINDOW,
                )
        wait_for(dashboard, "FastAPI and production dashboard", 20)
        print("Dashboard:", URL, flush=True)
        pair()
        os.startfile(URL)
    except (Exception, KeyboardInterrupt) as exc:
        if not backend:
            if child is not None and child.poll() is None:
                marker.touch()
                # A timeout deliberately leaves the request and containers intact.
                child.wait(timeout=30)
            if running():
                raise RuntimeError("Backend still running. Retry stop.bat; containers preserved.") from exc
            marker.unlink(missing_ok=True)
            rollback_services(before)
        raise


def main(action: str) -> None:
    os.chdir(ROOT)
    HOME.mkdir(parents=True, exist_ok=True)
    sid = next(
        csv.reader(
            [
                subprocess.check_output(
                    ["whoami", "/user", "/fo", "csv", "/nh"], text=True
                ).strip()
            ]
        )
    )[1]
    subprocess.run(
        [
            "icacls",
            str(HOME),
            "/inheritance:r",
            "/grant:r",
            f"*{sid}:(OI)(CI)F",
            "*S-1-5-18:(OI)(CI)F",
        ],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    if action == "serve":
        asyncio.run(serve())
        return
    with lock("command.lock"):
        cfg = settings()
        for k in list(os.environ):
            if k.startswith("OPSPILOT_"):
                del os.environ[k]
        for k in ("OPERATOR_TOKEN", "EXECUTOR_TOKEN", "APPROVAL_PRIVATE_KEY"):
            os.environ["OPSPILOT_" + k] = cfg[k]
        os.environ.update(
            OPSPILOT_DB_PATH=str(HOME / "control.sqlite3"),
            OPSPILOT_ORIGIN=URL,
            OPSPILOT_OPERATOR_ID="classroom-operator",
            OPSPILOT_BROWSER_MODE="loopback",
            OPSPILOT_LOCAL_MODEL="0",
            OLLAMA_NO_CLOUD="1",
        )
        if action == "pair":
            pair()
            return
        if action == "reset":
            if (
                input(
                    "Type RESET to discard ONLY the classroom target fixture and its receipts; keep incident records: "
                )
                != "RESET"
            ):
                print("Reset cancelled.")
                return
        if action in ("reset", "stop"):
            stop_server()
            if action == "reset" and (HOME / "control.sqlite3").exists():
                with sqlite3.connect(
                    (HOME / "control.sqlite3").as_uri() + "?mode=ro", uri=True
                ) as db:
                    if db.execute(
                        "select count(*) from recoveries where state not in ('resolved','unresolved','failed')"
                    ).fetchone()[0]:
                        raise RuntimeError(
                            "Pending or uncertain recovery. Restart and review before resetting."
                        )
            compose("down", *(["--volumes"] if action == "reset" else []))
            print(
                "Classroom stopped. Records preserved.",
                "Next startup seeds a fresh fault." if action == "reset" else "",
            )
            return
        if action == "status":
            print(compose("ps"), counts(), asyncio.run(check_gateways()))
            dashboard()
            return
        if action != "start":
            raise ValueError("Unknown action")
        print(
            "Checking Docker, production dashboard and local classroom image...",
            flush=True,
        )
        docker_ready()
        if not (ROOT / "frontend/dist/index.html").is_file():
            raise RuntimeError(
                "Missing frontend/dist. Build the dashboard before class."
            )
        subprocess.run(
            ["docker", "image", "inspect", IMAGE, "--format", "{{.Id}}"],
            check=True,
            stdout=subprocess.DEVNULL,
        )
        start_services()


if __name__ == "__main__":
    try:
        main(sys.argv[1])
    except Exception as exc:
        print(
            "Classroom launcher failed:",
            exc,
            "\nServer log:",
            HOME / "server.log",
            file=sys.stderr,
        )
        sys.exit(1)
