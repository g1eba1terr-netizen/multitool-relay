"""Offline synthetic rollout and Codex app-server tests. No account or CLI needed."""
import datetime as dt
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

import relay_codex as events


NOW = dt.datetime(2026, 1, 1, 12, tzinfo=dt.timezone.utc)
NOW_MS = int(NOW.timestamp() * 1000)
SID = "019a38fd-13cc-7112-9a4b-5b3f9644caaa"
OTHER = "019a38fd-13cc-7112-9a4b-5b3f9644cbbb"


def marker(kind, sec=0, turn="t1", ordinal=True, **fields):
    stamp = (NOW + dt.timedelta(seconds=sec)).isoformat().replace("+00:00", "Z")
    obj = {"timestamp": stamp}
    if ordinal:
        obj["ordinal"] = 27
    obj.update(type="event_msg", payload=dict(type=kind, turn_id=turn, **fields))
    return json.dumps(obj, separators=(",", ":")).encode() + b"\n"


class CodexEventTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        for p in (patch.dict(os.environ, {"CODEX_HOME": str(self.home)}),
                  patch.object(events.time, "time_ns", return_value=NOW_MS * 1_000_000)):
            p.start()
            self.addCleanup(p.stop)

    def write(self, content, sid=SID, age=0, suffix=""):
        day = dt.datetime.fromtimestamp(NOW.timestamp()).date() - dt.timedelta(days=age)
        folder = self.home / "sessions" / day.strftime("%Y/%m/%d")
        folder.mkdir(exist_ok=True, parents=True)
        path = folder / f"rollout-{day}T12-30-00-{sid}{suffix}.jsonl"
        path.write_bytes(content)
        return path

    def result(self, state, sec=0):
        self.assertEqual(events.read_events(), {
            "sessions": [{"id": SID, "state": state, "updated": NOW_MS + 1000 * sec}],
            "warning": None,
        })

    def test_absent_unavailable_nonabsolute_rejected_empty_ok(self):
        self.assertEqual(events.read_events(), {"sessions": [], "warning": "codex_events_unavailable"})
        with patch.dict(os.environ, {"CODEX_HOME": "relative"}):
            self.assertEqual(events.read_events()["warning"], "codex_events_unavailable")
        (self.home / "sessions").mkdir()
        self.assertEqual(events.read_events(), {"sessions": [], "warning": None})

    def test_lifecycle_interleaved_lines_and_completion_without_newline(self):
        start = marker("task_started", -1)
        path = self.write(start)
        self.result("running", -1)
        complete = marker("task_complete", last_agent_message="PRIVATE")
        path.write_bytes(start + marker("token_count") + complete[:-1])
        self.result("running", -1)
        path.write_bytes(start + marker("token_count") + complete)
        self.result("done")
        self.assertEqual(path.read_bytes(), start + marker("token_count") + complete)

    def test_v2_aliases_clock_and_legacy_without_ordinal(self):
        row = marker("turn_started", ordinal=False).replace(
            b"12:00:00Z", b"15:00:00.000+03:00")
        self.write(row)
        self.result("running")
        self.write(row + marker("turn_complete", ordinal=False, error=None))
        self.result("done")

    def test_error_field_aborts_and_non_terminal_error(self):
        for event, state in (
            (marker("task_complete", error={"message": "PRIVATE"}), "failed"),
            (marker("turn_aborted", reason="budget_limited"), "failed"),
            (marker("turn_aborted", reason="interrupted", turn=None), "idle"),
            (marker("turn_aborted", reason="replaced"), "idle"),
            (marker("error", message="PRIVATE"), "unknown"),
            (marker("error") + marker("task_complete"), "done"),
        ):
            with self.subTest(state=state):
                self.write(marker("task_started", -2) + event)
                self.result(state)

    def test_separate_sessions_recent_first_same_id_revert_deduplicated(self):
        self.write(marker("task_complete", -2), age=1)
        self.write(marker("turn_started", -1), suffix="_" + OTHER)
        self.write(marker("task_complete"), sid=OTHER)
        self.assertEqual(events.read_events()["sessions"], [
            dict(id=OTHER, updated=NOW_MS, state="done"),
            dict(id=SID, updated=NOW_MS - 1000, state="running"),
        ])

    def test_stale_or_superseded_starts_and_old_directory(self):
        self.write(marker("task_started", -601))
        self.result("unknown", -601)
        self.write(marker("task_started", -2, turn="t2") + marker("turn_aborted", -1))
        self.write(marker("task_started"), sid=OTHER, age=events._DAYS)
        self.result("running", -2)

    def test_old_start_cannot_resurrect_completed_turn(self):
        self.write(marker("task_complete", -1) + marker("task_started", -3))
        self.result("done", -1)

    def test_same_clock_in_different_rollouts_does_not_guess(self):
        self.write(marker("task_complete"))
        self.write(marker("task_started"), suffix="_" + OTHER)
        self.result("unknown")
        self.write(marker("task_complete"), suffix="_" + OTHER)
        self.result("done")

    def test_malformed_and_future_event_dont_mask_other_sessions(self):
        self.write(marker("task_complete"))
        for invalid in (marker("task_started", 3600), marker("task_started", turn=["bad"]),
                        marker("task_complete")[:-3] + b"###\n"):
            self.write(invalid, sid=OTHER)
            result = events.read_events()
            self.assertEqual(result["warning"], "codex_events_partial")
            self.assertEqual(result["sessions"], [dict(id=SID, state="done", updated=NOW_MS)])

    def test_only_lifecycle_records_decoded_and_output_allowlisted(self):
        # A model/tool cannot inject status via object-shaped text in a message.
        msg = marker("user_message", message=marker("task_started").decode())
        fake = marker("task_started").replace(b"event_msg", b"response_item")
        complete = marker("task_complete", last_agent_message="PRIVATE", cwd="PRIVATE")
        self.write(msg + complete + fake + marker("agent_message", message="PRIVATE"))
        self.write(complete, sid="not-a-uuid")
        (self.home / "auth.json").write_bytes(b"PRIVATE")
        with patch.object(events.json, "loads", wraps=json.loads) as loads:
            self.result("done")
            self.assertEqual(loads.call_count, 1)
        self.write(msg + fake)
        self.assertEqual(events.read_events(), {"sessions": [], "warning": "codex_events_unavailable"})

    def test_only_bounded_tails_and_complete_records(self):
        path = self.write(marker("task_started") + b"x" * events._BYTES + b"\n")
        self.assertEqual(events.read_events()["sessions"], [])
        path.write_bytes(b"x" * events._BYTES + marker("task_started") + marker("task_complete"))
        self.result("done")
        with patch.object(events, "_LINES", 2):
            self.write(marker("task_started") + marker("token_count") * 2)
            self.assertEqual(events.read_events()["sessions"], [])

    def test_cold_terminal_short_read_and_fallback_when_marker_further_back(self):
        old = NOW.timestamp() - 900
        older = marker("token_count") * 200
        end = marker("task_complete", -800)
        path = self.write(older + end)
        os.utime(path, (old, old))
        self.assertLess(sum(map(len, events._tail(path, NOW_MS))), events._FINISHED_TAIL)
        self.result("done", -800)
        path.write_bytes(end + older)
        os.utime(path, (old, old))
        self.result("done", -800)

    def test_directory_and_file_caps_and_private_read_error(self):
        self.write(marker("task_started"))
        self.write(marker("task_complete"), sid=OTHER)
        with patch.object(events, "_FILES", 1):
            self.assertEqual(len(events.read_events()["sessions"]), 1)
        with patch.object(events, "_ENTRIES_PER_DAY", 1):
            r = events.read_events()
            self.assertEqual((len(r["sessions"]), r["warning"]), (1, "codex_events_partial"))
        with patch.object(Path, "open", side_effect=PermissionError("PRIVATE")):
            self.assertEqual(events.read_events(), {"sessions": [], "warning": "codex_events_unavailable"})

    def test_reparse_points_and_directory_links_not_followed(self):
        info = type("Info", (), dict(st_mode=0o100644, st_file_attributes=0x400))
        self.assertFalse(events._regular(info))
        outside = self.home / "outside"
        outside.mkdir()
        try:
            (self.home / "sessions").symlink_to(outside, target_is_directory=True)
        except OSError:
            return  # Windows may require elevation to create symlinks.
        self.assertEqual(events.read_events()["warning"], "codex_events_unavailable")

    def test_widget_contract_no_names_no_prompt_no_cli(self):
        path = self.write(marker("task_started", last_agent_message="PRIVATE"))
        (self.home / "session_index.jsonl").write_bytes(b"PRIVATE")
        with patch.object(events.subprocess, "Popen", side_effect=AssertionError), \
                patch.object(Path, "open", autospec=True, side_effect=Path.open) as opened:
            self.assertEqual(events.read_sessions(), [
                dict(client="Codex", id=SID, state="running", updated=NOW_MS, read_only=True)])
            opened.assert_called_once_with(path, "rb", buffering=0)


def _frame(data):
    return json.dumps(data).encode() + b"\n"


INIT = _frame({"id": 1, "result": {"userAgent": "PRIVATE"}})
LIMIT = {"usedPercent": 34, "windowDurationMins": 300, "resetsAt": 1800000000}


class _Input(io.BytesIO):
    def close(self):
        self.payload = [json.loads(line) for line in self.getvalue().splitlines()]
        super().close()


def _process(output):
    child = Mock()
    child.stdin = _Input()
    child.stdout = io.BytesIO(output)
    return child


def _read(child, timeout=2.0):
    with patch.object(events, "_codex_exe", return_value="codex.exe"), \
            patch.object(events.subprocess, "Popen", return_value=child) as launch:
        result = events.read_quota(timeout)
    launch.assert_called_once()
    assert launch.call_args.args[0] == ["codex.exe", "app-server"]
    assert launch.call_args.kwargs["stderr"] == subprocess.DEVNULL
    assert launch.call_args.kwargs["shell"] is False
    return result


class QuotaTests(unittest.TestCase):
    def test_correct_bucket_and_order_and_zero_values(self):
        raw = {"rateLimitsByLimitId": {
            "something_else": {"primary": LIMIT},
            "codex": {"secondary": {"usedPercent": 100, "windowDurationMins": 10080},
                      "primary": dict(LIMIT, usedPercent=0)}},
            "rateLimits": {"primary": LIMIT}}
        self.assertEqual(events.quota_windows(raw), [
            {"remaining": 100, "minutes": 300, "resets": 1800000000},
            {"remaining": 0, "minutes": 10080, "resets": None},
        ])

    def test_legacy_fallback_does_not_copy_another_limit(self):
        raw = {"rateLimits": {"primary": LIMIT}, "rateLimitsByLimitId": None}
        self.assertEqual(events.quota_windows(raw)[0]["remaining"], 66)
        raw["rateLimits"]["limitId"] = "unrelated"
        self.assertEqual(events.quota_windows(raw), [])

    def test_no_zero_or_one_hundred_for_invalid_data(self):
        for payload in (None, [], 0, {}, {"rateLimits": "PRIVATE"}, {"rateLimitsByLimitId": []}):
            self.assertEqual(events.quota_windows(payload), [])
        for bad in (True, False, None, -1, 101, "20", float("inf"), float("nan"), {}, []):
            with self.subTest(bad=bad):
                raw = {"rateLimits": {"primary": {"usedPercent": bad}}}
                self.assertEqual(events.quota_windows(raw), [])
        raw = {"rateLimits": {"primary": {"usedPercent": 2.5, "windowDurationMins": True,
                                          "resetsAt": 1800000000000}}}
        self.assertEqual(events.quota_windows(raw), [{"remaining": 97.5, "minutes": None, "resets": None}])

    def test_allowlisted_output_and_read_only_request_sequence(self):
        data = {"accountId": "PRIVATE", "rateLimits": {"primary": LIMIT, "planType": "PRIVATE"}}
        child = _process(
            _frame({"method": "notification", "params": {"anything": "PRIVATE"}})
            + _frame({"id": True, "error": "not id 1"}) + INIT
            + _frame({"id": 2, "method": "request", "params": "PRIVATE"})
            + _frame({"id": 44, "result": {"ignored": True}})
            + _frame({"id": 2, "result": data}))
        self.assertEqual(_read(child), {"quota": [
            {"remaining": 66, "minutes": 300, "resets": 1800000000}
        ], "warning": None})
        messages = child.stdin.payload
        self.assertEqual([m["method"] for m in messages],
                         ["initialize", "initialized", "account/rateLimits/read"])
        self.assertEqual(messages[-1], {"id": 2, "method": "account/rateLimits/read"})
        self.assertTrue(child.stdout.closed and child.stdin.closed)
        child.kill.assert_not_called()

    def test_positive_percent_does_not_imply_usage_allowed(self):
        data = {"ordinaryUsageAllowed": False, "rateLimits": {"primary": LIMIT}}
        result = _read(_process(INIT + _frame({"id": 2, "result": data})))
        self.assertEqual(result["warning"], "codex_restricted")
        self.assertEqual(result["quota"][0]["remaining"], 66)

    def test_missing_windows_and_rpc_errors_are_distinct(self):
        empty = _read(_process(INIT + _frame({"id": 2, "result": {}})))
        self.assertEqual(empty, {"quota": [], "warning": "codex_no_quota"})
        for data in (b"", b"not json\n", b"\xff\n", INIT,
                     INIT + _frame({"id": 2, "error": {"message": "PRIVATE"}})):
            self.assertEqual(_read(_process(data)), {"quota": [], "warning": "codex_unavailable"})
        child = _process(_frame({"id": 1, "error": "PRIVATE"}))
        self.assertEqual(_read(child)["warning"], "codex_unavailable")
        self.assertEqual([m["method"] for m in child.stdin.payload], ["initialize"])

    def test_frame_and_notification_limits_are_enforced(self):
        valid = INIT + _frame({"id": 2, "result": {"rateLimits": {"primary": LIMIT}}})
        for prefix in (_frame({"note": "x" * events._MAX_FRAME}),
                       _frame({"method": "note"}) * events._MAX_FRAMES,
                       _frame({"method": "note", "params": "x" * 100000}) * 22):
            self.assertEqual(_read(_process(prefix + valid))["warning"], "codex_unavailable")

    def test_timeout_stops_only_the_private_child_and_closes_pipes(self):
        killed = threading.Event()

        class Blocked(io.BytesIO):
            def readline(self, size):
                killed.wait(3)
                return b""

        child = _process(b"")
        child.stdout = Blocked()
        child.wait.side_effect = [subprocess.TimeoutExpired("private test", 0), 0]
        child.kill.side_effect = killed.set
        self.assertEqual(_read(child, 0.05), {"quota": [], "warning": "codex_timeout"})
        child.kill.assert_called_once()
        self.assertTrue(child.stdin.closed and child.stdout.closed)
        self.assertEqual(child.wait.call_count, 2)
        self.assertTrue(all(0 <= call.kwargs["timeout"] <= 0.5 for call in child.wait.call_args_list))

    def test_missing_exe_and_launch_error_are_safe(self):
        with patch.object(events, "_codex_exe", return_value=None):
            self.assertEqual(events.read_quota(), {"quota": [], "warning": "codex_missing"})
        with patch.object(events, "_codex_exe", return_value="codex.exe"), \
                patch.object(events.subprocess, "Popen", side_effect=OSError("PRIVATE")):
            self.assertEqual(events.read_quota(), {"quota": [], "warning": "codex_unavailable"})

    def test_exhausted_deadline_cannot_start_a_child(self):
        with patch.object(events, "_codex_exe", return_value="codex.exe"), \
                patch.object(events.time, "monotonic", side_effect=[10, 11]), \
                patch.object(events.subprocess, "Popen") as launch:
            self.assertEqual(events.read_quota(0.25)["warning"], "codex_timeout")
            for invalid in (0, -1, False, True, "6", None, float("nan"), 61):
                self.assertEqual(events.read_quota(invalid)["warning"], "codex_timeout")
            launch.assert_not_called()

    @unittest.skipUnless(os.name == "nt", "Windows paths")
    def test_windows_unc_and_relative_paths_are_never_probed(self):
        with patch.dict(os.environ, {"APPDATA": r"\\server\share\appdata"}), \
                patch.object(os, "get_exec_path", return_value=[".", "", r'"\\server\share"', r".\bin"]), \
                patch.object(Path, "is_file", side_effect=AssertionError):
            self.assertIsNone(events._codex_exe())

    @unittest.skipUnless(os.name == "nt", "Windows paths")
    def test_windows_npm_native_binary_not_wrapper(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(events, "os") as platform:
            platform.name = "nt"
            platform.environ = {"APPDATA": tmp}
            platform.get_exec_path.return_value = [".", str(Path(tmp) / "npm")]
            exe = Path(tmp) / "npm/node_modules/@openai/codex/node_modules/@openai/codex-win32-x64"
            exe = exe / "vendor/x86_64-pc-windows-msvc/bin/codex.exe"
            exe.parent.mkdir(parents=True)
            (Path(tmp) / "npm/codex.cmd").touch()
            self.assertIsNone(events._codex_exe())
            exe.touch()
            self.assertEqual(events._codex_exe(), exe)


if __name__ == "__main__":
    unittest.main()
