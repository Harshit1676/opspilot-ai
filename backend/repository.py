import sqlite3
from contextlib import closing
from pathlib import Path
from uuid import UUID

from .schemas import Incident


class IncidentRepository:
    """Each operation owns its connection. Writes commit or roll back before close."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def initialize(self) -> None:
        with closing(sqlite3.connect(self.path)) as db, db:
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
