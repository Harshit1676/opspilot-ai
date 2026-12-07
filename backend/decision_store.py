"""Schema v5. Reservations serialize local generation even across process restarts."""

import sqlite3
from pathlib import Path
from uuid import UUID

from .decisions import AdapterFailure, DecisionAdapter, Measurements
from . import repository


def migrate(db: sqlite3.Connection) -> None:
    db.execute("""CREATE TABLE investigation_modes (
        run_id TEXT PRIMARY KEY REFERENCES runs(run_id), mode TEXT NOT NULL CHECK(mode IN ('deterministic','llm')),
        provider TEXT, model TEXT, digest TEXT, adapter_version TEXT NOT NULL)""")
    db.execute("""CREATE TABLE investigation_decisions (
        run_id TEXT NOT NULL REFERENCES investigation_modes(run_id), ordinal INTEGER NOT NULL CHECK(ordinal BETWEEN 1 AND 3),
        disposition TEXT NOT NULL CHECK(disposition IN ('pending','accepted','rejected','interrupted')),
        action TEXT CHECK(action IN ('get_service_health','get_recent_events','stop')), failure TEXT,
        latency_ms INTEGER, prompt_tokens INTEGER, generated_tokens INTEGER, load_ns INTEGER, generation_ns INTEGER,
        PRIMARY KEY(run_id,ordinal))""")
    db.execute("""CREATE TABLE local_generation (
        slot INTEGER PRIMARY KEY CHECK(slot=1),run_id TEXT NOT NULL,ordinal INTEGER NOT NULL,
        FOREIGN KEY(run_id,ordinal) REFERENCES investigation_decisions(run_id,ordinal))""")
    db.execute("""CREATE TRIGGER final_decision BEFORE UPDATE ON investigation_decisions
                  WHEN OLD.disposition <> 'pending' BEGIN SELECT RAISE(ABORT,'decision already final'); END""")


def start(
    db: sqlite3.Connection, run_id: UUID, adapter: DecisionAdapter | None
) -> None:
    db.execute(
        "INSERT INTO investigation_modes VALUES(?,?,?,?,?,?)",
        (
            str(run_id),
            "llm" if adapter else "deterministic",
            adapter.provider if adapter else None,
            adapter.model if adapter else None,
            adapter.digest if adapter else None,
            adapter.version if adapter else "choose-v1",
        ),
    )


def reconcile(db: sqlite3.Connection) -> None:
    db.execute("""UPDATE investigation_decisions SET disposition='interrupted',failure='process_interrupted'
                  WHERE disposition='pending'""")
    # A disconnected daemon may still be generating. Retain its reservation.


def metadata(db: sqlite3.Connection, run_id: str) -> dict | None:
    row = db.execute(
        "SELECT mode,provider,model,digest,adapter_version FROM investigation_modes WHERE run_id=?",
        (run_id,),
    ).fetchone()
    if row is None:
        return None
    decisions = db.execute(
        """SELECT ordinal,disposition,action,failure,latency_ms,prompt_tokens,
                             generated_tokens,load_ns,generation_ns FROM investigation_decisions
                             WHERE run_id=? ORDER BY ordinal""",
        (run_id,),
    )
    return {**dict(row), "decisions": [dict(item) for item in decisions]}


def blocked(path: Path) -> bool:
    with repository.connection(path) as db:
        return db.execute("SELECT 1 FROM local_generation").fetchone() is not None


def reserve(path: Path, run_id: UUID, ordinal: int, local: bool) -> None:
    with repository.connection(path) as db, db:
        db.execute("BEGIN IMMEDIATE")
        if local and db.execute("SELECT 1 FROM local_generation").fetchone():
            raise AdapterFailure("generation_unconfirmed")
        db.execute(
            "INSERT INTO investigation_decisions(run_id,ordinal,disposition) VALUES(?,?,'pending')",
            (str(run_id), ordinal),
        )
        if local:
            db.execute(
                "INSERT INTO local_generation VALUES(1,?,?)", (str(run_id), ordinal)
            )


def finish(
    path: Path,
    run_id: UUID,
    ordinal: int,
    disposition: str,
    action: str | None,
    failure: str | None,
    latency: int,
    metrics: Measurements,
    *,
    uncertain: bool = False,
) -> None:
    key = (str(run_id), ordinal)
    with repository.connection(path) as db, db:
        count = db.execute(
            """UPDATE investigation_decisions SET disposition=?,action=?,failure=?,latency_ms=?,
            prompt_tokens=?,generated_tokens=?,load_ns=?,generation_ns=? WHERE run_id=? AND ordinal=? AND disposition='pending'""",
            (
                disposition,
                action,
                failure,
                latency,
                metrics.prompt_tokens,
                metrics.generated_tokens,
                metrics.load_ns,
                metrics.generation_ns,
                *key,
            ),
        )
        if count.rowcount != 1:
            raise RuntimeError("No pending decision")
        if not uncertain:
            db.execute("DELETE FROM local_generation WHERE run_id=? AND ordinal=?", key)
