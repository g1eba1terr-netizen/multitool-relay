"""Offline contract tests for the local, observational WPF adapter."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import relay_harness_overview as overview
import relay_sessions as relay


def session(client, sid, state="running", at=90, **extra):
    return dict(client=client, id=sid, state=state, updated=at, **extra)


class OverviewTests(unittest.TestCase):
    def setUp(self):
        self.feed = self.enterContext(patch.object(relay, "kompik_list", return_value={"sessions": []}))
        self.t3 = self.enterContext(patch.object(overview, "read_t3", return_value=([], set())))
        self.app = self.enterContext(patch.object(overview, "read_antigravity", return_value=None))
        self.activity = self.enterContext(patch.object(overview, "read_antigravity_activity", return_value=[]))
        self.codex = self.enterContext(patch.object(overview, "read_codex_sessions", return_value=[]))
        # No transcript reads or decisions, even when a session needs attention.
        for name in ("transcript", "decide", "t3_decide", "api", "command"):
            guarded = self.enterContext(patch.object(relay, name, side_effect=AssertionError))
            self.addCleanup(guarded.assert_not_called)

    def snapshot(self):
        out = overview.read_overview(relay)
        self.assertNotIn("PRIVATE", json.dumps(out))
        for row in out["sessions"]:
            self.assertEqual(set(row), {"client", "id", "model", "provider", "state", "updated", "read_only"})
            self.assertIs(row["read_only"], True)
        return out

    def test_strict_metadata_and_no_drive_paths(self):
        valid = session("T3", "mcp:good", "ask", model="vendor/model-v4.1:free", provider="native",
                        read_only=False, title="PRIVATE", path="PRIVATE", request={"action": "PRIVATE"})
        self.feed.return_value = {"sessions": [valid, None, {"client": "PRIVATE"}, session("T3", "../PRIVATE")],
                                  "warnings": ["PRIVATE"], "issues": ["PRIVATE", "OpenCode"]}
        for bad in ("C:/PRIVATE", r"Z:\PRIVATE", "//PRIVATE", "https://PRIVATE", "PRIVATE note", {"body": "PRIVATE"}):
            with self.subTest(value=bad):
                self.t3.return_value = ([session("T3", "t3_2", ["PRIVATE"], True, provider=bad, model=bad)], set())
                out = self.snapshot()
                self.assertEqual(out["issues"], ["OpenCode"])
                self.assertEqual(len(out["sessions"]), 2)
                first, second = out["sessions"]
                self.assertEqual((first["id"], first["model"]), ("mcp:good", valid["model"]))
                self.assertEqual((second["state"], second["updated"], second["provider"], second["model"]),
                                 ("unknown", 0, "", ""))

    def test_linked_sessions_not_titles_control_identity_and_priority(self):
        oc = session("OpenCode", "ses_parallel", at=125, title="PRIVATE")
        self.feed.return_value = {"sessions": [oc, oc, session("OpenCode", "ses_linked"),
                                               session("T3", "ses_parallel", "done", 200)]}
        self.t3.return_value = ([session("T3", "mcp:alpha", "ask", 50), session("T3", "mcp:beta", at=60)],
                                {"ses_linked", "not_a_session", None})
        self.assertEqual([(x["client"], x["id"]) for x in self.snapshot()["sessions"]],
                         [("T3", "mcp:alpha"), ("OpenCode", "ses_parallel"),
                          ("T3", "mcp:beta"), ("T3", "ses_parallel")])

    def test_only_exact_antigravity_uuid_hides_same_underlying_conversation(self):
        linked = "1234abcd-1234-4321-8888-123456789abc"
        other = "1234abcd-1234-4321-8888-123456789abd"
        self.app.return_value = dict(installed=True, running=True)
        self.t3.return_value = ([session("T3", "t3:ag", provider="antigravity")],
                                {linked.upper(), other[:-1], "ag_invalid"})
        self.activity.return_value = [session("Antigravity", linked), session("Antigravity", other)]
        self.feed.return_value = {"sessions": [session("OpenCode", linked)]}
        self.assertEqual({(x["client"], x["id"]) for x in self.snapshot()["sessions"]},
                         {("T3", "t3:ag"), ("Antigravity", other), ("OpenCode", linked)})

    def test_codex_rows_do_not_scan_quota_or_expose_chat_content(self):
        self.codex.return_value = [session("Codex", "01abc", "done", title="PRIVATE"),
                                   session("T3", "wrong", title="PRIVATE")]
        with patch.object(overview, "read_codex_quota", side_effect=AssertionError) as quota:
            out = self.snapshot()
        self.assertEqual([(r["client"], r["id"]) for r in out["sessions"]], [("Codex", "01abc")])
        quota.assert_not_called()

    def test_desktop_presence_never_creates_task(self):
        for raw, expected in ((True, True), (False, False), (1, None), (None, None)):
            with self.subTest(running=raw):
                self.app.return_value = dict(installed=True, running=raw, state="running", cmd="PRIVATE")
                out = self.snapshot()
                self.assertEqual(out["sessions"], [])
                app, = out["apps"]
                self.assertIs(app["running"], expected)
                self.assertEqual((app["kind"], app["state"], app["read_only"]), ("app", "unknown", True))

    def test_no_stale_running_or_ask_when_desktop_disappears(self):
        for state in ("running", "ask"):
            self.activity.return_value = [session("Antigravity", "conversation", state)]
            self.app.return_value = dict(installed=True, running=True)
            self.assertEqual(self.snapshot()["sessions"][0]["state"], state)
            for flag in (False, None):
                self.app.return_value = dict(installed=True, running=flag)
                self.assertEqual(self.snapshot()["sessions"][0]["state"], "unknown")

    def test_independent_failures_do_not_replay_last_good_data(self):
        self.t3.return_value = ([session("T3", "mcp:t3")], set())
        self.feed.return_value = {"sessions": [session("OpenCode", "ses_one")]}
        self.assertEqual(len(self.snapshot()["sessions"]), 2)
        self.t3.side_effect = self.app.side_effect = self.activity.side_effect = OSError("PRIVATE")
        partial = self.snapshot()
        self.assertEqual([r["id"] for r in partial["sessions"]], ["ses_one"])
        self.assertEqual(set(partial["issues"]), {"Antigravity", "T3"})
        self.feed.side_effect = TimeoutError("PRIVATE")
        empty = self.snapshot()
        self.assertFalse(empty["sessions"] or empty["apps"])
        self.assertEqual(set(empty["issues"]), {"Antigravity", "T3", "OpenCode"})


class IsolatedEntrypointTests(unittest.TestCase):
    def test_wpf_invocation_loads_only_shipped_siblings(self):
        # No native CLI, state database or user configuration in the temporary home.
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            payload = root / "widget files"
            payload.mkdir()
            for name in ("relay_sessions.py", "relay_harness_overview.py"):
                shutil.copyfile(Path(__file__).with_name(name), payload / name)
            (payload / "relay_t3_native.py").write_text(
                "def t3_native_list(warnings, **kwargs):\n"
                "    return [dict(client='T3', id='mcp:fixture', state='idle')], [], set()\n", encoding="utf8")
            (payload / "relay_antigravity.py").write_text(
                "def read_status(): return dict(installed=True, running=True)\n", encoding="utf8")
            (root / "relay_harness_overview.py").write_text("raise RuntimeError('wrong origin')", encoding="utf8")
            env = dict(os.environ, APPDATA=directory, LOCALAPPDATA=directory, T3CODE_HOME=directory,
                       USERPROFILE=directory, HOME=directory, PYTHONPATH=directory)
            result = subprocess.run([sys.executable, "-I", "-B", str(payload / "relay_sessions.py")],
                                    cwd=root, env=env, timeout=12, input=b'{"op":"harness_overview"}',
                                    capture_output=True, check=True)
            out = json.loads(result.stdout)
            self.assertEqual([r["id"] for r in out["sessions"]], ["mcp:fixture"])
            self.assertEqual([r["state"] for r in out["apps"]], ["unknown"])
            self.assertIn("OpenCode", out["issues"])
            self.assertFalse((root / "userdata" / "statev2.sqlite").exists())


if __name__ == "__main__":
    unittest.main()
