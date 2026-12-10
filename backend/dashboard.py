"""Read models share a consistent SQLite snapshot; reports freeze it at an event cutoff."""

import asyncio
import json
import re
import sqlite3
import time
from collections.abc import AsyncIterator, Iterator
from contextlib import contextmanager
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict

from .errors import ApiError
from .recovery_store import RecoveryStore
from .repository import connection
from diagnostics.recovery_contract import Revision

router = APIRouter(prefix="/api/v1")
Limit = Annotated[int, Query(ge=1, le=100)]
RESOURCE = "/incidents/{incident_id}"
MAX_REPORT = 1024 * 1024
MAX_SEQ = 2**63 - 1


@contextmanager
def snapshot(
    request: Request, incident: UUID | None = None, *, write: bool = False
) -> Iterator[sqlite3.Connection]:
    with connection(request.app.state.settings.db_path) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        if (
            incident is not None
            and not db.execute(
                "SELECT 1 FROM incidents WHERE incident_id=?", (str(incident),)
            ).fetchone()
        ):
            raise ApiError(404, "incident_not_found", "Incident does not exist.")
        yield db


def position(cursor: str | None, scope: str) -> int:
    if cursor is None:
        return 0
    prefix, _, number = cursor.rpartition(".")
    if (
        prefix != scope
        or not re.fullmatch(r"0|[1-9][0-9]{0,18}", number)
        or int(number) > MAX_SEQ
    ):
        raise ApiError(422, "invalid_cursor", "Invalid cursor for this resource.")
    return int(number)


def page(
    db: sqlite3.Connection,
    scope: str,
    sql: str,
    params: tuple,
    cursor: str | None,
    limit: int,
) -> dict:
    # Queries select immutable rowids descending. Inserts cannot shift later pages.
    before = position(cursor, scope) if cursor is not None else MAX_SEQ
    rows = [dict(r) for r in db.execute(sql, (*params, before, limit + 1))]
    items = rows[:limit]
    next_cursor = f"{scope}.{items[-1]['position']}" if len(rows) > limit else None
    for item in items:
        del item["position"]
    return {"items": items, "next_cursor": next_cursor}


@router.get("/dashboard")
def summary(request: Request) -> dict:
    with snapshot(request) as db:
        counts = {
            name: db.execute(f"SELECT count(*) FROM {name}").fetchone()[0]
            for name in ("incidents", "runs", "recoveries", "incident_reports")
        }
        states = dict.fromkeys(
            (
                "awaiting_approval",
                "ready",
                "dispatch_reserved",
                "verifying",
                "resolved",
                "unresolved",
                "uncertain",
                "failed",
            ),
            0,
        )
        states.update(
            db.execute("SELECT state,count(*) FROM recoveries GROUP BY state")
        )
        return {**counts, "recoveries_by_state": states}


@router.get("/incidents")
def incidents(request: Request, cursor: str | None = None, limit: Limit = 25) -> dict:
    with snapshot(request) as db:
        return page(
            db,
            "incidents",
            "SELECT rowid AS position,* FROM incidents WHERE rowid<? ORDER BY rowid DESC LIMIT ?",
            (),
            cursor,
            limit,
        )


def run_detail(db: sqlite3.Connection, row: dict) -> dict:
    from .decision_store import metadata
    row["decision_metadata"] = metadata(db, row["run_id"])
    row["conclusion"] = json.loads(row["conclusion"]) if row["conclusion"] else None
    row["evidence"] = [
        json.loads(r[0])
        for r in db.execute(
            "SELECT payload FROM evidence WHERE run_id=? ORDER BY rowid",
            (row["run_id"],),
        )
    ]
    return row


RUNS = """SELECT rowid AS position,runs.*, (SELECT at FROM incident_events WHERE incident=runs.incident_id
          AND kind='investigation_started' AND resource=runs.run_id) AS started_at FROM runs
          WHERE incident_id=? AND rowid<? ORDER BY rowid DESC LIMIT ?"""
RECOVERIES = "SELECT rowid AS position,id FROM recoveries WHERE incident=? AND rowid<? ORDER BY rowid DESC LIMIT ?"
LEGACY = """SELECT rowid AS position,* FROM observations o WHERE incident_id=?
            AND NOT EXISTS(SELECT 1 FROM runs r WHERE r.run_id=o.run_id) AND rowid<? ORDER BY rowid DESC LIMIT ?"""


@router.get(RESOURCE + "/investigation-history")
def investigations(
    incident_id: UUID, request: Request, cursor: str | None = None, limit: Limit = 20
) -> dict:
    with snapshot(request, incident_id) as db:
        result = page(
            db, f"{incident_id}/runs", RUNS, (str(incident_id),), cursor, limit
        )
        result["items"] = [run_detail(db, row) for row in result["items"]]
        return result


@router.get(RESOURCE + "/earlier-observations")
def earlier(
    incident_id: UUID, request: Request, cursor: str | None = None, limit: Limit = 20
) -> dict:
    with snapshot(request, incident_id) as db:
        return page(
            db, f"{incident_id}/earlier", LEGACY, (str(incident_id),), cursor, limit
        )


def recovery_detail(db: sqlite3.Connection, incident: UUID, pid: str) -> dict:
    item = RecoveryStore.read_snapshot(db, incident, pid)
    revisions = [
        Revision.model_validate_json(r[0])
        for r in db.execute(
            "SELECT payload FROM recovery_revisions WHERE id=? ORDER BY revision",
            (pid,),
        )
    ]
    item["revisions"] = [
        {**r.model_dump(mode="json"), "digest": r.digest()} for r in revisions
    ]
    item["earlier_record"] = not db.execute(
        """SELECT 1 FROM incident_events e JOIN recovery_events r
          ON r.seq=e.recovery_event WHERE r.id=? AND r.revision=1 AND r.kind='revision_created'""",
        (pid,),
    ).fetchone()
    return item


@router.get(RESOURCE + "/recoveries")
def recoveries(
    incident_id: UUID, request: Request, cursor: str | None = None, limit: Limit = 20
) -> dict:
    with snapshot(request, incident_id) as db:
        result = page(
            db,
            f"{incident_id}/recoveries",
            RECOVERIES,
            (str(incident_id),),
            cursor,
            limit,
        )
        result["items"] = [
            recovery_detail(db, incident_id, row["id"]) for row in result["items"]
        ]
        return result


EVENT_COLUMNS = (
    "SELECT seq,kind,resource,at,recovery_event FROM incident_events WHERE incident=?"
)


def event_record(scope: str, row: sqlite3.Row) -> dict:
    return {
        "id": f"{scope}.{row[0]}",
        "kind": row[1],
        "resource": row[2],
        "at": row[3],
        "recovery_event": str(row[4]) if row[4] is not None else None,
    }


def batch(
    db: sqlite3.Connection, incident: UUID, cursor: str | None, limit: int
) -> dict:
    scope = str(incident)
    after = position(cursor, scope)
    first, last = db.execute(
        "SELECT min(seq),max(seq) FROM incident_events WHERE incident=?", (scope,)
    ).fetchone()
    if after > (last or 0):
        raise ApiError(409, "future_cursor", "Cursor is beyond the committed timeline.")
    if (
        cursor
        and first
        and (
            after < first - 1
            or (
                after
                and not db.execute(
                    "SELECT 1 FROM incident_events WHERE incident=? AND seq=?",
                    (scope, after),
                ).fetchone()
            )
        )
    ):
        raise ApiError(410, "unavailable_cursor", "Timeline position is unavailable.")
    items = [
        event_record(scope, r)
        for r in db.execute(
            EVENT_COLUMNS + " AND seq>? ORDER BY seq LIMIT ?",
            (scope, after, limit),
        )
    ]
    return {"items": items, "high_water": f"{scope}.{last or 0}"}


@router.get(RESOURCE + "/timeline/snapshot")
def timeline_snapshot(incident_id: UUID, request: Request) -> dict:
    """Replace a browser's visible window and cursor from one read transaction."""
    iid = str(incident_id)
    with snapshot(request, incident_id) as db:
        rows = db.execute(
            EVENT_COLUMNS + " ORDER BY seq DESC LIMIT 200", (iid,)
        ).fetchall()
        return {
            "items": [event_record(iid, row) for row in reversed(rows)],
            "high_water": f"{iid}.{rows[0][0] if rows else 0}",
        }


@router.get(RESOURCE + "/timeline")
def timeline(
    incident_id: UUID, request: Request, cursor: str | None = None, limit: Limit = 100
) -> dict:
    with snapshot(request, incident_id) as db:
        return batch(db, incident_id, cursor, limit)


@router.get(RESOURCE + "/events")
async def events(incident_id: UUID, request: Request) -> StreamingResponse:
    headers = request.headers.getlist("last-event-id")
    if len(headers) > 1:
        raise ApiError(422, "invalid_cursor", "Only one replay cursor is allowed.")
    cursor = headers[0] if headers else None

    def read(after: str | None) -> list[dict]:
        with snapshot(request, incident_id) as db:
            if request.state.session:
                request.app.state.browser.validate(
                    db, request.state.session, request.app.state.settings.operator
                )
            return batch(db, incident_id, after, 100)["items"]

    read(cursor)  # Cursor errors must precede the streaming HTTP headers.
    app = request.app.state
    if app.stream_count >= 16:
        raise ApiError(429, "stream_limit", "Stream capacity reached.")
    app.stream_count += 1

    async def generate() -> AsyncIterator[str]:
        nonlocal cursor
        heartbeat = time.monotonic()
        try:
            yield ": connected\n\n"
            while not app.shutdown.stopping.is_set() and not await request.is_disconnected():
                try:
                    items = read(cursor)
                except ApiError:
                    return
                for item in items:
                    cursor = item["id"]
                    yield f"id: {cursor}\ndata: {json.dumps(item, separators=(',', ':'))}\n\n"
                if time.monotonic() - heartbeat >= 15:
                    yield ": heartbeat\n\n"
                    heartbeat = time.monotonic()
                await asyncio.sleep(0 if len(items) == 100 else 0.5)
        finally:
            app.stream_count -= 1

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )


class Save(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_id: UUID


def decode_report(payload: str) -> dict:
    record = json.loads(payload)
    if "snapshot_format" not in record:
        record.update(
            snapshot_format=1,
            saved_by=None,
            timeline=None,
            missing_history="This format did not record timeline rows or the saving operator.",
        )
    return record


@router.post(RESOURCE + "/reports", status_code=201)
def save(incident_id: UUID, body: Save, request: Request) -> dict:
    iid = str(incident_id)
    with snapshot(request, incident_id, write=True) as db:
        prior = db.execute(
            "SELECT snapshot FROM incident_reports WHERE incident=? AND request_id=?",
            (iid, str(body.request_id)),
        ).fetchone()
        if prior:
            return decode_report(prior[0])
        version = db.execute(
            "SELECT coalesce(max(version),0)+1 FROM incident_reports WHERE incident=?",
            (iid,),
        ).fetchone()[0]
        cutoff = db.execute(
            "SELECT coalesce(max(seq),0) FROM incident_events WHERE incident=?", (iid,)
        ).fetchone()[0]
        report = {
            "snapshot_format": 2,
            "saved_by": request.app.state.settings.operator or "local-bearer-operator",
            "version": version,
            "created": time.time(),
            "incident": dict(
                db.execute(
                    "SELECT * FROM incidents WHERE incident_id=?", (iid,)
                ).fetchone()
            ),
            "cutoff": f"{iid}.{cutoff}",
            "legacy_coverage": "Available persisted records included. Missing pre-timeline timestamps are null.",
        }
        size = 0
        report["timeline"] = []
        for row in db.execute(
            EVENT_COLUMNS + " AND seq<=? ORDER BY seq", (iid, cutoff)
        ):
            event = event_record(iid, row)
            size += len(json.dumps(event, separators=(",", ":")).encode())
            if size > MAX_REPORT:
                raise ApiError(413, "report_too_large", "Snapshot exceeds one MiB.")
            report["timeline"].append(event)
        for key, query, render in (
            ("investigations", RUNS, lambda row: run_detail(db, row)),
            (
                "recoveries",
                RECOVERIES,
                lambda row: recovery_detail(db, incident_id, row["id"]),
            ),
            ("earlier_observations", LEGACY, lambda row: row),
        ):
            report[key] = []
            for r in db.execute(query, (iid, MAX_SEQ, -1)):
                row = dict(r)
                del row["position"]
                item = render(row)
                size += len(json.dumps(item, separators=(",", ":")).encode())
                if size > MAX_REPORT:
                    raise ApiError(413, "report_too_large", "Snapshot exceeds one MiB.")
                report[key].append(item)
        payload = json.dumps(report, separators=(",", ":"))
        if len(payload.encode()) > MAX_REPORT:
            raise ApiError(413, "report_too_large", "Snapshot exceeds one MiB.")
        db.execute(
            "INSERT INTO incident_reports VALUES(?,?,?,?,?)",
            (iid, version, str(body.request_id), report["created"], payload),
        )
        return report


@router.get(RESOURCE + "/reports")
def reports(
    incident_id: UUID, request: Request, cursor: str | None = None, limit: Limit = 20
) -> dict:
    with snapshot(request, incident_id) as db:
        return page(
            db,
            f"{incident_id}/reports",
            """SELECT version AS position,version,created FROM incident_reports
                    WHERE incident=? AND version<? ORDER BY version DESC LIMIT ?""",
            (str(incident_id),),
            cursor,
            limit,
        )


@router.get(RESOURCE + "/reports/{version}")
def report(incident_id: UUID, version: int, request: Request) -> dict:
    with snapshot(request, incident_id) as db:
        row = db.execute(
            "SELECT snapshot FROM incident_reports WHERE incident=? AND version=?",
            (str(incident_id), str(version)),
        ).fetchone()
        if not row:
            raise ApiError(404, "report_not_found", "Report does not exist.")
        return decode_report(row[0])
