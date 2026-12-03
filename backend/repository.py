import sqlite3
from contextlib import closing
from pathlib import Path
from uuid import UUID

from .schemas import Incident
from .observations import Observation


class IncidentRepository:
    """Each operation owns its connection. Writes commit or roll back before close."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def initialize(self) -> None:
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version == 1:
                return
            if version != 0:
                raise RuntimeError("Unsupported incident database schema version")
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
            db.execute("PRAGMA user_version = 1")

    def save_observation(self, observation: Observation) -> None:
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("PRAGMA foreign_keys = ON")
            db.execute("""
                INSERT INTO observations (run_id, observation_id, incident_id, service_id, tool_name,
                                          observed_at, outcome, validated, health_status)
                VALUES (:run_id, :observation_id, :incident_id, :service_id, :tool_name,
                        :observed_at, :outcome, :validated, :health_status)
            """, observation.model_dump(mode="json"))

    def get_observation(self, incident_id: UUID, run_id: UUID) -> Observation | None:
        with closing(sqlite3.connect(self.path)) as db:
            db.row_factory = sqlite3.Row
            row = db.execute("SELECT * FROM observations WHERE incident_id = ? AND run_id = ?",
                             (str(incident_id), str(run_id))).fetchone()
        return Observation.model_validate(dict(row)) if row is not None else None

    def insert(self, incident: Incident) -> None:
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("""
                INSERT INTO incidents (incident_id, title, symptom, service_id, status, created_at, updated_at)
                VALUES (:incident_id, :title, :symptom, :service_id, :status, :created_at, :updated_at)
            """, incident.model_dump(mode="json"))

    def get(self, incident_id: UUID) -> Incident | None:
        with closing(sqlite3.connect(self.path)) as db:
            db.row_factory = sqlite3.Row
            row = db.execute("SELECT * FROM incidents WHERE incident_id = ?", (str(incident_id),)).fetchone()
        return Incident.model_validate(dict(row)) if row is not None else None
