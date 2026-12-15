"""CLI capability is read-only and is not a quota or account probe."""
import os
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import relay_sessions as relay


class QuotaCapabilities(unittest.TestCase):
    def fake(self, codex, antigravity, desktop):
        return Mock(_load=Mock(side_effect=dict(
            relay_codex=SimpleNamespace(_codex_exe=codex),
            relay_antigravity_quota=SimpleNamespace(_launcher=antigravity),
            relay_antigravity=SimpleNamespace(_installations=desktop),
        ).__getitem__))

    @unittest.skipUnless(os.name == "nt", "Windows provider discovery")
    def test_present_has_no_auth_or_desktop_probe(self):
        adapter = self.fake(lambda: "PRIVATE", lambda: "PRIVATE", Mock())
        with patch.object(relay, "codex_desktop_installed") as desktop, \
                patch.object(relay.subprocess, "Popen", side_effect=AssertionError):
            caps = relay.quota_capabilities(adapter)["capabilities"]
        self.assertEqual(caps, [dict(client=client, cli="present", desktop=None)
                                for client in ("Codex", "Antigravity")])
        desktop.assert_not_called()
        self.assertEqual([arg.args[0] for arg in adapter._load.call_args_list],
                         ["relay_codex", "relay_antigravity_quota"])

    @unittest.skipUnless(os.name == "nt", "Windows provider discovery")
    def test_missing_desktop_is_independent(self):
        adapter = self.fake(lambda: None, lambda: None, lambda: set())
        with patch.object(relay, "codex_desktop_installed", return_value=True), \
                patch.object(relay.subprocess, "Popen", side_effect=AssertionError):
            caps = relay.quota_capabilities(adapter)["capabilities"]
        self.assertEqual(caps, [dict(client="Codex", cli="missing", desktop=True),
                                dict(client="Antigravity", cli="missing", desktop=False)])

    @unittest.skipUnless(os.name == "nt", "Windows provider discovery")
    def test_errors_do_not_become_absence_or_disclose_paths(self):
        private = Mock(side_effect=OSError("PRIVATE"))
        adapter = self.fake(private, lambda: None, private)
        self.assertEqual(relay.quota_capabilities(adapter)["capabilities"], [
            dict(client="Codex", cli="unknown", desktop=None),
            dict(client="Antigravity", cli="missing", desktop=None),
        ])


if __name__ == "__main__":
    unittest.main()
