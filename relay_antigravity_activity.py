"""Bounded, metadata-only reader for Antigravity Desktop's local summaries.

Desktop writes one CASCADE_RUN_STATUS per conversation to a shared SQLite
index. Never infer a task from the app, timestamps, or an individual step.
IDLE is not a successful result; the index does not identify a model.
"""
from contextlib import closing
from datetime import datetime
from pathlib import Path
import re
import sqlite3
import time


_MAX_ROWS = 12
_FRESH_MS = 5 * 60 * 1000
_UUID = re.compile(r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}")
_FIELDS = {"conversation_id", "status", "not_fully_idle", "killed",
           "last_modified_time", "nesting_depth", "parent_conversation_id", "step_count"}
_SQL = """
    SELECT conversation_id, status, not_fully_idle, killed, last_modified_time
    FROM main.conversation_summaries
    WHERE nesting_depth = 0 AND parent_conversation_id = '' AND step_count BETWEEN 1 AND 2147483647
    ORDER BY last_modified_time DESC, rowid DESC LIMIT ?
"""


def _allow(action, table, column, schema, caller):
    if action == sqlite3.SQLITE_SELECT or (
        action == sqlite3.SQLITE_READ and schema == "main" and caller is None
        and table == "conversation_summaries" and (column in _FIELDS or column == "ROWID")
    ):
        return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_DENY


def _query(path, options):
    uri = path.as_uri() + "?mode=ro" + options
    with closing(sqlite3.connect(uri, uri=True, timeout=0.04)) as db:
        db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 128 * 1024)
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA query_only=ON")
        db.execute("PRAGMA temp_store=MEMORY")
        deadline = time.monotonic() + 0.12
        db.set_progress_handler(lambda: int(time.monotonic() > deadline), 500)
        # Do not accept a view or generated aliases for message fields.
        table = db.execute("PRAGMA main.table_list('conversation_summaries')").fetchone()
        if not table or table[2] != "table":
            raise ValueError("Missing summary table")
        cols = db.execute("PRAGMA main.table_xinfo('conversation_summaries')")
        if not _FIELDS.issubset({r[1] for r in cols if not r[6]}):
            raise ValueError("Unsupported summary schema")
        db.set_authorizer(_allow)
        return db.execute(_SQL, (_MAX_ROWS * 3,)).fetchall()


def _snapshot(path):
    wal, shm, journal = (Path(str(path) + ext) for ext in ("-wal", "-shm", "-journal"))
    if any(p.is_symlink() or (hasattr(p, "is_junction") and p.is_junction())
           for p in (path.parent.parent, path.parent, path, wal, shm, journal)):
        raise ValueError("Not a local summary database")
    if not path.exists():
        return []
    if not path.is_file() or journal.exists():
        raise ValueError("Unavailable summary database")
    if wal.exists() or shm.exists():
        # SQLite's read-only WAL reader requires *both* existing sidecars.
        # immutable=1 would omit the latest uncheckpointed status changes.
        if not (wal.is_file() and shm.is_file()):
            raise ValueError("Incomplete WAL")
        return _query(path, "")
    # A closed WAL-mode db can otherwise gain -wal/-shm on a read-only open.
    # Discard this short snapshot if a writer starts while we are reading.
    before = path.stat()
    rows = _query(path, "&immutable=1")
    after = path.stat()
    if (any(p.exists() for p in (wal, shm, journal))
            or (before.st_ino, before.st_mtime_ns, before.st_size)
            != (after.st_ino, after.st_mtime_ns, after.st_size)):
        raise ValueError("Database changed")
    return rows


def _updated(value):
    if isinstance(value, str) and len(value) <= 48:
        try:
            stamp = datetime.fromisoformat(value)
            if stamp.tzinfo is not None:
                return max(0, int(stamp.timestamp() * 1000))
        except (OSError, OverflowError, ValueError):
            pass
    return 0


def _state(status, pending, killed, age):
    if killed == 1:
        return "interrupted"
    if killed != 0:
        return "unknown"
    if status == "CASCADE_RUN_STATUS_RUNNING" and 0 <= age <= _FRESH_MS:
        return "running"
    if status == "CASCADE_RUN_STATUS_IDLE" and pending == 0:
        return "idle"
    return "unknown"


def read_sessions():
    """Recent real, non-empty root sessions only. No CLI, IDE or profile fallback."""
    try:
        path = Path.home() / ".gemini" / "antigravity" / "conversation_summaries.db"
        if str(path).startswith(("\\\\", "//")):
            return []
        rows = _snapshot(path)
    except (OSError, sqlite3.Error, ValueError):
        # Overview marks this source unavailable without leaking a local path.
        raise RuntimeError("Antigravity summary unavailable") from None
    now = time.time_ns() // 1_000_000
    sessions = []
    for sid, status, pending, killed, stamp in rows:
        if not isinstance(sid, str) or not _UUID.fullmatch(sid):
            continue
        updated = _updated(stamp)
        if not 0 < updated <= now + 60_000:
            continue
        sessions.append({"client": "Antigravity", "id": sid.lower(), "updated": updated,
                         "state": _state(status, pending, killed, now - updated),
                         "read_only": True})
    sessions.sort(key=lambda r: (r["state"] != "running", -r["updated"], r["id"]))
    return sessions[:_MAX_ROWS]
