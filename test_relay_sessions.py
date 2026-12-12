"""Offline checks: no real messages, writes to clients or permission decisions."""
from contextlib import closing
import json
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import relay_sessions as r


def oc(sid="ses_a", path="C:/example", **kwargs):
    return dict(id=sid, model={"providerID":r.PROVIDER, "id":"deepseek-v4.1-flash"}, time={"busy":2, "updated":3},
                location={"directory":path}, **kwargs)


class SessionTests(unittest.TestCase):
    def test_clean_bundled_cli_without_roaming_or_path(self):
        from pathlib import Path
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            bundled = home / "Local/Programs/ai.opencode.desktop/resources/opencode-cli.exe"
            bundled.parent.mkdir(parents=True)
            bundled.touch()
            with patch.object(r, "ROOT", home / "runtime"), patch.dict(
                    r.os.environ, {"APPDATA":"", "LOCALAPPDATA":str(home/"Local"), "PATH":str(home)}, clear=True):
                self.assertEqual(r.executable(), bundled)
                with patch.object(r, "command", return_value={"data":[]}) as command:
                    self.assertEqual(r.api("session"), [])
                    command.assert_called_once_with([str(bundled), "api", "GET", "/api/session"])

    def test_real_desktop_version_then_managed_then_embedded(self):
        from pathlib import Path
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            desktop = home / "Roaming/ai.opencode.desktop/cli"
            newest = desktop / "2.10.0-x64/opencode-cli.exe"
            old = desktop / "2.9.10-x64/opencode-cli.exe"
            invalid = desktop / "not-a-release/opencode-cli.exe"
            managed = home / "runtime/tools/opencode-2.3.0/opencode.exe"
            bundled = home / "Local/Programs/ai.opencode.desktop/resources/opencode-cli.exe"
            for p in (newest, old, invalid, managed, bundled):
                p.parent.mkdir(parents=True)
                p.touch()
            with patch.object(r, "ROOT", home / "runtime"), patch.dict(
                    r.os.environ, {"APPDATA":str(home/"Roaming"), "LOCALAPPDATA":str(home/"Local")}):
                for expected in (newest, old, managed, bundled):
                    self.assertEqual(r.executable(), expected)
                    expected.unlink()
                with self.assertRaises(FileNotFoundError):
                    r.executable()

    def test_explicit_cli_is_local_named_and_not_from_path(self):
        from pathlib import Path
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            custom = home / "My CLI/opencode.exe"
            custom.parent.mkdir()
            custom.touch()
            other = custom.with_name("other.exe")
            other.touch()
            config = home / "runtime.json"
            with patch.object(r, "ROOT", home), patch.dict(r.os.environ, {
                    "APPDATA":str(home/"Empty"), "LOCALAPPDATA":str(home/"Local"), "PATH":str(custom.parent)}):
                with self.assertRaises(FileNotFoundError):
                    r.executable()
                for bad in ("opencode.exe", str(other), r"\\server\share\opencode.exe", str(home/"My CLI/../My CLI/opencode.exe"), 2):
                    config.write_text(json.dumps({"opencode_binary":bad}), encoding="utf8")
                    with self.assertRaises(FileNotFoundError):
                        r.executable()
                config.write_text("{broken", encoding="utf8")
                with self.assertRaises(FileNotFoundError):
                    r.executable()
                config.write_text(json.dumps({"opencode_binary":str(custom)}), encoding="utf8")
                self.assertEqual(r.executable(), custom)

    def test_exact_harness_target(self):
        from pathlib import Path
        with tempfile.TemporaryDirectory() as folder, patch.object(r,"T3",Path(folder)):
            dbfile=Path(folder,"userdata","statev2.sqlite")
            dbfile.parent.mkdir()
            with closing(sqlite3.connect(dbfile)) as db:
                db.execute(f"create table {r.PREFIX}threads(thread_id, archived_at, deleted_at)")
                db.execute(f"create table {r.PREFIX}provider_threads(thread_id, provider_instance_id, payload_json,updated_at)")
                db.execute(f"insert into {r.PREFIX}threads values ('mcp:good',null,null),('mcp:second',null,null)")
                native=json.dumps(dict(nativeThreadRef=dict(nativeId="ses_shared")))
                db.execute(f"insert into {r.PREFIX}provider_threads values ('mcp:good','multitool-opencode',?,1)",(native,))
                db.commit()
                with patch.object(r,"api",side_effect=lambda path: {"id":path.split("/")[-1]}):
                    self.assertEqual(r.source_target("ses_shared","T3"),{"target":{"client":"T3","id":"mcp:good"}})
                    self.assertEqual(r.conversation_origins("T3","mcp:good"),["ses_shared"])
                    self.assertEqual(r.conversation_origins("T3","mcp:second"),[])
                    self.assertEqual(r.conversation_origins("OpenCode","ses_shared"),[])
                    self.assertEqual(r.conversation_origins("OpenCode","ses_private"),["ses_private"])

                    self.assertEqual(r.source_target("ses_shared","OpenCode"),{})
                    self.assertEqual(r.source_target("ses_shared",""),{})
                    self.assertEqual(r.source_target("ses_private","OpenCode"),{"target":{"client":"OpenCode","id":"ses_private"}})
                    self.assertEqual(r.source_target("ses_private","T3"),{})
                    db.execute(f"insert into {r.PREFIX}provider_threads values ('mcp:second','multitool-opencode',?,2)",(native,))
                    db.commit()
                    self.assertEqual(r.source_target("ses_shared","T3"),{})
                    self.assertEqual(r.conversation_origins("T3","mcp:good"),[])
                    with self.assertRaises(ValueError):
                        r.source_target("ses_bad/route","OpenCode")

    def test_t3_target(self):
        from pathlib import Path
        with tempfile.TemporaryDirectory() as folder, patch.object(r,"T3",Path(folder)):
            data=Path(folder,"userdata")
            data.mkdir()
            env="0a839f0f-5da1-4ac5-946e-62139abe8919"
            request=dict(op="t3_target",client="T3",id="mcp:test")
            self.assertEqual(r.handle(request),{"error":"unavailable"})
            with closing(sqlite3.connect(data/"statev2.sqlite")) as db:
                db.execute(f"create table {r.PREFIX}threads(thread_id, archived_at, deleted_at)")
                db.executemany(f"insert into {r.PREFIX}threads values(?,?,?)",
                               [("mcp:test",None,None),("old",1,None),("deleted",None,1)])
                db.commit()
                self.assertEqual(r.handle(request),{"error":"unavailable"})
                (data/"environment-id").write_text(env,encoding="utf-8")
                self.assertEqual(r.handle(request),{"environment":env})
                for sid in ("missing","old","deleted"):
                    self.assertEqual(r.handle(dict(request,id=sid)),{"error":"missing_session"})
                (data/"environment-id").write_text("not a UUID",encoding="utf-8")
                self.assertEqual(r.handle(request),{"error":"unavailable"})
                with self.assertRaises(ValueError):
                    r.handle(dict(request,id="../bad"))

    def test_permission(self):
        item = {"sessionID":"ses_1","id":"per_1","action":"bash","resources":["npm test"]}
        req = dict(op="decide",client="OpenCode",id="ses_1",request=item,decision="once")
        for choice in ("once","reject"):
            with patch.object(r,"api",side_effect=[[item],None]) as api:
                self.assertTrue(r.handle(dict(req,decision=choice))["done"])
                api.assert_called_with("session/ses_1/permission/per_1/reply",{"decision":choice})
        for bad in (dict(decision="always"),dict(id="ses_2"),dict(client="T3"),
                    dict(request=dict(item,resources=[])), dict(request=dict(item,id="../bad"))):
            with patch.object(r,"api") as api, self.assertRaises(ValueError):
                r.handle({**req,**bad})
            api.assert_not_called()
        with patch.object(r,"api",return_value=[dict(item,resources=["changed"])]) as api:
            with self.assertRaises(r.StaleRequest):
                r.handle(req)
            self.assertEqual(api.call_count,1)

    def test_t3_approval(self):
        db=sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.executescript(f"""
          create table {r.PREFIX}runtime_requests(thread_id,runtime_request_id,status,resolved_at,created_at,payload_json);
          create table {r.PREFIX}turn_items(thread_id,payload_json);
        """)
        rid="runtime-request:one"
        request=dict(id=rid,kind="command",responseCapability=dict(type="live"))
        card=dict(requestId=rid,status="waiting",type="approval_request",prompt="echo test",
                  options=[dict(decision="accept"),dict(decision="decline")])
        db.execute(f"insert into {r.PREFIX}runtime_requests values ('test',?,'pending',null,1,?)",(rid,json.dumps(request)))
        db.execute(f"insert into {r.PREFIX}turn_items values ('test',?)",(json.dumps(card),))
        current=r.t3_request(db,"test")
        self.assertEqual(current["resources"],["echo test"])
        self.assertIsNone(r.t3_request(db,"other"))
        for decision in ("once","reject"):
            with patch.object(r,"t3_decide",return_value={"done":True}) as submit:
                r.handle(dict(op="decide",client="T3",request=current,id="test",decision=decision))
                submit.assert_called_once_with("test",current,decision)
        db.execute(f"update {r.PREFIX}runtime_requests set status='resolved'")
        self.assertIsNone(r.t3_request(db,"test"))
        with patch.object(r,"database",return_value=db), self.assertRaises(r.StaleRequest):
            r.t3_decide("test",current,"once")

    def test_cannot_start_or_send(self):
        with patch.object(r, "command") as command:
            for client in r.CLIENTS:
                for op in ("launch", "start", "send", "new", "prompt"):
                    with self.subTest(client=client,op=op), self.assertRaises(ValueError):
                        r.handle(dict(client=client,op=op,id="ses_a",text="test"))
            command.assert_not_called()

    def test_timestamps(self):
        self.assertEqual(r.epoch_ms("2026-01-01T00:00:00.125Z"), 1767225600125)
        self.assertEqual(r.epoch_ms("2026-01-01T03:00:00.125+03:00"), 1767225600125)
        for value in (0, None, True, "invalid", "2026-01-01", -5, float("nan")):
            with self.subTest(value=value):
                self.assertEqual(r.epoch_ms(value), 0)

    def test_outcome_and_activity(self):
        original=oc(outcome="succeeded")
        original["model"]["variant"]="medium"
        original["time"].update(idle=4,viewed=5,updated=8)
        complete=r.oc_item(original,{})
        self.assertEqual((complete["state"],complete["started"],complete["ended"]),("done",2,4))
        self.assertEqual((complete["updated"],complete["viewed"],complete["variant"]),(4,5,"medium"))
        self.assertNotIn("files",complete)
        self.assertEqual(r.oc_item(dict(original,outcome="cancelled"))["state"],"idle")
        self.assertEqual(r.oc_item(dict(original,outcome="failed"))["state"],"failed")
        # The active list may be newer than the busy/idle pair. Do not show
        # the previous run's timer while waiting for a matching timestamp.
        active=r.oc_item(original,{"ses_a":{}})
        self.assertEqual((active["state"],active["started"],active["ended"]),("running",0,0))
        original["time"]["busy"]=6
        self.assertEqual(r.oc_item(original)["state"],"running")
        self.assertEqual(r.oc_item(original,{})["state"],"idle")
        self.assertIsNone(r.oc_item(dict(original,parentID="parent")))
        self.assertIsNone(r.oc_item(dict(original,time={"archived":42})))

    def test_shared_sessions(self):
        def row(client,sid,state):
            return dict(client=client,id=sid,path="same",state=state,updated=0)
        with patch.object(r,"t3_list",return_value=([row("T3","thread","idle")],[],{"mirror"})), \
             patch.object(r,"oc_list",return_value=([row("OpenCode","mirror","idle"),row("OpenCode","review","ask")],[],set())):
            self.assertEqual([s["id"] for s in r.board()["sessions"]],["review","thread"])

    def test_running_older_thread_and_stale_timestamps(self):
        def api(path):
            return {
                "session?limit=60":[oc()],
                "session/active":{"ses_old":{}},
                "session/ses_old":oc("ses_old"),
                "session/ses_old/permission":[{"sessionID":"ses_old","id":"per_7","action":"edit"}],
            }[path]
        with patch.object(r,"api",side_effect=api):
            items,_,_=r.oc_list()
            self.assertEqual([(s["id"],s["state"]) for s in items],[("ses_a","idle"),("ses_old","ask")])

    def test_partial_rows_keep_other_sessions_and_reject_foreign_fetch(self):
        def api(path):
            return {
                "session?limit=60":[None,oc([]),oc("ses_good"),oc("ses_old")],
                "session/active":{"ses_bad/path":{}, "ses_missing":{}},
                "session/ses_missing":oc("ses_foreign"),
            }[path]
        warnings=[]
        with patch.object(r,"api",side_effect=api):
            items,_,_=r.oc_list(warnings)
        self.assertEqual([x["id"] for x in items],["ses_good","ses_old"])
        self.assertIn("OpenCode:partial",warnings)
        self.assertIsNone(r.oc_item(dict(oc(),time={"deleted":42})))

    def test_t3_tied_timestamp_keeps_question_first(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(r,"T3",r.Path(folder)):
            path=r.T3/"userdata/statev2.sqlite"
            path.parent.mkdir()
            with closing(sqlite3.connect(path)) as db:
                db.execute(f"create table {r.PREFIX}messages(thread_id,role,created_at,payload_json)")
                db.executemany(f"insert into {r.PREFIX}messages values(?,?,?,?)",
                    [("a",role,5,json.dumps({"text":role})) for role in ["user","assistant"]+["tool"]*25])
                db.commit()
                self.assertEqual([x["role"] for x in r.transcript("T3","a")["messages"]],["user","assistant"])

    def test_partial_response(self):
        with patch.object(r,"t3_list",side_effect=sqlite3.OperationalError()), \
             patch.object(r,"api",side_effect=lambda p:[oc()] if "limit" in p else None):
            result=r.board()
            self.assertEqual(result["issues"],["T3"])
            self.assertIn("OpenCode:activity",result["warnings"])
            self.assertEqual(len(result["sessions"]),1)

    def test_transcript_order(self):
        rows=[{"type":"idle"},{"type":"assistant","content":[{"type":"text","text":"reply"}]},
              {"type":"user","text":"first"}]
        with patch.object(r,"api",return_value=rows):
            self.assertEqual([m["text"] for m in r.transcript("OpenCode","ses_a")["messages"]],["first","reply"])

    def test_transcript_reasoning_is_separate_and_optional(self):
        rows=[{"type":"assistant","content":[{"type":"reasoning","text":"thinking"},
                 {"type":"tool","text":"not conversation text"},{"type":"text","text":"answer"}]},
              {"type":"assistant","content":[{"type":"reasoning_summary","text":"only summary"}]},
              {"type":"assistant","content":"plain"}]
        with patch.object(r,"api",return_value=rows):
            lines=r.transcript("OpenCode","ses_a")["messages"]
        self.assertEqual([(x["text"],x["reasoning"]) for x in lines],
                         [("plain",""),("","only summary"),("answer","thinking")])

    def test_t3_readonly_projection(self):
        with tempfile.TemporaryDirectory() as root, patch.object(r,"T3",r.Path(root)):
            path=r.T3/"userdata/statev2.sqlite"
            path.parent.mkdir()
            db=sqlite3.connect(path)
            self.addCleanup(db.close)
            db.executescript(f"""
                create table projection_projects(project_id,workspace_root,archived_at,deleted_at,updated_at);
                insert into projection_projects values('p','C:/project',null,null,0);
                create table {r.PREFIX}threads(thread_id,title,project_id,updated_at,payload_json,runtime_mode,
                                              provider_instance_id,deleted_at,archived_at);
                create table {r.PREFIX}runs(run_id,thread_id,ordinal,status,completed_at,payload_json);
                create table {r.PREFIX}runtime_requests(thread_id,kind,resolved_at,status,created_at);
                create table {r.PREFIX}messages(message_id,thread_id,run_id,created_at,search_text,payload_json,role);
                create table {r.PREFIX}provider_threads(provider_instance_id,payload_json);
                insert into {r.PREFIX}threads values ('old:a','title','p',5000,'{{}}',
                                                       'approval-required','multitool-opencode',null,null);
                insert into {r.PREFIX}runs values ('prior','old:a',0,'completed',100,'{{}}');
                insert into {r.PREFIX}runs values ('current','old:a',1,'running',null,'{{}}');
                insert into {r.PREFIX}runtime_requests values ('old:a','command',null,'pending',300);
            """)
            db.execute(f"insert into {r.PREFIX}messages values ('m1','old:a','prior',50,null,?,'assistant')",
                       (json.dumps({"text":"old reply"}),))
            db.execute(f"insert into {r.PREFIX}messages values ('m2','old:a','current',200,null,?,'user')",
                       (json.dumps({"text":"new question"}),))
            db.execute(f"update {r.PREFIX}threads set payload_json=?",
                       (json.dumps({"lastVisitedAt":140,"branch":"main","worktreePath":"C:/tree"}),))
            choice={"model":"multitool-local/gigachat-4","options":[{"id":"variant","value":"high"}]}
            db.execute(f"update {r.PREFIX}runs set payload_json=? where run_id='current'",
                       (json.dumps({"startedAt":200,"checkpointId":"cp","modelSelection":choice}),))
            db.commit()
            rows,_,_=r.t3_list()
            self.assertEqual(rows[0]["state"],"ask")
            self.assertEqual(rows[0]["preview"],"")
            self.assertEqual(rows[0]["kind"],"command")
            self.assertEqual((rows[0]["updated"],rows[0]["viewed"]),(300,140))
            self.assertEqual((rows[0]["model"],rows[0]["variant"]),("gigachat-4","high"))
            self.assertEqual((rows[0]["path"],rows[0]["branch"]),("C:/tree","main"))
            self.assertEqual(r.transcript("T3","old:a")["messages"][0]["text"],"old reply")
            db.execute(f"update {r.PREFIX}runtime_requests set status='resolved',resolved_at=320")
            db.commit()
            self.assertEqual(r.t3_list()[0][0]["state"],"running")
            db.execute(f"insert into {r.PREFIX}messages values ('m3','old:a','current',380,null,?,'assistant')",
                       (json.dumps({"text":"current reply"}),))
            db.execute(f"update {r.PREFIX}runs set status='completed', completed_at=400 where run_id='current'")
            db.commit()
            item=r.t3_list()[0][0]
            self.assertEqual(item["preview"],"current reply")
            self.assertEqual((item["state"],item["started"],item["ended"],item["updated"]),("done",200,400,400))
            self.assertNotIn("files",item)
            db.execute(f"create table {r.PREFIX}checkpoints(checkpoint_id,run_id,thread_id,status,payload_json)")
            db.execute(f"insert into {r.PREFIX}checkpoints values('cp','prior','old:a','ready',?)",
                       (json.dumps({"files":[{"additions":5,"deletions":1},{"additions":1,"deletions":2}]}),))
            db.commit()
            self.assertNotIn("files",r.t3_list()[0][0])
            db.execute(f"update {r.PREFIX}checkpoints set run_id='current'")
            db.commit()
            item=r.t3_list()[0][0]
            self.assertEqual((item["files"],item["additions"],item["deletions"]),(2,6,3))
            db.execute(f"update {r.PREFIX}runs set status='failed' where run_id='current'")
            db.commit()
            item=r.t3_list()[0][0]
            self.assertEqual(item["state"],"failed")
            self.assertNotIn("files",item)
            db.close()


if __name__ == "__main__":
    unittest.main()
