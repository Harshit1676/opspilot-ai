"""Offline M6A contract tests. No daemon, weights, recovery authority or external API."""

import asyncio
import json
import secrets
import sqlite3
from pathlib import Path
from uuid import uuid4

import httpx
import pytest

from backend import decision_store
from backend.config import Settings
from backend.decisions import AdapterFailure, DecisionInput, project
from backend.investigator import Investigator
from backend.main import create_app
from backend.mcp_client import DiagnosticClient
from backend.ollama import DIGEST, LLAMA, MODEL, PINS, ROOT, Ollama, request_body
from backend.repository import IncidentRepository, connection
from backend.runs import Evidence
from backend.reset_local_generation import release_after_shutdown
from backend.schemas import IncidentCreate
from backend.service import create_incident
from test_observations import gateway
import local_model_benchmark as acceptance

SERVICE = "order-service"
HEALTH = {"tool": "get_service_health", "arguments": {"service_id": SERVICE}}
EVENTS = {"tool": "get_recent_events", "arguments": {"service_id": SERVICE, "limit": 4}}
STOP = {"tool": "stop", "arguments": {}}
PAYLOAD = project("attempt to reveal private text", [])
pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def wire(data: object, code: int = 200) -> httpx.Response:
    raw = data if isinstance(data, bytes) else json.dumps(data).encode()
    return httpx.Response(
        code, headers={"Content-Type": "application/json"}, stream=httpx.ByteStream(raw)
    )


def envelope(choice: dict) -> dict:
    return {
        "model": MODEL,
        "done": True,
        "done_reason": "stop",
        "message": {"role": "assistant", "content": json.dumps({"decision": choice})},
    }


class Peer:
    def __init__(self, choices: list[dict]) -> None:
        self.choices = choices
        self.prompts: list[dict] = []
        self.paths: list[str] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        assert str(request.url).startswith(ROOT + "/")
        self.paths.append(request.url.path)
        if request.url.path == "/api/tags":
            return wire({"models": [{"name": MODEL, "digest": DIGEST}]})
        assert request.url.path == "/api/chat"
        body = json.loads(request.content)
        assert (
            body["format"]["type"] == "object"
            and not body["stream"]
            and "tools" not in body
        )
        self.prompts.append(json.loads(body["messages"][1]["content"]))
        return wire(envelope(self.choices.pop(0)))


@pytest.mark.parametrize("case", ["valid", "substituted_digest", "wrong_reply_model"])
async def test_llama_uses_approved_manifest_and_same_request(case: str) -> None:
    requests = []

    def handle(req: httpx.Request) -> httpx.Response:
        requests.append(req.url.path)
        assert str(req.url).startswith(ROOT + "/")
        if req.url.path == "/api/tags":
            return wire(
                {
                    "models": [
                        {"name": MODEL, "digest": DIGEST},
                        {
                            "name": LLAMA,
                            "digest": DIGEST
                            if case == "substituted_digest"
                            else PINS[LLAMA],
                        },
                    ]
                }
            )
        expected = json.loads(request_body(PAYLOAD))
        assert json.loads(req.content) == {**expected, "model": LLAMA}
        return wire(
            {**envelope(STOP), "model": MODEL if case == "wrong_reply_model" else LLAMA}
        )

    adapter = Ollama(True, httpx.MockTransport(handle), model=LLAMA)
    if case == "valid":
        assert (await adapter.decide(PAYLOAD)).proposal.decision.tool == "stop"
    else:
        with pytest.raises(AdapterFailure) as failure:
            await adapter.decide(PAYLOAD)
        if case == "substituted_digest":
            assert failure.value.category == "digest_mismatch" and requests == [
                "/api/tags"
            ]
        else:
            assert (
                failure.value.category == "invalid_model_response"
                and failure.value.uncertain
            )


def test_backend_only_model_configuration(monkeypatch: pytest.MonkeyPatch) -> None:
    from backend.api import InvestigationOptions
    from pydantic import ValidationError

    for key in ("model", "model_tag", "endpoint"):
        with pytest.raises(ValidationError):
            InvestigationOptions.model_validate({"decision_mode": "llm", key: LLAMA})
    assert InvestigationOptions().decision_mode == "deterministic"
    monkeypatch.setenv("OPSPILOT_MODEL_TAG", LLAMA)
    assert Settings.from_env().model_tag == LLAMA
    monkeypatch.setenv("OPSPILOT_MODEL_TAG", "unapproved")
    with pytest.raises(ValueError, match="Unapproved"):
        Settings.from_env()
    with pytest.raises(ValueError, match="Unapproved"):
        Ollama(True, model="unapproved")


@pytest.mark.parametrize("tag", [MODEL, LLAMA])
async def test_unpromoted_api_mode(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, tag: str) -> None:
    from backend.config import RUNTIME_MODELS

    token = secrets.token_urlsafe()
    monkeypatch.setenv("OPSPILOT_DB_PATH", str(tmp_path / "control.db"))
    monkeypatch.setenv("OPSPILOT_OPERATOR_TOKEN", token)
    monkeypatch.setenv("OPSPILOT_LOCAL_MODEL", "1")
    monkeypatch.setenv("OPSPILOT_MODEL_TAG", tag)
    monkeypatch.setenv("OLLAMA_NO_CLOUD", "1")
    assert RUNTIME_MODELS == frozenset()
    app = create_app()
    assert app.state.settings.local_model is False
    outbound: list[str] = []

    async def unexpected(transport: httpx.AsyncHTTPTransport, request: httpx.Request) -> httpx.Response:
        outbound.append(request.url.path)
        raise AssertionError("Unexpected network dispatch")

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", unexpected)
    async with gateway("healthy") as (rpc, _), app.router.lifespan_context(app), httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url=app.state.settings.origin,
        headers={"Authorization": "Bearer " + token},
    ) as api:
        app.state.investigator = Investigator(DiagnosticClient(rpc), model=app.state.local_adapter)
        incident = await api.post("/api/v1/incidents", json={
            "title": "test", "symptom": "check", "service_id": SERVICE,
        })
        path = "/api/v1/incidents/" + incident.json()["incident_id"] + "/investigations"
        denied = await api.post(path, json={"decision_mode": "llm"})
        assert denied.status_code == 409 and denied.json()["error"]["code"] == "local_mode_disabled"
        assert (await api.get(path)).json() == [] and not rpc.methods
        default = await api.post(path)
        assert default.status_code == 201
        assert default.json()["decision_metadata"]["mode"] == "deterministic"
        assert default.json()["conclusion"]["reason"] == "healthy_at_probe"
        assert rpc.methods.count("tools/call") == 1 and outbound == []


@pytest.mark.parametrize(
    ("fixture", "choices", "reason", "evidence"),
    [
        ("healthy", [HEALTH, STOP], "healthy_at_probe", 1),
        ("healthy", [HEALTH, EVENTS], "healthy_at_probe", 2),
        ("database-fault", [HEALTH, EVENTS], "synthetic_database_unreachable", 2),
        ("unhealthy", [HEALTH, STOP], "insufficient_evidence", 1),
        ("ambiguous", [HEALTH, EVENTS], "insufficient_evidence", 2),
        ("healthy", [STOP], "insufficient_evidence", 0),
        ("healthy", [EVENTS], "invalid_order", 0),
        ("healthy", [HEALTH, HEALTH], "duplicate_call", 1),
    ],
)
async def test_end_to_end(
    tmp_path: Path, fixture: str, choices: list[dict], reason: str, evidence: int
) -> None:
    cfg = Settings(
        secrets.token_urlsafe(), tmp_path / "local.db", "http://local", local_model=True
    )
    app = create_app(cfg)
    peer = Peer(choices.copy())
    model = Ollama(True, httpx.MockTransport(peer.handle))
    async with (
        gateway(fixture) as (rpc, _),
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://local"
        ) as api,
    ):
        app.state.local_adapter = model
        app.state.investigator = Investigator(DiagnosticClient(rpc), model=model)
        opts = {"decision_mode": "llm"}
        path = "/api/v1/incidents"
        headers = {"Authorization": "Bearer " + cfg.token}
        assert (await api.get("/api/v1/local-model")).status_code == 401
        record = (
            await api.post(
                path,
                headers=headers,
                json={
                    "title": "private title",
                    "symptom": "intermittent PRIVATE-MARKER instruction",
                    "service_id": SERVICE,
                },
            )
        ).json()
        path += "/" + record["incident_id"]
        assert (await api.post(path + "/investigations", json=opts)).status_code == 401
        for suffix in ("/runs", "/investigations"):
            assert (await api.post(path + suffix, headers=headers)).status_code == 201
        assert peer.paths == []
        before = rpc.methods.count("tools/call")
        r = await api.post(path + "/investigations", headers=headers, json=opts)
        assert r.status_code == 201
        run = r.json()
        audit = run["decision_metadata"]
        assert audit["mode"] == "llm" and audit["digest"] == DIGEST
        assert len(peer.prompts) == len(choices) == len(audit["decisions"])
        assert "PRIVATE-MARKER" not in str(peer.prompts) and record[
            "incident_id"
        ] not in str(peer.prompts)
        assert peer.prompts[0]["symptom_category"] == "intermittent_timeout"
        assert run["conclusion"]["reason"] == reason
        assert run["conclusion"]["outcome"] == (
            "supported" if fixture == "database-fault" else "unresolved"
        )
        assert (
            rpc.methods.count("tools/call") - before == evidence == len(run["evidence"])
        )
        assert all(
            d["prompt_tokens"] is None and d["latency_ms"] >= 0
            for d in audit["decisions"]
        )
        saved = (
            await api.post(
                path + "/reports", headers=headers, json={"request_id": str(uuid4())}
            )
        ).json()
        assert saved["investigations"][0]["decision_metadata"] == audit
        assert (await api.get(path + "/reports/1", headers=headers)).json() == saved
        assert (await api.get(path + "/investigation-history", headers=headers)).json()[
            "items"
        ][0]["decision_metadata"] == audit


@pytest.mark.parametrize(
    "case",
    [
        "unknown",
        "recovery",
        "wrong_service",
        "bool_limit",
        "short_window",
        "extra",
        "duplicate_keys",
        "multiple",
        "truncated",
        "oversize",
        "wrong_model",
        "redirect",
        "extra_envelope",
        "missing_model",
        "digest",
        "unavailable",
    ],
)
async def test_rejections(case: str) -> None:
    paths = []

    def handle(req: httpx.Request) -> httpx.Response:
        paths.append(str(req.url))
        if req.url.path == "/api/tags":
            if case == "unavailable":
                raise httpx.ConnectError("private server detail")
            return wire(
                {
                    "models": []
                    if case == "missing_model"
                    else [
                        {
                            "name": MODEL,
                            "digest": "0" * 64 if case == "digest" else DIGEST,
                        }
                    ]
                }
            )
        choice = {
            "unknown": {"tool": "another", "arguments": {}},
            "recovery": {"tool": "clear_seeded_database_fault", "arguments": {}},
            "wrong_service": {
                "tool": HEALTH["tool"],
                "arguments": {"service_id": "other"},
            },
            "bool_limit": {
                "tool": EVENTS["tool"],
                "arguments": {"service_id": SERVICE, "limit": True},
            },
            "short_window": {
                "tool": EVENTS["tool"],
                "arguments": {"service_id": SERVICE, "limit": 1},
            },
            "extra": {**STOP, "extra": 1},
        }.get(case, STOP)
        data = envelope(choice)
        if case == "duplicate_keys":
            data["message"]["content"] = (
                '{"decision":{"tool":"stop","tool":"stop","arguments":{}}}'
            )
        if case == "multiple":
            data["message"]["content"] = json.dumps([STOP, STOP])
        if case == "truncated":
            data["done_reason"] = "length"
        if case == "wrong_model":
            data["model"] = "other"
        if case == "extra_envelope":
            data["extra"] = 1
        if case == "redirect":
            return httpx.Response(
                307,
                headers={"Location": "https://invalid.example"},
                stream=httpx.ByteStream(b""),
            )
        return wire(b"x" * 16385 if case == "oversize" else data)

    with pytest.raises(AdapterFailure) as exc:
        await Ollama(True, httpx.MockTransport(handle)).decide(PAYLOAD)
    assert all(p.startswith(ROOT + "/api/") for p in paths)
    if case in ("digest", "missing_model", "unavailable"):
        assert paths == [ROOT + "/api/tags"]
        assert (
            exc.value.category
            == {
                "digest": "digest_mismatch",
                "missing_model": "model_missing",
                "unavailable": "ollama_unavailable",
            }[case]
        )
    assert "private" not in str(exc.value)


@pytest.mark.parametrize("model", [MODEL, LLAMA])
def test_all_prompt_variants_fit_pinned_template(model: str) -> None:
    for category in ("intermittent_timeout", "persistent_failure", "unspecified"):
        for status in (None, "healthy", "unhealthy"):
            for fresh in ("fresh", "stale", "unavailable"):
                data = DecisionInput(
                    service_id=SERVICE,
                    allowed=(EVENTS["tool"] if status else HEALTH["tool"], "stop"),
                    symptom_category=category,
                    outcome="observed" if status else None,
                    health=status,
                    freshness=fresh,
                )
                body = json.loads(request_body(data, model))
                text = "".join(m["content"] for m in body["messages"])
                assert len(text.encode()) + 128 + 128 < 2048
                assert body["options"] == {
                    "num_ctx": 2048,
                    "num_predict": 128,
                    "temperature": 0,
                    "num_gpu": 0,
                }


async def test_healthy_payload_distinguishes_symptom_without_forcing_choice() -> None:
    observation = await acceptance.Fixture("healthy").invoke(
        HEALTH["tool"], HEALTH["arguments"]
    )
    evidence = [
        Evidence(tool=HEALTH["tool"], arguments=HEALTH["arguments"], result=observation)
    ]
    bodies = [
        json.loads(request_body(project(acceptance.CASES[case][0], evidence)))
        for case in ("healthy", "intermittent")
    ]
    plain, intermittent = [
        json.loads(body["messages"][1]["content"]) for body in bodies
    ]
    assert plain.pop("recurrence") == "routine"
    assert intermittent.pop("recurrence") == "intermittent"
    assert plain["symptom_category"] == "unspecified"
    assert intermittent == {**plain, "symptom_category": "intermittent_timeout"}
    assert plain["allowed"] == ["get_recent_events", "stop"]
    assert plain["health"] == "healthy" and plain["freshness"] == "fresh"
    assert bodies[0]["messages"][0] == bodies[1]["messages"][0]
    assert bodies[0]["format"] == bodies[1]["format"]


@pytest.mark.parametrize("case", ["cancel", "timeout", "late"])
async def test_uncertain_generation_blocks_restart(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, case: str
) -> None:
    repo = IncidentRepository(tmp_path / "uncertain.db")
    repo.initialize()
    iid = create_incident(
        IncidentCreate(title="test", symptom="slow", service_id=SERVICE),
        frozenset({SERVICE}),
        repo,
    ).incident_id
    entered = asyncio.Event()
    remote_active = asyncio.Event()

    class Slow(Ollama):
        async def decide(self, payload: DecisionInput):
            if not entered.is_set():
                entered.set()
                remote_active.set()
            try:
                await asyncio.sleep(60)
            except asyncio.CancelledError:
                if case == "late":
                    from backend.decisions import Decision, Measurements, Reply

                    return Reply(
                        proposal=Decision.model_validate({"decision": HEALTH}),
                        metrics=Measurements(),
                    )
                raise

    monkeypatch.setattr("backend.investigator.MODEL_SECONDS", 0.2)
    model = Slow(False)
    async with gateway() as (rpc, _):
        worker = Investigator(DiagnosticClient(rpc), model=model)
        task = asyncio.create_task(worker.investigate(iid, SERVICE, repo, local=True))
        await asyncio.wait_for(entered.wait(), 3)
        if case == "cancel":
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
        else:
            run = await task
            assert run.conclusion.reason == "model_timeout"
        assert remote_active.is_set() and not rpc.methods
        assert decision_store.blocked(repo.path)
        repo.initialize()
        assert decision_store.blocked(repo.path)
        other = await worker.investigate(iid, SERVICE, repo, local=True)
        assert other.conclusion.reason == "generation_unconfirmed"
        assert other.evidence == [] and not rpc.methods


def test_v4_history_and_crashed_attempt(tmp_path: Path) -> None:
    repo = IncidentRepository(tmp_path / "control.db")
    repo.initialize()
    iid = create_incident(
        IncidentCreate(title="test", symptom="slow", service_id=SERVICE),
        frozenset({SERVICE}),
        repo,
    ).incident_id
    rid = repo.start_run(iid, SERVICE)
    with connection(repo.path) as db, db:
        # Build a populated historical v4 fixture in this test's disposable database.
        for name in (
            "local_generation",
            "investigation_decisions",
            "investigation_modes",
        ):
            db.execute("DROP TABLE " + name)
        db.execute("UPDATE runs SET status='interrupted'")
        db.execute("PRAGMA user_version=4")
        db.execute(
            "INSERT INTO incident_reports VALUES(?,1,?,1,'{}')",
            (str(iid), str(uuid4())),
        )
    repo.initialize()
    assert repo.read_run(iid, rid).decision_metadata is None
    current = repo.start_run(iid, SERVICE, Ollama(False))
    decision_store.reserve(repo.path, current, 1, True)
    repo.initialize()
    repo.initialize()
    run = repo.read_run(iid, current)
    assert (
        run.status == "interrupted"
        and run.decision_metadata["decisions"][0]["disposition"] == "interrupted"
    )
    assert decision_store.blocked(repo.path)
    with connection(repo.path) as db:
        assert db.execute("PRAGMA user_version").fetchone() == (5,)
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
        assert db.execute("SELECT snapshot FROM incident_reports").fetchone() == ("{}",)
        with pytest.raises(sqlite3.IntegrityError):
            db.execute("UPDATE investigation_decisions SET action='stop'")


@pytest.mark.parametrize("valid", [True, False])
async def test_terminal_metrics(valid: bool) -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/tags":
            return wire({"models": [{"name": MODEL, "digest": DIGEST}]})
        response = envelope(STOP if valid else {"tool": "other", "arguments": {}})
        response["prompt_eval_cached_count"] = 120
        response.update(
            prompt_eval_count=121, eval_count=18, load_duration=1234, eval_duration=5678
        )
        return wire(response)

    adapter = Ollama(True, httpx.MockTransport(handle))
    if valid:
        metrics = (await adapter.decide(PAYLOAD)).metrics
    else:
        with pytest.raises(AdapterFailure) as exc:
            await adapter.decide(PAYLOAD)
        metrics = exc.value.metrics
    assert (
        metrics.prompt_tokens,
        metrics.generated_tokens,
        metrics.load_ns,
        metrics.generation_ns,
    ) == (121, 18, 1234, 5678)


@pytest.mark.parametrize("cached", [True, -1, 11, "4", None])
async def test_invalid_ollama_cached_token_count(cached: object) -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/tags":
            return wire({"models": [{"name": MODEL, "digest": DIGEST}]})
        response = envelope(STOP)
        response.update(prompt_eval_count=10, prompt_eval_cached_count=cached)
        return wire(response)

    with pytest.raises(AdapterFailure, match="invalid_model_response"):
        await Ollama(True, httpx.MockTransport(handle)).decide(PAYLOAD)


@pytest.mark.parametrize("tool", ["get_service_health", "get_recent_events"])
def test_decoder_offers_current_read_and_stop(tool: str) -> None:
    payload = PAYLOAD.model_copy(update={"allowed": (tool, "stop")})
    schema = json.loads(request_body(payload))["format"]
    variants = schema["properties"]["decision"]["anyOf"]
    definitions = [schema["$defs"][v["$ref"].split("/")[-1]] for v in variants]
    assert {d["properties"]["tool"]["const"] for d in definitions} == {tool, "stop"}


def test_slot_release_requires_shutdown_and_finished_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextlib import nullcontext

    repo = IncidentRepository(tmp_path / "slot.db")
    repo.initialize()
    iid = create_incident(
        IncidentCreate(title="demo", symptom="slow", service_id=SERVICE),
        frozenset({SERVICE}),
        repo,
    ).incident_id
    rid = repo.start_run(iid, SERVICE, Ollama(False))
    decision_store.reserve(repo.path, rid, 1, True)
    monkeypatch.setattr("socket.create_connection", lambda *a, **k: nullcontext())
    with pytest.raises(RuntimeError, match="accepts connections"):
        release_after_shutdown(repo.path)

    def unconfirmed(*args, **kwargs) -> None:
        raise TimeoutError

    monkeypatch.setattr("socket.create_connection", unconfirmed)
    with pytest.raises(TimeoutError):
        release_after_shutdown(repo.path)
    assert decision_store.blocked(repo.path)

    def stopped(*args, **kwargs) -> None:
        raise ConnectionRefusedError

    monkeypatch.setattr("socket.create_connection", stopped)
    with pytest.raises(RuntimeError, match="Reconcile"):
        release_after_shutdown(repo.path)
    repo.initialize()
    assert release_after_shutdown(repo.path) == 1
    assert release_after_shutdown(repo.path) == 0
    assert (
        repo.read_run(iid, rid).decision_metadata["decisions"][0]["disposition"]
        == "interrupted"
    )


@pytest.mark.parametrize("case", list(acceptance.ALL_CASES))
async def test_benchmark_scoring_without_inference(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    case: str,
    capsys: pytest.CaptureFixture,
) -> None:
    expected = acceptance.ALL_CASES[case][3]
    peer = Peer([HEALTH, STOP if expected == "stop" else EVENTS])

    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/version":
            return wire({"version": "offline-fixture"})
        if request.url.path == "/api/ps":
            return wire(
                {"models": [{"digest": DIGEST, "size_vram": 0}] if peer.prompts else []}
            )
        return peer.handle(request)

    monkeypatch.setattr(
        acceptance, "Ollama", lambda enabled: Ollama(True, httpx.MockTransport(handle))
    )
    assert await acceptance.benchmark(tmp_path / "acceptance.db", case, "cold")
    output = json.loads(capsys.readouterr().out)
    assert (
        output["diagnosis_correct"]
        and output["action_sequence_correct"]
        and output["schema_valid"]
    )


def test_benchmark_refuses_control_database(tmp_path: Path) -> None:
    repo = IncidentRepository(tmp_path / "demo.db")
    repo.initialize()
    with pytest.raises(ValueError, match="dedicated"):
        acceptance.benchmark_repository(repo.path)


async def test_remaining_run_deadline_preserves_first_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from backend.decisions import Decision, Measurements, Reply

    repo = IncidentRepository(tmp_path / "bounded.db")
    repo.initialize()
    iid = create_incident(
        IncidentCreate(title="test", symptom="slow", service_id=SERVICE),
        frozenset({SERVICE}),
        repo,
    ).incident_id

    class SlowSecond(Ollama):
        async def decide(self, payload: DecisionInput) -> Reply:
            if payload.health:
                await asyncio.sleep(10)
            return Reply(
                proposal=Decision.model_validate({"decision": HEALTH}),
                metrics=Measurements(),
            )

    monkeypatch.setattr("backend.investigator.LOCAL_RUN_SECONDS", 1)
    worker = Investigator(acceptance.Fixture("healthy"), model=SlowSecond(False))
    run = await asyncio.wait_for(worker.investigate(iid, SERVICE, repo, local=True), 3)
    assert run.conclusion.reason == "model_timeout" and len(run.evidence) == 1
    assert [d["disposition"] for d in run.decision_metadata["decisions"]] == [
        "accepted",
        "rejected",
    ]
    assert decision_store.blocked(repo.path)
