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
        response = relay.context_record("OpenCode", 19, 128000)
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
                self.assertEqual(actual,relay.context_record("T3/OpenCode",14000,128000))
                con.execute(f"insert into {p}provider_turns values ('t','p','failed',126,'{{}}',3)")
                con.commit()
                self.assertEqual(relay.t3_context("t"),relay.context_record("T3/OpenCode"))
                self.assertIsNone(relay.t3_context("missing"))
            con.close()

    def test_old_compaction_rpc_cannot_call_any_api(self):
        with patch.object(relay,"api") as api:
            for client in ("OpenCode","T3"):
                with self.assertRaises(ValueError):
                    relay.handle({"op":"compact","client":client,"id":SID,"revision":"a"*64})
            api.assert_not_called()

    def test_open_response_usage_uses_own_input_output_reasoning(self):
        initial=copy.deepcopy(MESSAGE)
        initial["tokens"]["reasoning"]=7
        initial["content"]=[{"type":"text","text":"answer"}]
        other=copy.deepcopy(initial)
        other["tokens"]["input"]=100
        totals=[{"prompt_tokens":107,"completion_tokens":9,"total_tokens":116},
                {"prompt_tokens":17,"completion_tokens":9,"total_tokens":26}]
        with patch.object(relay,"api",return_value=[initial,other]), patch.object(relay,"open_context",return_value=None):
            result=relay.handle({"op":"read","client":"OpenCode","id":SID})
            self.assertEqual([x["usage"] for x in result["messages"]],totals)
        self.assertIsNone(relay.open_response_usage(MESSAGE,SID))  # reasoning unavailable
        initial["content"] += [{"type":"step-finish","tokens":initial["tokens"]}]*2
        self.assertIsNone(relay.open_response_usage(initial,SID))

    def test_t3_response_usage_exact_attribution_and_no_cache_double_count(self):
        import json
        db=sqlite3.connect(":memory:")
        p=relay.PREFIX
        db.executescript(f"""
            create table {p}turn_items(thread_id,provider_thread_id,provider_turn_id,type,status,payload_json);
            create table {p}provider_turns(thread_id,provider_thread_id,provider_turn_id,status,completed_at,payload_json);
            create table {p}provider_threads(thread_id,provider_thread_id,driver);
            insert into {p}provider_threads values ('t','p','opencode'),('not-t','p','opencode');
        """)
        native={"tokenUsage":{"inputTokens":120,"outputTokens":5,"reasoningOutputTokens":7},
                "turnTokenUsage":{"inputTokens":120,"cachedInputTokens":100,"outputTokens":12,
                 "models":["relay/model"],"usageScope":"main_agent","hasSubagents":False,"usageStatus":"complete"}}
        def insert(mid, turn, content, thread="t", status="completed"):
            db.execute(f"insert into {p}turn_items values (?,?,?,'assistant_message','completed',?)",
                       (thread,"p",turn,json.dumps({"messageId":mid})))
            db.execute(f"insert into {p}provider_turns values (?,?,?,?,1,?)",
                       (thread,"p",turn,status,json.dumps(content)))
        insert("m","turn",native)
        insert("partial","partial-turn",{**native,"turnTokenUsage":{**native["turnTokenUsage"],"inputTokens":240}})
        insert("wrong","turn",native,thread="not-t")
        insert("failed","failed-turn",native,status="failed")
        insert("ambiguous","multi-message",native)
        db.execute(f"insert into {p}turn_items values ('t','p','multi-message','assistant_message','completed',?)",
                   (json.dumps({"messageId":"ambiguous-second"}),))
        found=relay.t3_response_usages(db,"t",["m","partial","wrong","failed","unknown","ambiguous"])
        self.assertEqual(found,{"m":{"prompt_tokens":120,"completion_tokens":12,"total_tokens":132}})
        db.close()

if __name__ == "__main__":
    unittest.main()
