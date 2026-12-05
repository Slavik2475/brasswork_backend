"""SQLite storage for staff decisions. The draft is never written here."""

import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path

# FastAPI runs sync endpoints in a worker thread, so the connection has to be
# usable from any thread. One connection plus a lock keeps writes serialised.
LOCK = threading.RLock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS decisions (
    application_id TEXT PRIMARY KEY,
    decision TEXT NOT NULL,
    reason TEXT NOT NULL DEFAULT '',
    decided_by TEXT NOT NULL DEFAULT '',
    decided_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS decision_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    application_id TEXT NOT NULL,
    decision TEXT NOT NULL,
    reason TEXT NOT NULL DEFAULT '',
    changed_at TEXT NOT NULL,
    changed_by TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_history_app ON decision_history(application_id);
"""


def connect(path: Path) -> sqlite3.Connection:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(str(path), check_same_thread=False)
    connection.row_factory = sqlite3.Row
    connection.executescript(SCHEMA)
    connection.commit()
    return connection


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def save_decision(connection, application_id, decision, reason, decided_by) -> dict:
    timestamp = now_iso()
    decided_by = (decided_by or "staff").strip() or "staff"
    with LOCK:
        return _save_decision(connection, application_id, decision, reason, decided_by, timestamp)


def _save_decision(connection, application_id, decision, reason, decided_by, timestamp) -> dict:
    connection.execute(
        """
        INSERT INTO decisions (application_id, decision, reason, decided_by, decided_at)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(application_id) DO UPDATE SET
            decision = excluded.decision,
            reason = excluded.reason,
            decided_by = excluded.decided_by,
            decided_at = excluded.decided_at
        """,
        (application_id, decision, reason, decided_by, timestamp),
    )
    connection.execute(
        """
        INSERT INTO decision_history (application_id, decision, reason, changed_at, changed_by)
        VALUES (?, ?, ?, ?, ?)
        """,
        (application_id, decision, reason, timestamp, decided_by),
    )
    connection.commit()
    return {
        "application_id": application_id,
        "decision": decision,
        "reason": reason,
        "decided_by": decided_by,
        "decided_at": timestamp,
    }


def all_decisions(connection) -> list[dict]:
    with LOCK:
        rows = connection.execute(
            "SELECT application_id, decision, reason, decided_by, decided_at FROM decisions ORDER BY application_id"
        ).fetchall()
    return [dict(row) for row in rows]


def get_decision(connection, application_id):
    with LOCK:
        row = connection.execute(
            "SELECT application_id, decision, reason, decided_by, decided_at FROM decisions WHERE application_id = ?",
            (application_id,),
        ).fetchone()
    return dict(row) if row else None


def history(connection, application_id) -> list[dict]:
    with LOCK:
        rows = connection.execute(
            """
            SELECT decision, reason, changed_at, changed_by
            FROM decision_history WHERE application_id = ? ORDER BY id
            """,
            (application_id,),
        ).fetchall()
    return [dict(row) for row in rows]
