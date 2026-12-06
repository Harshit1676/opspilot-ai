"""Schema v4. Domain triggers run in the originating writer's SQLite transaction."""

import sqlite3


def migrate(db: sqlite3.Connection) -> None:
    for sql in (
        """CREATE TABLE browser_pairings (
            slot INTEGER PRIMARY KEY CHECK(slot=1), digest TEXT NOT NULL, operator TEXT NOT NULL,
            expires REAL NOT NULL, failures INTEGER NOT NULL DEFAULT 0)""",
        """CREATE TABLE browser_sessions (
            digest TEXT PRIMARY KEY, operator TEXT NOT NULL UNIQUE, csrf TEXT NOT NULL,
            touched REAL NOT NULL, expires REAL NOT NULL)""",
        """CREATE TABLE incident_events (
            incident TEXT NOT NULL REFERENCES incidents(incident_id), seq INTEGER NOT NULL CHECK(seq>0),
            kind TEXT NOT NULL, resource TEXT NOT NULL, at REAL NOT NULL,
            recovery_event INTEGER UNIQUE REFERENCES recovery_events(seq), PRIMARY KEY(incident,seq))""",
        """CREATE TABLE incident_reports (
            incident TEXT NOT NULL REFERENCES incidents(incident_id), version INTEGER NOT NULL,
            request_id TEXT NOT NULL, created REAL NOT NULL, snapshot TEXT NOT NULL,
            PRIMARY KEY(incident,version), UNIQUE(incident,request_id))""",
        "CREATE INDEX incident_event_resource ON incident_events(incident,kind,resource)",
    ):
        db.execute(sql)
    # Only IDs, closed application event names and timestamps enter the public timeline.
    run_incident = "(SELECT incident_id FROM runs WHERE run_id=NEW.run_id)"
    rec_incident = "(SELECT incident FROM recoveries WHERE id=NEW.id)"
    triggers = [
        (
            "INSERT",
            "incidents",
            "NEW.incident_id",
            "'incident_created'",
            "NEW.incident_id",
            "NULL",
        ),
        (
            "INSERT",
            "runs",
            "NEW.incident_id",
            "'investigation_started'",
            "NEW.run_id",
            "NULL",
        ),
        (
            "INSERT",
            "evidence",
            run_incident,
            "'evidence_saved'",
            "NEW.evidence_id",
            "NULL",
        ),
        (
            "UPDATE OF status",
            "runs",
            "NEW.incident_id",
            "'investigation_'||NEW.status",
            "NEW.run_id",
            "NULL",
        ),
        (
            "INSERT",
            "recovery_events",
            rec_incident,
            "'recovery_'||NEW.kind",
            "NEW.id",
            "NEW.seq",
        ),
        (
            "INSERT",
            "recovery_decisions",
            rec_incident,
            "'decision_'||NEW.decision",
            "NEW.id",
            "NULL",
        ),
        (
            "INSERT",
            "recovery_receipts",
            "(SELECT incident FROM recoveries JOIN recovery_intents USING(id) WHERE execution=NEW.execution)",
            "'receipt_saved'",
            "NEW.execution",
            "NULL",
        ),
    ]
    for action, table, incident, kind, resource, ref in triggers:
        db.execute(f"""CREATE TRIGGER timeline_{table}_{action.split()[0]} AFTER {action} ON {table}
            BEGIN INSERT INTO incident_events SELECT {incident},COALESCE(MAX(seq),0)+1,{kind},
            {resource},(julianday('now')-2440587.5)*86400,{ref} FROM incident_events WHERE incident={incident}; END""")
    for table in ("incident_events", "incident_reports"):
        for operation in ("UPDATE", "DELETE"):
            db.execute(f"""CREATE TRIGGER {table}_no_{operation} BEFORE {operation} ON {table}
                       BEGIN SELECT RAISE(ABORT,'immutable dashboard record'); END""")
