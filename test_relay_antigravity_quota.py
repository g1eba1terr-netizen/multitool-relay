"""Offline fixtures: no user session or live quota call is required."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import nullcontext
from unittest.mock import patch

import relay_antigravity_quota as ag


def _group(*buckets, name="Gemini Models"):
    return {"name": name, "buckets": list(buckets)}


def _report(*groups):
    return {"status": "SUCCESS", "command": {"name": "usage", "data": {"groups": list(groups)}}}


class QuotaTests(unittest.TestCase):
    def test_command_and_direct_report(self):
        groups = [
            _group({"id": "gemini-weekly", "window": "weekly", "remaining_fraction": 1.0,
                    "reset_time": "2030-01-01T00:00:00Z"},
                   {"id": "gemini-5h", "remaining_fraction": 0}),
            _group({"window": "weekly", "remaining": {"case": "remainingFraction", "value": 0.025}},
                   {"window": "5h", "remainingFraction": 0.8125, "resetTime": "2030-01-01T03:00:00+03:00"},
                   name="Claude and GPT models"),
            {"displayName": "Gemini 4 Argon", "buckets": [
                {"window": "weekly", "remaining": {"remainingFraction": 0.53}}]},
        ]
        expected = [
            dict(label="Gemini", minutes=300, resets=None, remaining=0),
            dict(label="Gemini", minutes=10080, resets=1893456000, remaining=100),
            dict(label="Claude/GPT", minutes=300, resets=1893456000, remaining=81.25),
            dict(label="Claude/GPT", minutes=10080, resets=None, remaining=2.5),
            dict(label="Gemini 4 Argon", minutes=10080, resets=None, remaining=53),
        ]
        self.assertEqual(ag.quota_windows(_report(*groups)), expected)
        self.assertEqual(ag.quota_windows({"groups": groups}), expected)

    def test_no_usage_counts_or_synthetic_percentages(self):
        for value in [None, -1, 1.01, 65, False, True, "0.75", [], {}, float("nan"), float("inf")]:
            bucket = {"id": "gemini-5h", "remainingFraction": value}
            self.assertEqual(ag.quota_windows(_report(_group(bucket))), [])
        invalid = [
            {"id": "gemini-5h", "remaining": {"case": "remainingCount", "value": 1}},
            {"id": "gemini-5h", "remainingCount": 1},
            {"id": "gemini-5h", "remaining_fraction": 1, "disabled": True},
            {"id": "gemini-5h", "window": "weekly", "remaining_fraction": 1},
            {"id": "3p-5h", "remaining_fraction": 1},
            {"window": "unpublished", "remainingFraction": 1},
            {"id": "gemini-5h", "remaining_fraction": 1, "disabled": "false"},
        ]
        self.assertEqual(ag.quota_windows(_report(_group(*invalid))), [])

    def test_reject_failed_and_unrelated_envelopes(self):
        group = _group({"id": "gemini-weekly", "remaining_fraction": 0.85})
        for status in ("PENDING", "ERROR", "success", None):
            self.assertEqual(ag.quota_windows(dict(_report(group), status=status)), [])
        unrelated = _report(group)
        unrelated["command"]["name"] = "models"
        for payload in [None, [], {}, 1, "private", {"groups": [{}]}, unrelated,
                        {"command": _report(group)["command"]}, {"error": "private", "groups": [group]}]:
            self.assertEqual(ag.quota_windows(payload), [])

    def test_no_names_diagnostics_or_arbitrary_labels_leave_adapter(self):
        report = _report(_group({"id": "gemini-5h", "name": "private", "remaining_fraction": 0.5,
                                 "reset_time": "2030-01-01T00:00:00"}, name="private@example.invalid"),
                         _group({"window": "5h", "remainingFraction": 0.5}, name="Private"))
        report.update(email="private@example.invalid", response="private", usage={"input_tokens": 33})
        self.assertEqual(ag.quota_windows(report), [
            dict(label="Gemini", minutes=300, resets=None, remaining=50)])

    def test_disagreeing_duplicate_is_unavailable(self):
        buckets = [{"id": "gemini-5h", "remaining_fraction": x} for x in (0.3, 0.7, 0.7)]
        self.assertEqual(ag.quota_windows(_report(_group(*buckets))), [])


class LauncherTests(unittest.TestCase):
    def test_missing_native_exe_does_not_invoke_anything(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp) / "agy" / "bin"
            folder.mkdir(parents=True)
            (folder / "agy.cmd").touch()
            (Path(temp) / "agy.exe").touch()
            with patch.dict(os.environ, LOCALAPPDATA=temp, PATH=temp), patch.object(ag, "_run") as run:
                self.assertEqual(ag.read_quota(), {"quota": [], "warning": "antigravity_cli_missing"})
                run.assert_not_called()

    def test_signature_failure_never_executes_binary(self):
        with (patch.object(ag, "_launcher", return_value=Path("agy.exe")),
              patch.object(ag, "_verified_launcher", side_effect=ValueError("private")),
              patch.object(ag, "_run") as run):
            self.assertEqual(ag.read_quota(), {"quota": [], "warning": "antigravity_unavailable"})
            run.assert_not_called()

    @unittest.skipUnless(os.name == "nt", "Windows Authenticode")
    def test_unsigned_executable_is_rejected_without_launch(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "agy.exe"
            path.write_bytes(b"not signed")
            with patch.object(ag, "_launcher", return_value=path), patch.object(ag, "_run") as run:
                self.assertEqual(ag.read_quota(), {"quota": [], "warning": "antigravity_unavailable"})
                run.assert_not_called()

    def _invoke(self, *responses):
        with (patch.object(ag, "_launcher", return_value=Path("agy.exe")),
              patch.object(ag, "_verified_launcher", return_value=nullcontext()),
              patch.object(ag, "_run", side_effect=responses) as run):
            return ag.read_quota(), run.call_args_list

    def test_no_version_fallback(self):
        for version in (b"1.5.21", b"v1.5.22", b"1.5.22-preview", b"latest", b"", b"1.5.22\nwarning"):
            result, calls = self._invoke(version)
            self.assertEqual(result, {"quota": [], "warning": "antigravity_cli_old"})
            self.assertEqual([c.args[0] for c in calls], [["agy.exe", "--version"]])

    def test_exact_invocation_and_scoped_environment(self):
        raw = json.dumps(_report(_group({"id": "gemini-weekly", "remaining_fraction": 0.63}))).encode()
        for version in (b"1.5.22\n", b"1.5.30", b"2.0.0"):
            with patch.dict(os.environ, GEMINI_API_KEY="private", AGY_CLI_DISABLE_AUTO_UPDATE="false"):
                result, calls = self._invoke(version, raw)
            self.assertEqual([c.args[0] for c in calls], [["agy.exe", "--version"], ["agy.exe", "usage", "--json"]])
            self.assertEqual(calls[0].args[3], calls[1].args[3])
            self.assertEqual(calls[1].args[4], 1024 * 1024)
            for c in calls:
                self.assertEqual(c.args[2]["AGY_CLI_DISABLE_AUTO_UPDATE"], "true")
                self.assertNotIn("GEMINI_API_KEY", c.args[2])
                self.assertFalse(Path(c.args[1]).exists())
            self.assertEqual(result, {"warning": None, "quota": [
                dict(label="Gemini", minutes=10080, remaining=63, resets=None)]})

    def test_no_raw_errors_returned(self):
        for error, warning in ((OSError("private"), "antigravity_unavailable"),
                               (b"private", "antigravity_unavailable"),
                               (b"{}", "antigravity_no_quota"),
                               (subprocess.TimeoutExpired("private", 1), "antigravity_timeout")):
            result, _ = self._invoke(b"1.5.22", error)
            self.assertEqual(result, {"quota": [], "warning": warning})

    def test_real_child_output_and_time_bounds(self):
        # Only Python subprocess fixtures; never the installed CLI.
        with tempfile.TemporaryDirectory() as temp:
            def launch(source, cap=10, timeout=4):
                return ag._run([sys.executable, "-I", "-B", "-c", source], temp, os.environ,
                               time.monotonic() + timeout, cap)
            self.assertEqual(launch("import sys; assert not sys.stdin.read(); print('ready')").strip(), b"ready")
            with self.assertRaises(ValueError):
                launch("print('A'*1000000)")
            with self.assertRaises(ValueError):
                launch("raise SystemExit(1)")
            with self.assertRaises(TimeoutError):
                launch("import time; time.sleep(30)", timeout=0.25)


if __name__ == "__main__":
    unittest.main()
