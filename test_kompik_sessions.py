import sqlite3
import unittest
from unittest.mock import call, patch
import relay_sessions as relay

SID="ses_native01"
def item(provider="native"):
    return dict(id=SID,model={"providerID":provider,"id":"flash"},
                time={"busy":900,"idle":800,"updated":900},title="PRIVATE",location={"directory":"PRIVATE"})

class KompikListTests(unittest.TestCase):
    def test_existing_path_does_not_include_native(self):
        self.assertIsNone(relay.oc_item(item(),{}))
        self.assertNotIn("provider",relay.oc_item(item(relay.PROVIDER),{}))
    def test_native_is_read_only_and_confirmed(self):
        with patch.object(relay,"ident",side_effect=lambda x:x):
            a=relay.oc_item(item(),{SID:True},include_native=True)
            b=relay.oc_item(item(),None,include_native=True)
        self.assertEqual((a["state"],a["provider"],a["read_only"]),("running","native",True))
        self.assertEqual((b["state"],b["started"]),("unknown",0))
    def test_one_row_when_provider_changes(self):
        with patch.object(relay,"ident",side_effect=lambda x:x):
            first=relay.oc_item(item(relay.PROVIDER),{},include_native=True)
            then=relay.oc_item(item(),{},include_native=True)
        self.assertEqual(first["id"],then["id"])
        self.assertNotEqual(first["provider"],then["provider"])
    def test_metadata_allowlist_and_dedup(self):
        row=dict(client="OpenCode",id=SID,model="flash",provider="native",state="running",
                 updated=123,title="PRIVATE",path="PRIVATE",request={"text":"PRIVATE"})
        result=dict(sessions=[row,row],issues=[],warnings=[])
        with patch.object(relay,"board",return_value=result) as board:
            out=relay.handle({"op":"kompik_list"})
        board.assert_called_once_with(include_native=True)
        self.assertEqual(len(out["sessions"]),1)
        self.assertNotIn("PRIVATE",str(out))
    def test_no_permission_poll_for_native(self):
        calls=[]
        def call(path):
            calls.append(path)
            if path=="session?limit=60": return [item()]
            if path=="session/active": return {SID:{}}
            self.fail(f"unexpected native session lookup: {path}")
        with patch.object(relay,"api",side_effect=call),patch.object(relay,"ident",side_effect=lambda x:x):
            result, _, _=relay.oc_list(include_native=True)
        self.assertEqual(result[0]["state"],"running")
        self.assertEqual(len(calls),2)


    def test_activity_outage_observation_is_unknown_for_every_provider(self):
        for provider in (relay.PROVIDER, "native"):
            with self.subTest(provider=provider):
                row = relay.oc_item(item(provider), None, include_native=True)
                self.assertEqual((row["state"], row["started"], row["ended"]),
                                 ("unknown", 0, 0))
        # Original Relay still has its own, independent busy-time policy.
        self.assertEqual(relay.oc_item(item(relay.PROVIDER))["state"], "running")

    def test_ask_is_only_a_state_for_compic(self):
        def read(path):
            return {"session?limit=60": [item(relay.PROVIDER)], "session/active": {SID: {}},
                    f"session/{SID}/permission": [{"sessionID": SID, "id": "req_one",
                                                  "action": "PRIVATE", "body": "PRIVATE"}]}[path]
        with patch.object(relay, "api", side_effect=read):
            rows, _, _ = relay.oc_list(include_native=True)
        self.assertEqual(rows[0]["state"], "ask")
        self.assertNotIn("request", rows[0])
        self.assertNotIn("kind", rows[0])

    def test_list_does_not_mistake_payloads_or_paths_for_model_ids(self):
        for bad in ({"text": "PRIVATE"}, "C:/PRIVATE", "https://example.org/PRIVATE", "x" * 1024):
            current = item()
            current["model"]["id"] = bad
            row = relay.oc_item(current, {}, include_native=True)
            self.assertEqual(row["model"], "")
            self.assertNotIn("PRIVATE", str(row))
        self.assertIsNone(relay.oc_item(item("https://example.org/PRIVATE"), {}, include_native=True))
        self.assertEqual(relay._kompik_model_id("vendor/model-v4.1:free"), "vendor/model-v4.1:free")

    def test_t3_metadata_needs_no_message_or_request_content(self):
        # Minimal in-memory projection: no messages, prompts, paths in payloads,
        # checkpoint records or grant details are available to this reader.
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.row_factory = sqlite3.Row
        p = relay.PREFIX
        db.executescript(f"""
            create table projection_projects(project_id, workspace_root, archived_at, deleted_at);
            create table {p}threads(thread_id, project_id, payload_json, provider_instance_id,
                                    updated_at, archived_at, deleted_at);
            create table {p}runs(run_id,thread_id,ordinal,status,completed_at,payload_json);
            create table {p}runtime_requests(thread_id,status,resolved_at,created_at,kind);
            create table {p}provider_threads(provider_instance_id,payload_json);
            insert into projection_projects values (1, 'PRIVATE', null, null);
            insert into {p}threads values
                ('t3_a', 1, '{{"modelSelection":{{"model":"multitool-local/flash"}}}}',
                    'multitool-opencode', 300, null, null),
                ('t3_b', 1, '{{}}', 'multitool-opencode', 300, 200, null),
                ('t3_c', 2, '{{}}', 'multitool-opencode', 300, null, null);
            insert into {p}runs values
                ('r1', 't3_a', 1, 'completed', 200, '{{"startedAt":100}}'),
                ('r2', 't3_a', 2, 'running', null, '{{"startedAt":400}}');
            insert into {p}runtime_requests values ('t3_a','pending',null,500,'PRIVATE');
            insert into {p}provider_threads values
                ('multitool-opencode','{{"nativeThreadRef":{{"nativeId":"ses_linked"}}}}');
        """)
        with patch.object(relay, "database", return_value=db), \
             patch.object(relay, "t3_request", side_effect=AssertionError):
            sessions, projects, linked = relay.t3_list(metadata_only=True)
        self.assertEqual(sessions, [dict(client="T3", id="t3_a", model="flash",
                                         provider="multitool-opencode", state="ask", updated=500)])
        self.assertEqual(projects, [])
        self.assertEqual(linked, {"ses_linked"})


def assistant(provider, at, **kwargs):
    msg = dict(type="assistant", time={"created": at - 1, "firstToken": at},
               model={"providerID": provider, "id": "deepseek-v4.1-flash"},
               content=[{"type": "text", "text": "PRIVATE"}])
    return {**msg, **kwargs}


class CompicFocusTests(unittest.TestCase):
    empty = {"client": "OpenCode", "id": SID}

    def sample(self, messages, *, session=None, selected="selected-but-unconfirmed"):
        if session is None:
            session = item(selected)
        with patch.object(relay, "conversation_origins", return_value=[SID]) as owner, \
             patch.object(relay, "api", side_effect=[session, messages]) as api, \
             patch.object(relay, "board", side_effect=AssertionError), \
             patch.object(relay, "transcript", side_effect=AssertionError):
            result = relay.handle({"op": "kompik_focus", "id": SID})
        owner.assert_called_once_with("OpenCode", SID)
        expected = [call(f"session/{SID}")]
        if result != {"error": "missing_session"}:
            expected.append(call(f"session/{SID}/message?limit=8"))
        self.assertEqual(api.call_args_list, expected)  # no POST or ambient reads
        self.assertNotIn("PRIVATE", str(result))
        return result

    def test_same_model_switch_across_tool_calls_never_uses_selection(self):
        result = self.sample([
            {"type": "user", "text": "PRIVATE"},
            assistant("native", 500),
            assistant("native", 400, finish="tool-calls"),
            {"type": "assistant", "model": {"providerID": "failed"}, "finish": "error",
             "time": {"created": 300, "completed": 320}, "tokens": {"output": 0}},
            assistant(relay.PROVIDER, 200, sessionID=SID),
            assistant("older", 100)
        ])
        self.assertEqual(result, {**self.empty, "last_response_provider": "native",
                                  "last_response_model": "deepseek-v4.1-flash",
                                  "last_response_at": 500, "previous_response_provider": relay.PROVIDER})

    def test_no_output_no_provider(self):
        for msgs in ([], [{"type": "user", "model": {"providerID": "unused"}}],
                     [assistant("unused", 10, time={"created": 5, "completed": 10},
                                tokens={"input": 1000, "output": 0}, finish="error")],
                     [assistant("unused", 10, time={"created": 5}, tokens={"output": True})],
                     [assistant("unused", 10, time={"created": 5, "firstToken": 2})]):
            with self.subTest(num=len(msgs)):
                self.assertEqual(self.sample(msgs), self.empty)

    def test_selected_provider_differs_from_last_actual_not_a_transition(self):
        result = self.sample([assistant(relay.PROVIDER, 10)], selected="native")
        self.assertEqual(result["last_response_provider"], relay.PROVIDER)
        self.assertNotIn("previous_response_provider", result)

    def test_positive_output_fallback_does_not_assume_current_run(self):
        result = self.sample([assistant("bad", 30, time={"created": 30}, content=[]),
                              assistant("native", 10, time={"created": 9, "completed": 22},
                                        tokens={"output": 4})])
        self.assertEqual(result["last_response_provider"], "native")
        self.assertEqual(result["last_response_at"], 22)
        self.assertNotIn("previous_response_provider", result)

    def test_missing_provider_is_a_barrier(self):
        unknown = assistant("", 200, model={"id": "flash"})
        self.assertEqual(self.sample([unknown, assistant("older", 100)]), self.empty)
        for older in (unknown, assistant("tie", 300)):
            result = self.sample([assistant("native", 300), older, assistant("old", 100)])
            self.assertNotIn("previous_response_provider", result)

    def test_malformed_metadata_never_escapes(self):
        self.assertEqual(self.sample([assistant("PRIVATE\nbad", 10)]), self.empty)
        result = self.sample([assistant("native", 10, model={"providerID": "native",
                                                             "id": {"text": "PRIVATE"}})])
        self.assertEqual(result["last_response_provider"], "native")
        self.assertNotIn("last_response_model", result)

    def test_bad_route_or_owner_never_reads_a_message(self):
        with patch.object(relay, "api") as api, \
             patch.object(relay, "conversation_origins", return_value=[]) as mapping:
            for sid in (None, 1, "bad", "ses_", "ses_a/../b", "ses_a?query", "ses_a\n", "ses_" + "a"*121):
                with self.assertRaises(ValueError):
                    relay.handle({"op": "kompik_focus", "id": sid})
            with self.assertRaises(ValueError):
                relay.handle({"op": "kompik_focus", "id": SID, "client": "T3"})
            mapping.assert_not_called()
            self.assertEqual(relay.kompik_focus(SID), {"error": "missing_session"})
            api.assert_not_called()
        for data in ({"id": "ses_other"}, {"parentID": "ses_parent"}, {"time": {"archived": 2}},
                     {"time": {"deleted": 1}}, {"time": None}):
            self.assertEqual(self.sample([], session={**item(), **data}), {"error": "missing_session"})

    def test_reversed_clock_does_not_invent_an_answer(self):
        self.assertEqual(self.sample([assistant("old", 100), assistant("new", 200)]), self.empty)

    def test_bad_message_scope_is_never_merged(self):
        for data in ([assistant("native", 10, sessionID="ses_other")], [{}] * 9, [None], {}):
            self.assertEqual(self.sample(data), {"error": "unavailable"})


if __name__=="__main__":
    unittest.main()
