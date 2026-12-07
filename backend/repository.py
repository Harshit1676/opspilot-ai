import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path
from uuid import UUID, uuid4

from .observations import Observation
from .runs import Conclusion, Evidence, Run
from .schemas import Incident
from .decisions import DecisionAdapter
from . import decision_store


@contextmanager
def connection(path: Path) -> Iterator[sqlite3.Connection]:
    """Open one FK-enforcing control connection; the caller owns the transaction."""
    with closing(sqlite3.connect(path)) as db:
        db.execute("PRAGMA foreign_keys = ON")
        yield db


class IncidentRepository:
    """Each operation owns its connection. Writes commit or roll back before close."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def initialize(self) -> None:
        with connection(self.path) as db, db:
            db.execute("BEGIN IMMEDIATE")
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version not in (0, 1, 2, 3, 4, 5):
                raise RuntimeError("Unsupported incident database schema version")
            if version == 0:
                db.execute("""
                    CREATE TABLE IF NOT EXISTS incidents (
                        incident_id TEXT PRIMARY KEY NOT NULL,
                        title TEXT NOT NULL CHECK (length(CAST(title AS BLOB)) > 0 AND length(title) <= 120),
                        symptom TEXT NOT NULL CHECK (length(CAST(symptom AS BLOB)) > 0 AND length(symptom) <= 2000),
                        service_id TEXT NOT NULL,
                        status TEXT NOT NULL CHECK (status = 'open'),
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL
                    )
                """)
                db.execute("""
                    CREATE TABLE observations (
                        run_id TEXT PRIMARY KEY NOT NULL,
                        observation_id TEXT UNIQUE NOT NULL,
                        incident_id TEXT NOT NULL REFERENCES incidents(incident_id),
                        service_id TEXT NOT NULL,
                        tool_name TEXT NOT NULL CHECK (tool_name = 'get_service_health'),
                        observed_at TEXT NOT NULL,
                        outcome TEXT NOT NULL CHECK (outcome IN
                            ('observed','mcp_unavailable','tool_failure','timeout','invalid_response','unknown_service')),
                        validated INTEGER NOT NULL CHECK (validated IN (0,1)),
                        health_status TEXT,
                        CHECK ((outcome = 'observed' AND validated = 1 AND health_status IS NOT NULL
                                AND health_status IN ('healthy','unhealthy'))
                            OR (outcome <> 'observed' AND validated = 0 AND health_status IS NULL))
                    )
                """)
            if version < 2:
                db.execute("""CREATE TABLE runs (
                    run_id TEXT PRIMARY KEY, incident_id TEXT NOT NULL REFERENCES incidents(incident_id),
                    service_id TEXT NOT NULL, status TEXT NOT NULL CHECK (
                        status IN ('running','completed','failed','interrupted')), conclusion TEXT)""")
                db.execute("""CREATE TABLE evidence (
                    evidence_id TEXT PRIMARY KEY, invocation_id TEXT NOT NULL UNIQUE,
                    run_id TEXT NOT NULL REFERENCES runs(run_id), payload TEXT NOT NULL)""")
                db.execute("CREATE INDEX evidence_by_run ON evidence(run_id)")
                for operation in ("UPDATE", "DELETE"):
                    db.execute(f"""CREATE TRIGGER evidence_no_{operation} BEFORE {operation} ON evidence
                                   BEGIN SELECT RAISE(ABORT, 'immutable investigation evidence'); END""")
                db.execute("PRAGMA user_version = 2")
            if version < 3:
                from .recovery_store import migrate
                migrate(db)
                db.execute("PRAGMA user_version = 3")
            if version < 4:
                from .dashboard_schema import migrate as migrate_dashboard
                migrate_dashboard(db)
                db.execute("PRAGMA user_version = 4")
            if version < 5:
                decision_store.migrate(db)
                db.execute("PRAGMA user_version = 5")
            decision_store.reconcile(db)
            # Startup owns the database exclusively under the single-worker policy.
            for (run_id,) in db.execute("SELECT run_id FROM runs WHERE status='running'").fetchall():
                ids = [r[0] for r in db.execute("SELECT evidence_id FROM evidence WHERE run_id=? ORDER BY rowid", (run_id,))]
                conclusion = Conclusion(outcome="unresolved", reason="process_interrupted", evidence_ids=ids)
                db.execute("UPDATE runs SET status='interrupted', conclusion=? WHERE run_id=?",
                           (conclusion.model_dump_json(), run_id))

    def start_run(self, incident_id: UUID, service_id: str, adapter: DecisionAdapter | None = None) -> UUID:
        run_id = uuid4()
        with connection(self.path) as db, db:
            db.execute("INSERT INTO runs VALUES (?,?,?,'running',NULL)", (str(run_id), str(incident_id), service_id))
            decision_store.start(db, run_id, adapter)
        return run_id

    def append_evidence(self, run_id: UUID, item: Evidence) -> None:
        with connection(self.path) as db, db:
            inserted = db.execute("""INSERT INTO evidence SELECT ?,?,run_id,? FROM runs
                                     WHERE run_id=? AND status='running'""",
                                  (str(item.evidence_id), str(item.invocation_id), item.model_dump_json(), str(run_id)))
            if inserted.rowcount != 1:
                raise RuntimeError("Run is no longer active")

    def finish_run(self, run_id: UUID, status: str, conclusion: Conclusion, legacy: Observation | None) -> None:
        with connection(self.path) as db, db:
            updated = db.execute("UPDATE runs SET status=?, conclusion=? WHERE run_id=? AND status='running'",
                                 (status, conclusion.model_dump_json(), str(run_id)))
            if updated.rowcount != 1:
                raise RuntimeError("Run is no longer active")
            if legacy is not None:
                self._insert_observation(db, legacy)

    def recent_run_ids(self, incident_id: UUID) -> list[UUID]:
        with connection(self.path) as db:
            rows = db.execute("SELECT run_id FROM runs WHERE incident_id=? ORDER BY rowid DESC LIMIT 20",
                              (str(incident_id),))
            return [UUID(row[0]) for row in rows]

    def read_run(self, incident_id: UUID, run_id: UUID) -> Run | None:
        with connection(self.path) as db:
            db.row_factory = sqlite3.Row
            db.execute("BEGIN")
            row = db.execute("SELECT * FROM runs WHERE run_id=? AND incident_id=?",
                             (str(run_id), str(incident_id))).fetchone()
            if row is None:
                return None
            data = dict(row)
            data["decision_metadata"] = decision_store.metadata(db, str(run_id))
            if data["conclusion"]:
                data["conclusion"] = Conclusion.model_validate_json(data["conclusion"])
            items = db.execute("SELECT payload FROM evidence WHERE run_id=? ORDER BY rowid", (str(run_id),))
            return Run(**data, evidence=[Evidence.model_validate_json(r[0]) for r in items])

    @staticmethod
    def _insert_observation(db: sqlite3.Connection, observation: Observation) -> None:
        db.execute("""
            INSERT INTO observations (run_id, observation_id, incident_id, service_id, tool_name,
                                      observed_at, outcome, validated, health_status)
            VALUES (:run_id, :observation_id, :incident_id, :service_id, :tool_name,
                    :observed_at, :outcome, :validated, :health_status)
        """, observation.model_dump(mode="json"))

    def get_observation(self, incident_id: UUID, run_id: UUID) -> Observation | None:
        with connection(self.path) as db:
            db.row_factory = sqlite3.Row
            row = db.execute("SELECT * FROM observations WHERE incident_id = ? AND run_id = ?",
                             (str(incident_id), str(run_id))).fetchone()
        return Observation.model_validate(dict(row)) if row is not None else None

    def insert(self, incident: Incident) -> None:
        with connection(self.path) as db, db:
            db.execute("""
                INSERT INTO incidents (incident_id, title, symptom, service_id, status, created_at, updated_at)
                VALUES (:incident_id, :title, :symptom, :service_id, :status, :created_at, :updated_at)
            """, incident.model_dump(mode="json"))

    def get(self, incident_id: UUID) -> Incident | None:
        with connection(self.path) as db:
            db.row_factory = sqlite3.Row
            row = db.execute("SELECT * FROM incidents WHERE incident_id = ?", (str(incident_id),)).fetchone()
        return Incident.model_validate(dict(row)) if row is not None else None
