"""Offline tests of the quota panel boundary, without touching any provider or profile."""
import ast
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

import relay_harness_overview as overview
import relay_sessions as relay

ROOT = Path(__file__).resolve().parent


def measured(remaining, minutes=300, resets=2050000000, **extra):
    return dict(remaining=remaining, minutes=minutes, resets=resets, **extra)


class HarnessQuotaTests(unittest.TestCase):
    def setUp(self):
        self.codex = self.enterContext(patch.object(overview, "read_codex_quota", return_value={}))
        self.ag = self.enterContext(patch.object(overview, "read_antigravity_quota", return_value={}))

    def snapshot(self, transport=None):
        result = overview.read_quotas(transport)
        self.assertEqual(set(result), {"providers"})
        self.assertNotIn("PRIVATE", json.dumps(result, allow_nan=False))
        providers = result["providers"]
        self.assertCountEqual([p["client"] for p in providers], ["Codex", "Antigravity", "T3", "OpenCode"])
        by_name = {p["client"]: p for p in providers}
        for p in providers:
            self.assertEqual(set(p), {"client", "status", "windows"})
            for row in p["windows"]:
                self.assertTrue({"remaining", "minutes", "resets"} <= set(row))
                self.assertFalse(set(row) - {"remaining", "minutes", "resets", "label"})
        for client in (("T3", "OpenCode") if transport is None else ("T3",)):
            # Never copy the upstream Codex/Antigravity or MultiTool balance.
            self.assertEqual(by_name[client], dict(client=client, status="unsupported", windows=[]))
        return by_name

    def test_real_zero_full_and_fractional_are_distinct_from_unknown(self):
        self.codex.return_value = {"quota": [measured(0), measured(100, 10080)]}
        self.ag.return_value = {"quota": [measured(15.5, None, None, label="Gemini 3.1 Pro")]}
        actual = self.snapshot()
        self.codex.assert_called_once_with()
        self.ag.assert_called_once_with()
        for client, source in (("Codex", self.codex), ("Antigravity", self.ag)):
            self.assertEqual(actual[client]["status"], "available")
            self.assertEqual(actual[client]["windows"], source.return_value["quota"])

    def test_real_provider_parsers_agree_on_units_and_leave_counts_unknown(self):
        import relay_antigravity_quota as ag
        import relay_codex as codex

        # Codex reports percent USED; Antigravity reports a fraction REMAINING.
        self.codex.return_value = {"quota": codex.quota_windows({
            "rateLimits": {"primary": {"usedPercent": 62.5, "windowDurationMins": 300}},
            "account": "PRIVATE"})}
        self.ag.return_value = {"quota": ag.quota_windows({
            "groups": [{"name": "Gemini", "buckets": [
                {"id": "gemini-5h", "remainingFraction": 0.375},
                {"id": "gemini-weekly", "remainingCount": 95}],
                "metadata": "PRIVATE"}]})}
        result = self.snapshot()
        self.assertEqual(result["Codex"]["windows"], [measured(37.5, 300, None)])
        self.assertEqual(result["Antigravity"]["windows"], [measured(37.5, 300, None, label="Gemini")])

    def test_probes_run_concurrently_without_delaying_each_other(self):
        gate = threading.Barrier(2, timeout=5)

        def read():
            gate.wait()
            return {"quota": [measured(30)]}

        self.codex.side_effect = self.ag.side_effect = read
        result = self.snapshot()
        for client in ("Codex", "Antigravity"):
            self.assertEqual(result[client]["status"], "available")

    def test_bad_percentages_are_not_clamped_to_valid_balances(self):
        invalid = (None, True, False, -0.1, 100.01, "30", 10**1000, float("inf"), float("nan"), [], {})
        self.codex.return_value = {"quota": [None, {}, "PRIVATE", *(measured(bad) for bad in invalid)]}
        self.ag.return_value = {"quota": [{"minutes": 300, "used": 0, "total": 100}]}
        result = self.snapshot()
        for client in ("Codex", "Antigravity"):
            row = result[client]
            self.assertEqual((row["status"], row["windows"]), ("unavailable", []))

    def test_invalid_time_fields_are_unknown_not_synthetic_and_label_is_optional(self):
        for value in (0, -1, True, "300", 1.5, 10**19, {}, []):
            with self.subTest(value=value):
                self.ag.return_value = {"quota": [measured(74, value, value, label="C:/PRIVATE\\profile",
                                                          note="PRIVATE", email="PRIVATE")],
                                        "warning": "PRIVATE", "identity": "PRIVATE"}
                self.assertEqual(self.snapshot()["Antigravity"]["windows"], [measured(74, None, None)])
        self.codex.return_value = {"quota": [measured(42, 525600, 253402300799), measured(3, 1, 1)]}
        self.assertEqual(self.snapshot()["Codex"]["windows"], self.codex.return_value["quota"])

    def test_duplicates_do_not_hide_distinct_named_models_and_result_is_bounded(self):
        rows = [measured(20, label="Gemini Pro"), measured(20, label="Gemini Flash")]
        self.ag.return_value = {"quota": [rows[0], *rows]}
        self.assertEqual(self.snapshot()["Antigravity"]["windows"], rows)
        self.ag.return_value = {"quota": [measured(i, label="Model " + str(i)) for i in range(60)]}
        self.assertEqual(len(self.snapshot()["Antigravity"]["windows"]), 16)

    def test_no_stale_or_cross_provider_balances_after_independent_failures(self):
        self.codex.return_value = {"quota": [measured(53)]}
        self.ag.return_value = {"quota": [measured(22)]}
        self.assertEqual(self.snapshot()["Codex"]["status"], "available")
        for client, mock, other, expected in (("Codex", self.codex, "Antigravity", 22),
                                              ("Antigravity", self.ag, "Codex", 53)):
            with self.subTest(client=client):
                mock.side_effect = TimeoutError("PRIVATE")
                result = self.snapshot()
                self.assertEqual(result[client]["status"], "unavailable")
                self.assertEqual(result[client]["windows"], [])
                self.assertEqual(result[other]["windows"], [measured(expected)])
                mock.side_effect = None
        self.codex.return_value = None
        self.ag.return_value = {"quota": "PRIVATE", "warning": ["PRIVATE"]}
        self.assertTrue(all(not p["windows"] for p in self.snapshot().values()))

    def test_missing_and_restricted_do_not_become_regular_available(self):
        self.codex.return_value = {"warning": "codex_missing"}
        self.ag.return_value = {"warning": "antigravity_cli_missing"}
        result = self.snapshot()
        for client in ("Codex", "Antigravity"):
            self.assertEqual((result[client]["status"], result[client]["windows"]), ("not_configured", []))
        self.codex.return_value = {"warning": "codex_restricted", "quota": [measured(0)]}
        self.ag.return_value = {"warning": "antigravity_restricted", "quota": []}
        result = self.snapshot()
        self.assertEqual(result["Codex"]["status"], "restricted")
        self.assertEqual(result["Codex"]["windows"], [measured(0)])
        self.assertEqual(result["Antigravity"]["status"], "restricted")
        self.assertFalse(result["Antigravity"]["windows"])

    def test_opencode_uses_read_only_transport_and_only_the_go_plan(self):
        self.codex.return_value = {"quota": [measured(47)]}
        real_go = dict(rolling=dict(percent=20, limited=False, resetsAt=4102444800000))
        expected = [measured(80, 300, 4102444800, label="Go 5h")]
        for data, status, windows in (({"go": real_go}, "available", expected),
                                      (None, "not_configured", []),
                                      ({"budgets": [{"spent": 7}]}, "not_configured", []),
                                      ({"remaining": 99}, "unavailable", [])):
            with (self.subTest(status=status), patch.object(relay, "executable", return_value="fixture.exe"),
                  patch.object(relay, "command", return_value={"data": data}) as command):
                result = self.snapshot(relay)
                command.assert_called_once_with(["fixture.exe", "api", "GET", "/api/experimental/usage/limits"])
                self.assertEqual(result["OpenCode"], dict(client="OpenCode", status=status, windows=windows))
                self.assertEqual(result["Codex"]["windows"], [measured(47)])
        with patch.object(relay, "api", side_effect=TimeoutError("PRIVATE")):
            result = self.snapshot(relay)
            self.assertEqual(result["OpenCode"], dict(client="OpenCode", status="unavailable", windows=[]))
            self.assertEqual(result["Codex"]["windows"], [measured(47)])

    def test_session_poll_does_not_trigger_quota_processes(self):
        with (patch.object(relay, "kompik_list", return_value={}),
              patch.object(overview, "read_t3", return_value=([], [])),
              patch.object(overview, "read_codex_sessions", return_value=[]),
              patch.object(overview, "read_antigravity", return_value=None),
              patch.object(overview, "read_antigravity_activity", return_value=[])):
            self.assertNotIn("providers", overview.read_overview(relay))
        self.codex.assert_not_called()
        self.ag.assert_not_called()


class QuotaDistributionTests(unittest.TestCase):
    def test_real_isolated_wpf_entrypoint_uses_only_bundled_readers(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            payload = root / "widget files"
            payload.mkdir()
            for name in ("relay_sessions.py", "relay_harness_overview.py"):
                shutil.copyfile(ROOT / name, payload / name)
            for module, remaining in (("relay_codex.py", 0), ("relay_antigravity_quota.py", 75)):
                (payload / module).write_text(f"def read_quota(): return dict(quota=[dict(remaining={remaining})])\n",
                                              encoding="utf8")
                (root / module).write_text("raise RuntimeError('unexpected module origin')", encoding="utf8")
            (payload / "relay_opencode_quota.py").write_text(
                "def read_quota(get):\n"
                "    assert callable(get)\n"
                "    return dict(quota=[], warning='no_linked_plan')\n", encoding="utf8")
            env = dict(os.environ, APPDATA=directory, LOCALAPPDATA=directory, T3CODE_HOME=directory,
                       CODEX_HOME=directory, USERPROFILE=directory, HOME=directory, PYTHONPATH=directory)
            result = subprocess.run([sys.executable, "-I", "-B", str(payload / "relay_sessions.py")],
                                    cwd=root, env=env, input=b'{"op":"harness_quotas"}', timeout=12,
                                    capture_output=True, check=True)
            self.assertEqual(result.stderr, b"")
            self.assertEqual({p["client"]: p["windows"] for p in json.loads(result.stdout)["providers"]}, {
                "Codex": [measured(0, None, None)], "Antigravity": [measured(75, None, None)],
                "T3": [], "OpenCode": []})
            # A broken optional sibling must not hide a valid Codex balance.
            (payload / "relay_antigravity_quota.py").write_text("raise OSError('PRIVATE')", encoding="utf8")
            broken = subprocess.run([sys.executable, "-I", "-B", str(payload / "relay_sessions.py")],
                                    cwd=root, env=env, input=b'{"op":"harness_quotas"}', timeout=12,
                                    capture_output=True, check=True)
            rows = {p["client"]: p for p in json.loads(broken.stdout)["providers"]}
            self.assertEqual(rows["Codex"]["windows"], [measured(0, None, None)])
            self.assertEqual(rows["Antigravity"]["status"], "unavailable")
            self.assertEqual(rows["OpenCode"]["status"], "not_configured")
            self.assertNotIn(b"PRIVATE", broken.stdout + broken.stderr)
            self.assertFalse((root / "userdata").exists())

    def test_adapter_files_ship_together_for_setup_and_updater(self):
        def items(filename, name):
            tree = ast.parse((ROOT / filename).read_text(encoding="utf-8-sig"))
            return ast.literal_eval(next(n.value for n in tree.body if isinstance(n, ast.Assign)
                                         and any(isinstance(t, ast.Name) and t.id == name for t in n.targets)))

        modules = items("setup_global.py", "modules")
        expected = {"relay_harness_overview.py", "relay_sessions.py", "relay_codex.py",
                    "relay_antigravity_quota.py", "relay_opencode_quota.py", "widget-icons.json", "widget.ps1"}
        self.assertTrue(expected <= set(modules))
        for name in expected:
            self.assertTrue((ROOT / name).is_file(), name)
        self.assertTrue(set(modules) <= set(items("installer/package.py", "FILES")))
        self.assertCountEqual(modules, items("installer/test-update.py", "MODS"))
        source = (ROOT / "installer/Update.cs").read_text(encoding="utf-8-sig")
        manifest = re.search(r"\bModules\s*=\s*\{([^}]*)\}", source)
        self.assertIsNotNone(manifest)
        self.assertCountEqual(modules, re.findall(r'"([^"]+)"', manifest.group(1)))


if __name__ == "__main__":
    unittest.main()
