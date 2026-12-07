"""Browser authority, additive migration and dashboard read-model regressions."""

import asyncio
import json
import secrets
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi import Request
from fastapi.testclient import TestClient

from backend.browser import Browser, SESSION, digest
from backend.config import Settings
from backend.dashboard import events
from backend.errors import ApiError
from backend.main import create_app
from backend.repository import IncidentRepository, connection
from test_recovery import Rig

ORIGIN = "http://127.0.0.1:8080"
BODY = {"title": "Orders delayed", "symptom": "timeout", "service_id": "order-service"}
INC = "/api/v1/incidents"


def settings(path: Path) -> Settings:
    return Settings(
        secrets.token_urlsafe(),
        path,
        ORIGIN,
        browser_mode="loopback",
        operator="student",
    )


def pair(client: TestClient, browser: Browser) -> dict[str, str]:
    result = client.post(
        SESSION, headers={"Origin": ORIGIN}, json={"code": browser.issue()}
    )
    result.raise_for_status()
    return {"Origin": ORIGIN, "X-CSRF-Token": result.json()["csrf"]}


@pytest.mark.parametrize(
    "mode,origin",
    [
        ("loopback", "http://localhost"),
        ("loopback", "http://example.com"),
        ("https", ORIGIN),
        ("https", "https://demo.test/foo"),
    ],
)
def test_cookie_mode_rejects_invalid_origin(
    tmp_path: Path, mode: str, origin: str
) -> None:
    with pytest.raises(ValueError):
        Browser(replace(settings(tmp_path / "db"), origin=origin, browser_mode=mode))


def test_pairing_atomic_rotation_expiry_and_limit(tmp_path: Path) -> None:
    config = settings(tmp_path / "control")
    IncidentRepository(config.db_path).initialize()
    now = [1000.0]
    b = Browser(config, lambda: now[0])
    old, code = b.issue(), b.issue()
    with pytest.raises(ApiError):
        b.consume(old)

    def consume(_: int) -> str:
        try:
            return b.consume(code)[0]
        except ApiError:
            return ""

    with ThreadPoolExecutor(max_workers=4) as pool:
        winners = list(filter(None, pool.map(consume, range(4))))
    assert len(winners) == 1
    new_sid, csrf = b.consume(b.issue())
    with connection(config.db_path) as db:
        with pytest.raises(ApiError):
            b.validate(db, digest(winners[0]), "student")
        assert b.validate(db, digest(new_sid), "student") == csrf
        assert db.execute("SELECT digest FROM browser_sessions").fetchone()[
            0
        ] == digest(new_sid)
        now[0] += 900
        with pytest.raises(ApiError):
            b.validate(db, digest(new_sid), "student")
    code = b.issue()
    now[0] += 300
    with pytest.raises(ApiError):
        b.consume(code)
    code = b.issue()
    for _ in range(8):
        with pytest.raises(ApiError):
            b.consume("wrong")
    with pytest.raises(ApiError) as limited:
        b.consume(code)
    assert limited.value.status == 429


@pytest.mark.parametrize(
    "fault",
    [
        "no-origin",
        "null",
        "duplicate-origin",
        "wrong-origin",
        "no-csrf",
        "wrong-csrf",
        "duplicate-csrf",
        "mixed",
        "duplicate-cookie",
        "duplicate-bearer",
    ],
)
def test_strict_auth(tmp_path: Path, fault: str) -> None:
    app = create_app(settings(tmp_path / "db"))
    with TestClient(app, base_url=ORIGIN) as http:
        headers = list(pair(http, app.state.browser).items())
        if fault.endswith("origin") or fault == "null":
            headers = [h for h in headers if h[0] != "Origin"]
            headers += {
                "no-origin": [],
                "null": [("Origin", "null")],
                "wrong-origin": [("Origin", ORIGIN + "/")],
                "duplicate-origin": [("Origin", ORIGIN)] * 2,
            }[fault]
        elif fault.endswith("csrf"):
            headers = [h for h in headers if h[0] != "X-CSRF-Token"]
            headers += {
                "no-csrf": [],
                "wrong-csrf": [("X-CSRF-Token", "x")],
                "duplicate-csrf": [("X-CSRF-Token", "x")] * 2,
            }[fault]
        elif fault == "duplicate-cookie":
            value = http.cookies.get(app.state.browser.cookie)
            headers.append(
                ("Cookie", f"opspilot_loopback={value}; opspilot_loopback={value}")
            )
        else:
            headers.append(("Authorization", "Bearer " + app.state.settings.token))
            if fault == "duplicate-bearer":
                http.cookies.clear()
                headers.append(headers[-1])
        res = http.post(INC, json=BODY, headers=headers)
        assert res.status_code == (
            401 if fault in ("mixed", "duplicate-cookie", "duplicate-bearer") else 403
        )
        assert res.headers["cache-control"] == "no-store"
        with connection(app.state.settings.db_path) as db:
            assert db.execute("SELECT COUNT(*) FROM incidents").fetchone()[0] == 0


def test_login_origin_content_cookie_logout_and_host(tmp_path: Path) -> None:
    config = replace(
        settings(tmp_path / "db"), browser_mode="https", origin="https://demo.test"
    )
    app = create_app(config)
    with TestClient(app, base_url=config.origin) as http:
        body = {"code": app.state.browser.issue()}
        assert http.post(SESSION, json=body).status_code == 403
        assert (
            http.post(
                SESSION, content="{}", headers={"Origin": config.origin}
            ).status_code
            == 415
        )
        res = http.post(SESSION, json=body, headers={"Origin": config.origin})
        cookie = res.headers["set-cookie"]
        assert all(
            s in cookie
            for s in (
                "__Host-opspilot=",
                "Path=/",
                "HttpOnly",
                "SameSite=strict",
                "Secure",
            )
        )
        assert "Domain" not in cookie
        assert http.get(SESSION, headers={"Host": "foreign.invalid"}).status_code == 403
        assert (
            http.delete(
                SESSION,
                headers={"Origin": config.origin, "X-CSRF-Token": res.json()["csrf"]},
            ).status_code
            == 204
        )
        assert http.get(SESSION).status_code == 401


@pytest.mark.parametrize(
    "case", ["logout_first", "expired_first", "identity_changed", "approval_first"]
)
def test_authority_inside_decision_transaction(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, case: str
) -> None:
    rig = Rig(tmp_path)
    app = create_app(settings(rig.repo.path))
    app.state.recovery = rig.service
    original = rig.store.decide

    async def defer_drive(pid: str) -> None:
        pass  # Inspect durable authorization before any dispatch.

    monkeypatch.setattr(rig.service, "drive", defer_drive)
    with TestClient(app, base_url=ORIGIN) as http:
        headers = pair(http, app.state.browser)

        def interleave(*args, **kwargs) -> None:
            # Request authentication has already succeeded. Serialize another writer first.
            with connection(rig.repo.path) as db, db:
                if case == "logout_first":
                    db.execute("DELETE FROM browser_sessions")
                elif case == "expired_first":
                    db.execute("UPDATE browser_sessions SET expires=0")
                elif case == "identity_changed":
                    db.execute("UPDATE browser_sessions SET operator='different'")
            original(*args, **kwargs)

        monkeypatch.setattr(rig.store, "decide", interleave)
        res = http.post(
            f"{INC}/{rig.incident}/recoveries/{rig.pid}/decisions",
            headers=headers,
            json={
                "revision": 1,
                "digest": rig.snapshot()["digest"],
                "decision": "approve",
            },
        )
        expected = int(case == "approval_first")
        assert res.status_code == (202 if expected else 401)
        if expected:
            assert http.delete(SESSION, headers=headers).status_code == 204
        with connection(rig.repo.path) as db:
            for table in ("recovery_decisions", "recovery_intents"):
                assert (
                    db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
                    == expected
                )
        assert rig.counts() == (0, 0)


def test_populated_v3_and_repeat_init(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    rig.decide("deny")
    old = tmp_path / "historical.db"
    # Construct an independent historical fixture; preserve the source database.
    with connection(rig.repo.path) as src, connection(old) as db, db:
        src.backup(db)
        for (name,) in db.execute(
            "SELECT name FROM sqlite_master WHERE type='trigger' AND name LIKE 'timeline_%'"
        ).fetchall():
            db.execute(f"DROP TRIGGER {name}")
        for n in (
            "local_generation",
            "investigation_decisions",
            "investigation_modes",
            "browser_pairings",
            "browser_sessions",
            "incident_events",
            "incident_reports",
        ):
            db.execute(f"DROP TABLE {n}")
        db.execute("PRAGMA user_version=3")
        tables = [
            r[0]
            for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")
        ]
        before = {n: db.execute(f"SELECT * FROM {n}").fetchall() for n in tables}
    for _ in range(2):
        IncidentRepository(old).initialize()
        with connection(old) as db:
            assert db.execute("PRAGMA user_version").fetchone()[0] == 5
            assert not db.execute("PRAGMA foreign_key_check").fetchall()
            assert not db.execute("SELECT * FROM incident_events").fetchall()
            assert before == {
                n: db.execute(f"SELECT * FROM {n}").fetchall() for n in tables
            }


def test_event_rollback_and_report_snapshot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rig = Rig(tmp_path)
    app = create_app(settings(rig.repo.path))
    path = f"{INC}/{rig.incident}"
    with TestClient(app, base_url=ORIGIN) as http:
        headers = pair(http, app.state.browser)
        first = http.get(path + "/timeline").json()
        assert [int(e["id"].split(".")[1]) for e in first["items"]] == list(
            range(1, len(first["items"]) + 1)
        )
        assert first["items"][-1]["recovery_event"] is not None
        with pytest.raises(sqlite3.IntegrityError), connection(rig.repo.path) as db, db:
            db.execute(
                "INSERT INTO runs VALUES(?,?,?,'running',NULL)",
                (str(uuid4()), str(rig.incident), "order-service"),
            )
            db.execute("INSERT INTO evidence VALUES('a','b','orphan','{}')")
        assert first == http.get(path + "/timeline").json()
        body = {"request_id": str(uuid4())}
        old = http.post(path + "/reports", json=body, headers=headers).json()
        rig.decide("deny")
        assert (
            old
            == http.post(path + "/reports", json=body, headers=headers).json()
            == http.get(path + "/reports/1").json()
        )
        new = http.post(
            path + "/reports", json={"request_id": str(uuid4())}, headers=headers
        ).json()
        assert new["recoveries"][0]["decision"]["operator_id"] == "student"
        assert (
            old["recoveries"][0]["decision"] is None
            and old["version"] + 1 == new["version"]
        )
        assert old["investigations"][0]["conclusion"]["evidence_ids"]
        assert (
            http.get(path + "/timeline", params={"cursor": first["high_water"]}).json()[
                "items"
            ][0]["kind"]
            == "decision_deny"
        )
        monkeypatch.setattr("backend.dashboard.MAX_REPORT", 100)
        assert (
            http.post(
                path + "/reports", json={"request_id": str(uuid4())}, headers=headers
            ).status_code
            == 413
        )
        assert len(http.get(path + "/reports").json()["items"]) == 2


def test_stream_replay_revocation_no_idle_renewal_and_cursor_checks(
    tmp_path: Path,
) -> None:
    rig = Rig(tmp_path)
    app = create_app(settings(rig.repo.path))
    with TestClient(app, base_url=ORIGIN) as http:
        pair(http, app.state.browser)
        path = f"{INC}/{rig.incident}/events"
        for cursor, status in (
            ("bad", 422),
            (f"{uuid4()}.0", 422),
            (f"{rig.incident}.999", 409),
        ):
            assert (
                http.get(path, headers={"Last-Event-ID": cursor}).status_code == status
            )
        sid = digest(http.cookies.get(app.state.browser.cookie))

        async def exercise() -> None:
            async def receive() -> dict:
                await asyncio.sleep(10)
                return {"type": "http.disconnect"}

            request = Request(
                {
                    "type": "http",
                    "app": app,
                    "headers": [(b"last-event-id", f"{rig.incident}.1".encode())],
                    "state": {"session": sid},
                },
                receive,
            )
            stream = await events(rig.incident, request)
            generator = stream.body_iterator
            assert "connected" in await anext(generator)
            assert f"{rig.incident}.2" in await anext(generator)
            await generator.aclose()
            assert app.state.stream_count == 0
            stream = await events(rig.incident, request)
            assert await anext(stream.body_iterator)
            with connection(rig.repo.path) as db, db:
                assert (
                    touched
                    == db.execute("SELECT touched FROM browser_sessions").fetchone()[0]
                )
                db.execute("DELETE FROM browser_sessions")
            with pytest.raises(StopAsyncIteration):
                await anext(stream.body_iterator)
            assert app.state.stream_count == 0

        with connection(rig.repo.path) as db:
            touched = db.execute("SELECT touched FROM browser_sessions").fetchone()[0]
        passive = http.get(
            f"{INC}/{rig.incident}/investigation-history",
            headers={"X-OpsPilot-Passive": "1"},
        )
        assert passive.status_code == 200
        asyncio.run(exercise())


def test_intermediate_evidence_during_pending_post(tmp_path: Path) -> None:
    import httpx
    from backend.investigator import Investigator
    from backend.mcp_client import DiagnosticClient
    from backend.observations import ProbeResult
    from test_observations import gateway

    async def check() -> None:
        app = create_app(settings(tmp_path / "db"))
        waiting, release = asyncio.Event(), asyncio.Event()

        class Controlled(DiagnosticClient):
            async def invoke(
                self, name: str, arguments: dict, *, challenge: str | None = None
            ) -> ProbeResult:
                if name == "get_recent_events":
                    waiting.set()
                    await release.wait()
                return await super().invoke(name, arguments, challenge=challenge)

        async with (
            gateway("database-fault") as (transport, _),
            app.router.lifespan_context(app),
        ):
            app.state.investigator = Investigator(Controlled(transport))
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url=ORIGIN,
                headers={"Authorization": "Bearer " + app.state.settings.token},
            ) as http:
                created = (await http.post(INC, json=BODY)).json()
                path = INC + "/" + created["incident_id"]
                post = asyncio.create_task(http.post(path + "/investigations"))
                try:
                    await asyncio.wait_for(waiting.wait(), 4)
                    assert not post.done()
                    history = (await http.get(path + "/investigation-history")).json()[
                        "items"
                    ][0]
                    assert (
                        history["status"] == "running" and len(history["evidence"]) == 1
                    )
                    timeline = (await http.get(path + "/timeline")).json()
                    assert (
                        timeline["items"][-1]["resource"]
                        == history["evidence"][0]["evidence_id"]
                    )
                finally:
                    release.set()
                    result = await post
                assert (
                    result.status_code == 201 and result.json()["status"] == "completed"
                )

    asyncio.run(check())


@pytest.mark.parametrize("token", [None, "incorrect"])
def test_rejected_csrf_preserves_original_deadline(
    tmp_path: Path, token: str | None
) -> None:
    config = settings(tmp_path / "control.db")
    app = create_app(config)
    now = [1000.0]
    app.state.browser = Browser(config, lambda: now[0])
    with TestClient(app, base_url=ORIGIN) as http:
        login = http.post(
            SESSION,
            headers={"Origin": ORIGIN},
            json={"code": app.state.browser.issue()},
        )
        assert login.json()["expires_at"] == 1900
        now[0] = 1899
        headers = {"Origin": ORIGIN}
        if token is not None:
            headers["X-CSRF-Token"] = token
        assert http.post(INC, headers=headers, json=BODY).status_code == 403
        assert (
            http.get(SESSION, headers={"X-OpsPilot-Passive": "1"}).json()["expires_at"]
            == 1900
        )
        now[0] = 1900
        assert http.get(SESSION).status_code == 401


def test_frozen_timeline_and_attribution_after_restart(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    config = settings(rig.repo.path)
    path = f"{INC}/{rig.incident}"
    body = {"request_id": str(uuid4())}
    with TestClient(create_app(config), base_url=ORIGIN) as http:
        headers = pair(http, http.app.state.browser)
        before = http.get(path + "/timeline/snapshot").json()
        first = http.post(path + "/reports", headers=headers, json=body).json()
        assert first["snapshot_format"] == 2 and first["saved_by"] == "student"
        assert (
            first["timeline"] == before["items"]
            and first["cutoff"] == before["high_water"]
        )
        rig.seed()
        rig.decide("deny")
        later = http.post(
            path + "/reports", headers=headers, json={"request_id": str(uuid4())}
        ).json()
        assert later["timeline"][: len(first["timeline"])] == first["timeline"]
        assert later["timeline"][-2]["kind"] == "decision_deny"
        assert later["recoveries"][0]["decision"]["operator_id"] == "student"
        counts = http.get("/api/v1/dashboard").json()["recoveries_by_state"]
        assert counts["unresolved"] == 1 and sum(counts.values()) == 1
    with TestClient(create_app(config), base_url=ORIGIN) as http:
        headers = pair(http, http.app.state.browser)
        assert http.get(path + "/reports/1").json() == first
        assert http.post(path + "/reports", headers=headers, json=body).json() == first


def test_legacy_report_projection_is_read_only(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    config = settings(rig.repo.path)
    path = f"{INC}/{rig.incident}/reports"
    request_id = str(uuid4())
    with TestClient(create_app(config), base_url=ORIGIN) as http:
        headers = pair(http, http.app.state.browser)
        record = http.post(
            path, headers=headers, json={"request_id": str(uuid4())}
        ).json()
        for field in ("timeline", "saved_by", "snapshot_format"):
            del record[field]
        record["version"] = 2
        original = json.dumps(record)
        with connection(config.db_path) as db, db:
            db.execute(
                "INSERT INTO incident_reports VALUES(?,?,?,?,?)",
                (str(rig.incident), 2, request_id, record["created"], original),
            )
        legacy = http.get(path + "/2").json()
        assert legacy["snapshot_format"] == 1 and legacy["missing_history"]
        assert legacy["saved_by"] is legacy["timeline"] is None
        assert (
            http.post(path, headers=headers, json={"request_id": request_id}).json()
            == legacy
        )
        with connection(config.db_path) as db:
            assert (
                db.execute(
                    "SELECT snapshot FROM incident_reports WHERE version=2"
                ).fetchone()[0]
                == original
            )


def test_report_includes_full_timeline_beyond_stream_window(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = settings(tmp_path / "history.db")
    with TestClient(create_app(cfg), base_url=ORIGIN) as http:
        headers = pair(http, http.app.state.browser)
        iid = http.post(INC, headers=headers, json=BODY).json()["incident_id"]
        with connection(cfg.db_path) as db, db:
            db.executemany(
                "INSERT INTO runs VALUES(?,?,?,'running',NULL)",
                [(str(uuid4()), iid, "order-service") for _ in range(205)],
            )
        path = INC + "/" + iid
        recent = http.get(path + "/timeline/snapshot").json()
        assert len(recent["items"]) == 200 and recent["items"][0]["id"] == iid + ".7"
        report = http.post(
            path + "/reports", headers=headers, json={"request_id": str(uuid4())}
        ).json()
        assert [e["id"] for e in report["timeline"]] == [
            f"{iid}.{n}" for n in range(1, 207)
        ]
        without_events = json.dumps(
            {**report, "timeline": []}, separators=(",", ":")
        ).encode()
        monkeypatch.setattr("backend.dashboard.MAX_REPORT", len(without_events) + 100)
        assert (
            http.post(
                path + "/reports", headers=headers, json={"request_id": str(uuid4())}
            ).status_code
            == 413
        )
        assert len(http.get(path + "/reports").json()["items"]) == 1


def test_absolute_expiry_despite_activity(tmp_path: Path) -> None:
    config = settings(tmp_path / "db")
    IncidentRepository(config.db_path).initialize()
    now = [1000.0]
    b = Browser(config, lambda: now[0])
    sid, _ = b.consume(b.issue())
    with connection(config.db_path) as db, db:
        while now[0] < 1000 + 28800:
            b.validate(db, digest(sid), "student", touch=True)
            now[0] += 600
        with pytest.raises(ApiError):
            b.validate(db, digest(sid), "student")


def test_pagination_scoping_and_read_only_reports(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    app = create_app(settings(rig.repo.path))
    with TestClient(app, base_url=ORIGIN) as http:
        headers = pair(http, app.state.browser)
        for _ in range(3):
            http.post(INC, headers=headers, json=BODY).raise_for_status()
        first = http.get(INC, params={"limit": 2}).json()
        second = http.get(
            INC, params={"limit": 2, "cursor": first["next_cursor"]}
        ).json()
        assert len({i["incident_id"] for i in first["items"] + second["items"]}) == 4
        path = f"{INC}/{rig.incident}"
        assert (
            http.get(
                path + "/reports", params={"cursor": first["next_cursor"]}
            ).status_code
            == 422
        )
        assert http.get(path + "/reports", params={"limit": 101}).status_code == 422
        rig.clock.value = rig.snapshot()["expires_at"] + 1
        assert (
            http.get(path + "/recoveries").json()["items"][0]["state"]
            == "awaiting_approval"
        )
        result = http.post(
            path + "/reports", headers=headers, json={"request_id": str(uuid4())}
        ).json()
        assert result["recoveries"][0]["state"] == "awaiting_approval"
        first_id = first["items"][0]["incident_id"]
        assert http.get(f"{INC}/{first_id}/reports/1").status_code == 404
