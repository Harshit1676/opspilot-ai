"""Transactional control-plane records. No operation in this module performs network I/O."""

import re
import sqlite3
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from uuid import UUID, uuid4

from diagnostics.recovery_contract import Arguments, Clock, Intent, Receipt, Revision

from .errors import ApiError
from .repository import IncidentRepository, connection
from .runs import Run


def conflict() -> ApiError:
    return ApiError(409, "recovery_conflict", "Recovery preconditions do not match.")


def migrate(db: sqlite3.Connection) -> None:
    statements = [
        """CREATE TABLE recoveries (id TEXT PRIMARY KEY, incident TEXT NOT NULL REFERENCES incidents(incident_id),
           revision INTEGER NOT NULL CHECK(revision>=1), state TEXT NOT NULL CHECK(state IN
           ('awaiting_approval','ready','dispatch_reserved','verifying','resolved','unresolved','uncertain','failed')),
           reason TEXT NOT NULL DEFAULT '')""",
        """CREATE UNIQUE INDEX one_active_order_recovery ON recoveries ((1))
           WHERE state IN ('awaiting_approval','ready','dispatch_reserved','verifying','uncertain')""",
        """CREATE TABLE recovery_revisions (id TEXT NOT NULL REFERENCES recoveries(id), revision INTEGER NOT NULL,
           run_id TEXT NOT NULL UNIQUE REFERENCES runs(run_id), payload TEXT NOT NULL, PRIMARY KEY(id,revision))""",
        """CREATE TABLE recovery_decisions (id TEXT NOT NULL, revision INTEGER NOT NULL, digest TEXT NOT NULL,
           decision TEXT NOT NULL CHECK(decision IN ('approve','deny')), operator_id TEXT NOT NULL, decided REAL NOT NULL,
           PRIMARY KEY(id,revision), FOREIGN KEY(id,revision) REFERENCES recovery_revisions(id,revision))""",
        """CREATE TABLE recovery_intents (execution TEXT PRIMARY KEY, id TEXT NOT NULL UNIQUE, revision INTEGER NOT NULL,
           payload TEXT NOT NULL, FOREIGN KEY(id,revision) REFERENCES recovery_decisions(id,revision))""",
        """CREATE TABLE recovery_receipts (execution TEXT PRIMARY KEY REFERENCES recovery_intents(execution),
           payload TEXT NOT NULL)""",
        """CREATE TABLE recovery_events (seq INTEGER PRIMARY KEY, id TEXT NOT NULL REFERENCES recoveries(id),
           revision INTEGER NOT NULL, kind TEXT NOT NULL, at REAL NOT NULL, invocation TEXT UNIQUE,
           FOREIGN KEY(id,revision) REFERENCES recovery_revisions(id,revision))""",
        "CREATE UNIQUE INDEX one_dispatch ON recovery_events(id) WHERE kind='dispatch'",
        """CREATE TABLE recovery_verifications (invocation TEXT PRIMARY KEY REFERENCES recovery_events(invocation),
           execution TEXT NOT NULL REFERENCES recovery_intents(execution), at REAL NOT NULL, observed REAL,
           outcome TEXT NOT NULL, payload TEXT NOT NULL)""",
        """CREATE UNIQUE INDEX unique_fresh_health_sample ON recovery_verifications(observed)
           WHERE outcome IN ('healthy','unhealthy')""",
    ]
    for sql in statements:
        db.execute(sql)
    for table in (
        "recovery_revisions",
        "recovery_decisions",
        "recovery_intents",
        "recovery_receipts",
        "recovery_events",
        "recovery_verifications",
    ):
        for op in ("UPDATE", "DELETE"):
            db.execute(f"""CREATE TRIGGER {table}_no_{op} BEFORE {op} ON {table}
                           BEGIN SELECT RAISE(ABORT,'immutable recovery record'); END""")


def derive(run: Run, pid: UUID, revision: int, now: float) -> Revision:
    conclusion = run.conclusion
    if (
        run.status != "completed"
        or run.service_id != "order-service"
        or not conclusion
        or conclusion.outcome != "supported"
        or conclusion.reason != "synthetic_database_unreachable"
        or len(run.evidence) != 2
        or len(conclusion.event_ids) != 1
    ):
        raise conflict()
    first, second = run.evidence
    ids = (first.evidence_id, second.evidence_id)
    health, batch = first.result.health, second.result.events
    if (
        tuple(conclusion.evidence_ids) != ids
        or first.tool != "get_service_health"
        or second.tool != "get_recent_events"
        or first.result.outcome != "observed"
        or second.result.outcome != "observed"
        or not health
        or health.status != "unhealthy"
        or not batch
    ):
        raise conflict()
    event_id = conclusion.event_ids[0]
    matches = [e for e in batch.events if e.event_id == event_id and e.code == "database_unreachable"]
    match = re.fullmatch(r"db-([0-9a-f-]{36})-([0-9]+)", event_id)
    if not match or len(matches) != 1 or any(e.code == "database_ok" for e in batch.events):
        raise conflict()
    try:
        instance = UUID(match[1])
    except ValueError:
        raise conflict() from None
    times = [health.observed_at.timestamp(), *(e.observed_at.timestamp() for e in batch.events)]
    if (
        str(instance) != match[1]
        or int(matches[0].observed_at.timestamp()) != int(match[2])
        or max(times) > now
        or now >= min(times) + 120
    ):
        raise conflict()
    return Revision(
        proposal_id=pid,
        revision=revision,
        incident_id=run.incident_id,
        run_id=run.run_id,
        evidence_ids=ids,
        event_id=event_id,
        arguments=Arguments(fault_instance_id=instance),
        created_at=now,
        expires_at=min(now + 120, min(times) + 120),
    )


class RecoveryStore:
    def __init__(self, path: Path, clock: Clock) -> None:
        self.path, self.clock = path, clock

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        with connection(self.path) as db, db:
            db.row_factory = sqlite3.Row
            db.execute("BEGIN IMMEDIATE")
            yield db

    @staticmethod
    def revision(db: sqlite3.Connection, pid: str) -> Revision:
        row = db.execute(
            """SELECT payload FROM recovery_revisions JOIN recoveries USING(id,revision)
                            WHERE id=?""",
            (pid,),
        ).fetchone()
        if row is None:
            raise ApiError(404, "recovery_not_found", "Recovery does not exist.")
        return Revision.model_validate_json(row[0])

    def event(self, db: sqlite3.Connection, pid: str, kind: str, invocation: str | None = None) -> None:
        db.execute(
            """INSERT INTO recovery_events(id,revision,kind,at,invocation)
                      SELECT id,revision,?,?,? FROM recoveries WHERE id=?""",
            (kind, self.clock(), invocation, pid),
        )

    def transition(self, db: sqlite3.Connection, pid: str, old: str, new: str, reason: str = "") -> None:
        if (
            db.execute(
                "UPDATE recoveries SET state=?,reason=? WHERE id=? AND state=?", (new, reason, pid, old)
            ).rowcount
            != 1
        ):
            raise conflict()
        self.event(db, pid, new)

    def expire(self) -> None:
        with self.transaction() as db:
            for row in db.execute("SELECT id FROM recoveries WHERE state='awaiting_approval'").fetchall():
                rev = self.revision(db, row[0])
                if not rev.created_at <= self.clock() < rev.expires_at:
                    self.transition(db, row[0], "awaiting_approval", "unresolved", "approval_expired")

    def propose(self, incident: UUID, run_id: UUID, pid: str | None = None, expected: int = 0) -> str:
        self.expire()
        # Eligible runs are terminal and their evidence is immutable.
        run = IncidentRepository(self.path).read_run(incident, run_id)
        if run is None:
            raise ApiError(404, "run_not_found", "Investigation does not exist.")
        with self.transaction() as db:
            existing = db.execute(
                "SELECT id FROM recovery_revisions WHERE run_id=?", (str(run_id),)
            ).fetchone()
            if existing and pid is None:
                return existing[0]
            if existing:
                raise conflict()
            if pid is None:
                pid = str(uuid4())
                try:
                    db.execute(
                        "INSERT INTO recoveries(id,incident,revision,state) VALUES (?,?,1,'awaiting_approval')",
                        (pid, str(incident)),
                    )
                except sqlite3.IntegrityError:
                    raise conflict() from None
            else:
                current = self.revision(db, pid)
                if not current.created_at <= self.clock() < current.expires_at:
                    raise conflict()
                if (
                    db.execute(
                        """UPDATE recoveries SET revision=revision+1 WHERE id=? AND incident=? AND revision=?
                                 AND state='awaiting_approval'""",
                        (pid, str(incident), expected),
                    ).rowcount
                    != 1
                ):
                    raise conflict()
            revision = derive(run, UUID(pid), expected + 1, self.clock())
            db.execute(
                "INSERT INTO recovery_revisions VALUES (?,?,?,?)",
                (pid, revision.revision, str(run_id), revision.model_dump_json()),
            )
            self.event(db, pid, "revision_created")
            return pid

    def decide(
        self, incident: UUID, pid: str, number: int, digest: str, decision: str, operator: str,
        session_guard: Callable[[sqlite3.Connection, str], str] | None = None,
    ) -> None:
        self.expire()
        with self.transaction() as db:
            if session_guard is not None:
                session_guard(db, operator)
            rev = self.revision(db, pid)
            if rev.incident_id != incident or number != rev.revision or digest != rev.digest():
                raise conflict()
            prior = db.execute(
                "SELECT decision,operator_id FROM recovery_decisions WHERE id=? AND revision=?", (pid, number)
            ).fetchone()
            if prior:
                if tuple(prior) != (decision, operator):
                    raise conflict()
                return
            now = self.clock()
            if not rev.created_at <= now < rev.expires_at:
                raise conflict()
            db.execute(
                "INSERT INTO recovery_decisions VALUES (?,?,?,?,?,?)",
                (pid, number, digest, decision, operator, now),
            )
            if decision == "deny":
                self.transition(db, pid, "awaiting_approval", "unresolved", "denied")
                return
            intent = Intent(
                execution_id=uuid4(),
                proposal=rev,
                digest=digest,
                operator_id=operator,
                approved_at=now,
                dispatch_before=min(rev.expires_at, now + 5),
                deadline=now + 20,
            )
            db.execute(
                "INSERT INTO recovery_intents VALUES (?,?,?,?)",
                (str(intent.execution_id), pid, number, intent.model_dump_json()),
            )
            self.transition(db, pid, "awaiting_approval", "ready")

    def snapshot(self, incident: UUID, pid: str) -> dict:
        self.expire()
        with self.transaction() as db:
            return self.read_snapshot(db, incident, pid)

    @staticmethod
    def read_snapshot(db: sqlite3.Connection, incident: UUID, pid: str) -> dict:
        """Pure snapshot for histories and reports; caller owns the read transaction."""
        rev = RecoveryStore.revision(db, pid)
        if rev.incident_id != incident:
            raise ApiError(404, "recovery_not_found", "Recovery does not exist.")
        state = db.execute("SELECT state,reason FROM recoveries WHERE id=?", (pid,)).fetchone()
        decision = db.execute(
            "SELECT decision,operator_id,decided FROM recovery_decisions WHERE id=?", (pid,)
        ).fetchone()
        execution = db.execute("SELECT execution FROM recovery_intents WHERE id=?", (pid,)).fetchone()
        eid = execution[0] if execution else None
        receipt = db.execute("SELECT payload FROM recovery_receipts WHERE execution=?", (eid,)).fetchone()
        probes = db.execute(
            """SELECT invocation,at,observed,outcome FROM recovery_verifications
                               WHERE execution=? ORDER BY rowid""",
            (eid,),
        )
        return {
            **rev.model_dump(mode="json"),
            "digest": rev.digest(),
            **dict(state),
            "decision": dict(decision) if decision else None,
            "execution_id": eid,
            "receipt": Receipt.model_validate_json(receipt[0]).model_dump(mode="json")
            if receipt
            else None,
            "verification": [dict(row) for row in probes],
            "events": [
                dict(r)
                for r in db.execute(
                    "SELECT seq,revision,kind,at,invocation FROM recovery_events WHERE id=? ORDER BY seq",
                    (pid,),
                )
            ],
        }
