import copy
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import relay_sessions as relay

SID = "ses_test"
MODEL = {"id": "deepseek-v4.1-flash", "providerID": "multitool-local"}
SESSION = {"id": SID, "model": MODEL, "time": {"busy": 100, "idle": 110}, "outcome": "succeeded"}
MESSAGE = {"type": "assistant", "sessionID": SID, "model": MODEL, "time": {"completed": 107},
           "tokens": {"input": 10, "output": 2, "cache": {"read": 3, "write": 4}}}

class TestRelayContext(unittest.TestCase):
    def test_latest_step_cache_and_missing(self):
        latest = copy.deepcopy(MESSAGE)
        latest["content"] = [{"type":"step-finish","tokens":{"input":20,"output":3,"cache":{"read":5,"write":7}}}]
        self.assertEqual(relay.open_context_used([latest, MESSAGE], SID, MODEL), 35)
        for bogus in ({"error": {"type":"errored"}}, {"tokens": None}, {"time": {}},
                      {"sessionID":"ses_other"}, {"summary":True}, {"type":"user"}):
            self.assertIsNone(relay.open_context_used([{**MESSAGE, **bogus}, MESSAGE], SID, MODEL))
        self.assertIsNone(relay.open_context_used([{"type":"compaction"}, MESSAGE], SID, MODEL))
        self.assertEqual(relay.open_context_used([MESSAGE], SID, MODEL), 19)
        self.assertIsNone(relay.open_context_used([MESSAGE], SID, MODEL, 108))
        self.assertIsNone(relay.open_context_used([MESSAGE], SID, {"providerID":"multitool-local"}))
        over = copy.deepcopy(MESSAGE)
        over["tokens"]["input"] = 2147483647
        self.assertIsNone(relay.open_context_used([over], SID, MODEL))

    def test_model_catalog_uses_location_and_exact_provider_model(self):
        records = [{"providerID":"opencode-go","id":MODEL["id"],"limit":{"context":1000000}},
                   {"providerID":MODEL["providerID"],"id":"another","limit":{"context":65000}},
                   {**MODEL,"modelID":MODEL["id"],"limit":{"context":384000,"input":375808}}]
        with patch.object(relay, "api", return_value=records) as call:
            selected = {**SESSION, "location":{"directory":str(Path.cwd())}}
            self.assertEqual(relay.open_context_limit(selected, MODEL),375808)
            self.assertEqual(call.call_args.args[0],"model?location%5Bdirectory%5D="+relay.quote(str(Path.cwd()),safe=""))
            call.return_value=records[:2]
            self.assertIsNone(relay.open_context_limit(selected, MODEL))
            call.return_value=records+[records[-1]]
            self.assertIsNone(relay.open_context_limit(selected, MODEL))

    def test_context_attached_to_read_not_board(self):
        response = relay.context_record("OpenCode", 19, 128000, True)
        with patch.object(relay, "api", return_value=[MESSAGE]), patch.object(relay,"open_context",return_value=response):
            self.assertEqual(relay.handle({"op":"read","client":"OpenCode","id":SID})["context"], response)

    def test_t3_exact_active_thread_no_double_count(self):
        with tempfile.TemporaryDirectory() as tmp:
            dbpath=Path(tmp)/"t3.sqlite"
            con=sqlite3.connect(dbpath)
            p=relay.PREFIX
            con.executescript(f"""
            create table {p}threads(thread_id,active_provider_thread_id,archived_at,deleted_at);
            create table {p}provider_threads(thread_id,provider_thread_id,driver);
            create table {p}provider_turns(thread_id,provider_thread_id,status,completed_at,payload_json,ordinal);
            insert into {p}threads values ('t','p',null,null);
            insert into {p}provider_threads values ('t','p','opencode'),('t','old','opencode'),('wrong','p','opencode');
            insert into {p}provider_turns values ('t','p','completed',123,'{{"tokenUsage":{{"usedTokens":14000,"maxTokens":128000,"cachedInputTokens":3000}}}}',2),
                  ('t','old','completed',124,'{{"tokenUsage":{{"usedTokens":99000}}}}',3),
                  ('wrong','p','completed',125,'{{"tokenUsage":{{"usedTokens":88000}}}}',4);
            """)
            con.commit()
            with patch.object(relay,"database",side_effect=lambda:sqlite3.connect(dbpath)):
                actual=relay.t3_context("t")
                self.assertEqual(actual,relay.context_record("T3/OpenCode",14000,128000,False))
                con.execute(f"insert into {p}provider_turns values ('t','p','failed',126,'{{}}',3)")
                con.commit()
                self.assertEqual(relay.t3_context("t"),relay.context_record("T3/OpenCode"))
                self.assertIsNone(relay.t3_context("missing"))
            con.close()

    def run_compact(self, *, busy=False, changed=False, receipt=True, response=SESSION, msgs=None, expected=None, owner=True, revision=None):
        calls=[]
        def api(path, body=None, *, trusted_cli=None):
            self.assertEqual(trusted_cli, Path("opencode.exe"))
            calls.append((path,body))
            if body:
                self.assertEqual(body["delivery"],"queue")
                return {"id":body["id"],"type":"compaction","sessionID":SID if receipt else "ses_other"}
            if path.endswith("limit=40"):
                return [MESSAGE] if msgs is None else msgs
            if path=="session/active":
                return {SID:{}} if busy else {}
            returned=copy.deepcopy(response)
            if changed and len(calls)>1:
                returned["time"]["busy"]+=1
            return returned
        request = {"op":"compact","client":"OpenCode","id":SID,
                   "revision":revision if revision is not None else relay.open_context_revision(response)}
        with patch.object(relay,"api",side_effect=api), patch.object(relay,"compact_cli",return_value=Path("opencode.exe")), patch.object(relay,"open_context_owned",return_value=owner):
            if expected:
                with self.assertRaises(expected):
                    relay.handle(request)
                result=None
            else:
                result=relay.handle(request)
        return result,[x for x in calls if x[1] is not None]

    def test_compact_idle_exact_receipt(self):
        result,writes=self.run_compact()
        self.assertEqual(result,{"requested":True})
        self.assertEqual(writes[0][0],"session/"+SID+"/compact")
        self.assertEqual(len(writes),1)
        self.assertEqual(self.run_compact(receipt=False)[0], {"error":"unconfirmed"})

    def test_compact_blocks_busy_stale_failed_unknown_and_other_provider(self):
        self.assertEqual(self.run_compact(busy=True),({"error":"busy"},[]))
        self.assertFalse(relay.open_context_idle({"id": SID, "outcome": "succeeded", "time": {"idle": 110}}, {}))
        self.assertEqual(self.run_compact(changed=True,expected=relay.StaleRequest),(None,[]))
        self.assertEqual(self.run_compact(response={**SESSION,"id":"ses_stale"},expected=relay.StaleRequest),(None,[]))
        self.assertEqual(self.run_compact(response={**SESSION,"outcome":"failed"}),({"error":"unsupported"},[]))
        self.assertEqual(self.run_compact(msgs=[]),({"error":"unsupported"},[]))
        self.assertEqual(self.run_compact(response={**SESSION,"model":{**MODEL,"providerID":"other"}}),({"error":"unsupported"},[]))
        self.assertEqual(self.run_compact(owner=False),({"error":"unsupported"},[]))
        self.assertEqual(self.run_compact(revision="0"*64,expected=relay.StaleRequest),(None,[]))
        self.assertEqual(self.run_compact(response={**SESSION,"model":{"providerID":"multitool-local"}}),({"error":"unsupported"},[]))
        with patch.object(relay,"compact_cli",return_value=None),patch.object(relay,"api") as api:
            self.assertEqual(relay.handle({"op":"compact","client":"OpenCode","id":SID,"revision":relay.open_context_revision(SESSION)}),{"error":"unsupported"})
            with self.assertRaises(relay.StaleRequest):
                relay.handle({"op":"compact","client":"OpenCode","id":SID})
            self.assertEqual(relay.handle({"op":"compact","client":"T3","id":"t3"}),{"error":"unsupported"})
            api.assert_not_called()

if __name__ == "__main__":
    unittest.main()
