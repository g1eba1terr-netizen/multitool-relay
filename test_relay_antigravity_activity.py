"""Synthetic SQLite fixtures only. No installed application, network or UI."""
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import relay_antigravity_activity as ag


NOW_MS = 1_800_000_000_000
IDLE = "CASCADE_RUN_STATUS_IDLE"
RUNNING = "CASCADE_RUN_STATUS_RUNNING"
SCHEMA = """
    CREATE TABLE conversation_summaries (
        conversation_id TEXT PRIMARY KEY, status TEXT, not_fully_idle NUMERIC,
        killed NUMERIC, last_modified_time DATETIME, nesting_depth INTEGER,
        parent_conversation_id TEXT, step_count INTEGER, title TEXT DEFAULT 'PRIVATE',
        preview TEXT DEFAULT 'PRIVATE', workspace_uris TEXT DEFAULT 'PRIVATE',
        raw_summary BLOB DEFAULT X'00FF'
    );
    CREATE INDEX recent ON conversation_summaries(last_modified_time);
"""


def sid(n):
    return f"1234abcd-1234-4321-8888-{n:012x}"


def insert(db, n=1, status=IDLE, *, age=2000, ts=None, pending=0, killed=0,
           depth=0, parent="", steps=1, key=None):
    if ts is None:
        ts = datetime.fromtimestamp((NOW_MS - age) / 1000, tz=timezone.utc)
        ts = ts.isoformat(sep=" ")
    db.execute("""INSERT INTO conversation_summaries
        (conversation_id, status, not_fully_idle, killed, last_modified_time,
         nesting_depth, parent_conversation_id, step_count)
        VALUES (?,?,?,?,?,?,?,?)""",
        (key or sid(n), status, pending, killed, ts, depth, parent, steps))


class AntigravityActivityTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = Path(tmp.name)
        self.file = home / ".gemini" / "antigravity" / "conversation_summaries.db"
        self.file.parent.mkdir(parents=True)
        for p in (patch.object(ag.Path, "home", return_value=home),
                  patch.object(ag.time, "time_ns", return_value=NOW_MS * 1_000_000)):
            p.start()
            self.addCleanup(p.stop)

    def create(self):
        db = sqlite3.connect(self.file, isolation_level=None)
        db.executescript(SCHEMA)
        return closing(db)

    def test_absent_is_empty_and_does_not_create_index(self):
        self.assertEqual(ag.read_sessions(), [])
        self.assertFalse(self.file.exists())

    def test_only_real_top_level_sessions_and_metadata(self):
        with self.create() as db:
            insert(db, 1, key=sid(1).upper(), ts="2026-12-13 16:42:14.0002827+00:00")
            insert(db, 2, depth=1)
            insert(db, 3, parent=sid(1))
            insert(db, 4, steps=0)
            insert(db, 5, key="PRIVATE")
            insert(db, 6, ts="0001-01-01 00:00:00+00:00")
            insert(db, 7, ts="2026-01-01 10:01:00")
            insert(db, 8, ts="bad-date")
            insert(db, 9, age=-100_000)
        self.assertEqual(ag.read_sessions(), [
            {"client": "Antigravity", "id": sid(1), "state": "idle",
             "updated": 1797180134000, "read_only": True}
        ])

    def test_running_needs_explicit_recent_status_and_no_kill(self):
        with self.create() as db:
            insert(db, 1, RUNNING, age=ag._FRESH_MS)
            insert(db, 2, RUNNING, age=ag._FRESH_MS + 1)
            insert(db, 3, RUNNING, killed=1)
            insert(db, 4, IDLE, pending=1)
            insert(db, 5, "PRIVATE")
            insert(db, 6, RUNNING, age=-4000)
            insert(db, 7, IDLE, killed=1)
        rows = ag.read_sessions()
        self.assertEqual({r["id"]: r["state"] for r in rows}, {
            sid(1): "running", sid(2): "unknown", sid(3): "interrupted",
            sid(4): "unknown", sid(5): "unknown", sid(6): "unknown", sid(7): "interrupted"
        })
        self.assertNotIn("PRIVATE", str(rows))

    def test_bounded_and_running_prioritized_over_newer_idle(self):
        with self.create() as db:
            insert(db, 1, RUNNING, age=25_000)
            for n in range(2, 26):
                insert(db, n, age=n * 1000)
        rows = ag.read_sessions()
        self.assertEqual(len(rows), 12)
        self.assertEqual([r["id"] for r in rows], [sid(i) for i in range(1, 13)])
        self.assertEqual(rows, ag.read_sessions())

    def test_live_wal_uses_committed_state_only_and_does_not_hold_lock(self):
        with self.create() as db:
            self.assertEqual(db.execute("PRAGMA journal_mode=WAL").fetchone()[0], "wal")
            insert(db, status=RUNNING)
            self.assertEqual(ag.read_sessions()[0]["state"], "running")
            db.execute("BEGIN IMMEDIATE")
            db.execute("UPDATE conversation_summaries SET status=?", (IDLE,))
            self.assertEqual(ag.read_sessions()[0]["state"], "running")
            db.commit()
            self.assertEqual(ag.read_sessions()[0]["state"], "idle")
            self.assertEqual(db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0], 0)

    def test_closed_wal_index_stays_byte_identical_no_sidecars_created(self):
        with self.create() as db:
            db.execute("PRAGMA journal_mode=WAL")
            insert(db)
        before = self.file.read_bytes()
        self.assertEqual(ag.read_sessions()[0]["state"], "idle")
        self.assertEqual(self.file.read_bytes(), before)
        self.assertEqual(list(self.file.parent.iterdir()), [self.file])

    def test_incomplete_wal_does_not_use_stale_base(self):
        with self.create() as db:
            insert(db)
        wal = Path(str(self.file) + "-wal")
        wal.touch()
        with self.assertRaises(RuntimeError):
            ag.read_sessions()
        self.assertFalse(Path(str(self.file) + "-shm").exists())

    def test_discard_quiet_snapshot_if_writer_appears(self):
        with self.create() as db:
            insert(db)
        def raced(*args):
            Path(str(self.file) + "-journal").touch()
            return []
        with patch.object(ag, "_query", side_effect=raced), self.assertRaises(RuntimeError):
            ag.read_sessions()

    def test_rejects_aliases_and_views(self):
        with closing(sqlite3.connect(self.file)) as db:
            db.execute("CREATE VIEW conversation_summaries AS SELECT 'PRIVATE' AS title")
        with self.assertRaisesRegex(RuntimeError, "^Antigravity summary unavailable$"):
            ag.read_sessions()
        with closing(sqlite3.connect(self.file)) as db:
            db.execute("DROP VIEW conversation_summaries")
            db.executescript(SCHEMA.replace("status TEXT", "status TEXT AS (preview)"))
        with self.assertRaisesRegex(RuntimeError, "^Antigravity summary unavailable$"):
            ag.read_sessions()

    def test_never_authorizes_content_columns(self):
        with self.create() as db:
            insert(db)
        for field in ("title", "preview", "workspace_uris", "raw_summary"):
            query = f"SELECT {field} FROM conversation_summaries LIMIT ?"
            with patch.object(ag, "_SQL", query), self.assertRaises(RuntimeError):
                ag.read_sessions()

    def test_oversized_status_does_not_load_large_untrusted_content(self):
        with self.create() as db:
            insert(db)
            db.execute("UPDATE conversation_summaries SET raw_summary=zeroblob(1048576)")
            self.assertEqual(ag.read_sessions()[0]["state"], "idle")
            db.execute("UPDATE conversation_summaries SET status=zeroblob(1048576)")
        with self.assertRaises(RuntimeError):
            ag.read_sessions()

    def test_corrupt_source_isolated_and_error_sanitized(self):
        self.file.write_bytes(b"PRIVATE" * 200)
        with self.assertRaisesRegex(RuntimeError, "^Antigravity summary unavailable$"):
            ag.read_sessions()


if __name__ == "__main__":
    unittest.main()
