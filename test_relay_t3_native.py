"""Synthetic T3 projections only. Never opens a user's T3 installation."""
import json
import sqlite3
import unittest
from unittest.mock import Mock

import relay_sessions
from relay_t3_native import t3_native_list


class NativeT3Tests(unittest.TestCase):
    def setUp(self):
        db = self.db = sqlite3.connect(":memory:", isolation_level=None)
        self.addCleanup(db.close)
        db.executescript("""
            create table projection_projects(project_id, workspace_root, archived_at, deleted_at);
            create table p_threads(thread_id, project_id, provider_instance_id, updated_at,
                active_provider_thread_id, archived_at, deleted_at, payload_json, title);
            create table p_provider_threads(thread_id, provider_instance_id, provider_thread_id,
                driver, status, payload_json);
            create table p_runs(thread_id, run_id, ordinal, status, provider_instance_id,
                provider_thread_id, completed_at, payload_json);
            create table p_run_attempts(thread_id, run_id, attempt_id, status,
                provider_thread_id, provider_instance_id, provider_turn_id);
            create table p_provider_turns(thread_id, provider_thread_id, run_attempt_id,
                provider_turn_id, ordinal, status, started_at, completed_at);
            create table p_runtime_requests(thread_id, provider_turn_id, status, created_at,
                resolved_at, payload_json);
            insert into projection_projects values (1,'PRIVATE',null,null),(2,'PRIVATE',40,null);
            insert into p_threads values ('t3:a',1,'antigravity',900,'binding',null,null,
                '{"modelSelection":{"model":"vendor/flash","instanceId":"antigravity"}}','PRIVATE');
            insert into p_provider_threads values ('t3:a','antigravity','binding','antigravity','active',
                '{"nativeThreadRef":{"nativeId":"ses_unrelated"}}');
            insert into p_runs values
                ('t3:a','old',1,'completed','antigravity','binding',100,'{"startedAt":50}'),
                ('t3:a','now',2,'running','antigravity','binding',null,
                    '{"startedAt":200,"activeAttemptId":"try2"}');
            -- provider_turn_id is NULL on this T3 build: use the reverse link.
            insert into p_run_attempts values ('t3:a','now','try2','running','binding','antigravity',null);
            insert into p_provider_turns values
                ('t3:a','binding','try1','oldturn',1,'completed',130,160),
                ('t3:a','binding','try2','newturn',2,'running',205,null);
            insert into p_runtime_requests values
                ('t3:a','oldturn','pending',270,null,'PRIVATE'),
                ('t3:a','newturn','resolved',280,290,'PRIVATE');
        """)

    def read(self):
        self.warnings = []
        opened = sqlite3.connect(":memory:")
        opened.executescript("\n".join(self.db.iterdump()))
        opened.row_factory = sqlite3.Row
        opened.execute("pragma query_only=on")
        self.reads = set()

        def authorize(action, table, column, *_):
            if action == sqlite3.SQLITE_READ:
                self.reads.add((table, column))
                if column == "title" or (table == "p_runtime_requests" and column == "payload_json"):
                    return sqlite3.SQLITE_DENY
            return sqlite3.SQLITE_OK

        opened.set_authorizer(authorize)
        rows, projects, self.links = t3_native_list(
            self.warnings, database=lambda: opened, prefix="p_",
            ident=relay_sessions.ident, epoch_ms=relay_sessions.epoch_ms)
        with self.assertRaises(sqlite3.ProgrammingError):
            opened.execute("select 1")
        self.assertEqual(projects, [])
        self.assertNotIn("PRIVATE", str((rows, self.links, self.warnings)))
        for row in rows:
            self.assertEqual(set(row), {"client", "id", "provider", "model", "read_only",
                                        "state", "started", "ended", "updated"})
            self.assertTrue(row["read_only"])
        return rows

    def test_correct_active_turn_only(self):
        self.assertEqual(self.read(), [dict(client="T3", id="t3:a", provider="antigravity",
            model="flash", read_only=True, state="running", started=200, ended=0, updated=200)])
        self.assertNotIn(("p_threads", "title"), self.reads)
        self.assertNotIn(("p_runtime_requests", "payload_json"), self.reads)
        self.assertEqual(self.links, set())
        self.assertEqual(self.warnings, [])

    def test_pending_is_observation_not_decision(self):
        self.db.executescript("""
            update p_runs set status='waiting' where run_id='now';
            insert into p_runtime_requests values ('other','newturn','pending',310,null,'PRIVATE');
        """)
        self.assertEqual(self.read()[0]["state"], "unknown")
        self.db.execute("insert into p_runtime_requests values ('t3:a','newturn','pending',300,null,'PRIVATE')")
        row = self.read()[0]
        self.assertEqual((row["state"], row["updated"]), ("ask", 300))
        self.assertNotIn("request", row)

    def test_no_run_is_idle_not_new_activity(self):
        self.db.executescript("""
            delete from p_runs;
            update p_threads set active_provider_thread_id=null;
        """)
        row = self.read()[0]
        self.assertEqual((row["state"], row["started"], row["ended"]), ("idle", 0, 0))

    def test_terminal_outcomes_are_not_pending_or_active(self):
        for status, expected in (("completed", "done"), ("failed", "failed"),
                                 ("cancelled", "idle"), ("interrupted", "idle"), ("rolled_back", "idle")):
            with self.subTest(status=status):
                self.db.execute("update p_runs set status=?,completed_at=330 where run_id='now'", (status,))
                row = self.read()[0]
                self.assertEqual((row["state"], row["updated"], row["ended"]), (expected, 330, 330))

    def test_ambiguous_or_unstarted_run_never_looks_live(self):
        for sql in (
            "update p_runs set status='queued' where run_id='now'",
            "update p_runs set status='future' where run_id='now'",
            "update p_runs set payload_json='not-json' where run_id='now'",
            "update p_runs set completed_at=250 where run_id='now'",
            "update p_runs set provider_instance_id='other' where run_id='now'",
            "update p_provider_threads set status='idle'",
            "update p_provider_threads set provider_instance_id='other'",
            "update p_run_attempts set status='superseded'",
            "update p_provider_turns set thread_id='other' where ordinal=2",
            "update p_provider_turns set status='completed' where ordinal=2",
            "update p_provider_turns set completed_at=250 where ordinal=2",
            "insert into p_provider_turns select * from p_provider_turns where ordinal=2",
            "insert into p_runs select * from p_runs where ordinal=2",
            "drop table p_provider_turns",
        ):
            with self.subTest(sql=sql):
                self.db.execute("savepoint bad")
                try:
                    self.db.execute(sql)
                    rows = self.read()
                    self.assertEqual(len(rows), 1)
                    self.assertEqual((rows[0]["state"], rows[0]["started"]), ("unknown", 0))
                finally:
                    self.db.execute("rollback to bad")
                    self.db.execute("release bad")

    def test_bridge_and_invisible_threads_excluded_but_direct_acp_kept(self):
        self.db.executescript("""
            insert into p_threads values
                ('hidden',1,'antigravity',3,null,1,null,'{}','PRIVATE'),
                ('deleted',1,'antigravity',3,null,null,1,'{}','PRIVATE'),
                ('hidden_project',2,'antigravity',3,null,null,null,'{}','PRIVATE'),
                ('relay',1,'multitool-opencode',3,null,null,null,'{}','PRIVATE'),
                ('acp',1,'multitool-relay',3,null,null,null,'{}','PRIVATE'),
                ('invalid/id',1,'native',3,null,null,null,'{}','PRIVATE');
        """)
        rows = self.read()
        self.assertEqual([r["id"] for r in rows], ["t3:a", "acp"])
        self.assertEqual(rows[1]["provider"], "multitool-relay")
        self.assertEqual(self.warnings, ["T3:partial"])

    def test_only_current_explicit_opencode_binding_can_hide_native_row(self):
        self.db.execute("update p_provider_threads set driver='opencode'")
        self.read()
        self.assertEqual(self.links, {"ses_unrelated"})
        self.db.execute("update p_provider_threads set payload_json=?",
                        (json.dumps({"nativeThreadRef": {"nativeId": "ses_a/other"}}),))
        self.read()
        self.assertEqual(self.links, set())
        self.db.execute("update p_provider_threads set provider_thread_id='not-current'")
        self.read()
        self.assertEqual(self.links, set())

    def test_only_exact_antigravity_reference_of_included_thread_is_linked(self):
        ref = "A6BF7B33-2A48-4B41-91B3-C9D88AFE9F04"
        for candidate, expected in ((ref, {ref.lower()}), (ref + "/path", set()),
                                    ("ses_not_an_ag_uuid", set()), ("{" + ref + "}", set())):
            self.db.execute("update p_provider_threads set payload_json=?",
                            (json.dumps({"nativeThreadRef": {"nativeId": candidate}}),))
            self.read()
            self.assertEqual(self.links, expected)
        self.db.execute("update p_provider_threads set payload_json=?, driver='opencode'",
                        (json.dumps({"nativeThreadRef": {"nativeId": ref}}),))
        self.read()
        self.assertEqual(self.links, set())
        self.db.execute("update p_provider_threads set driver='antigravity'")
        self.db.execute("update p_threads set archived_at=123")
        self.assertEqual(self.read(), [])
        self.assertEqual(self.links, set())

    def test_malformed_or_unrelated_model_cannot_leak(self):
        for payload in ("not-json", '{"modelSelection":{"model":{"text":"PRIVATE"}}}',
                        '{"modelSelection":{"model":"PRIVATE","instanceId":"other"}}',
                        '{"modelSelection":{"model":"C:/PRIVATE"}}'):
            self.db.execute("update p_threads set payload_json=?", (payload,))
            self.assertEqual(self.read()[0]["model"], "")

    def test_unavailable_database_is_not_an_empty_success(self):
        warnings = []
        factory = Mock(side_effect=sqlite3.OperationalError("PRIVATE"))
        self.assertEqual(t3_native_list(warnings, database=factory), ([], [], set()))
        self.assertEqual(warnings, ["T3:native"])
        with self.assertRaises(ValueError):
            t3_native_list(database=factory, prefix="not-a-projection;")
        factory.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
