"""Contract tests for Antigravity app presence, never session discovery."""
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import relay_antigravity as ag


EXE = r"C:\Users\PRIVATE\AppData\Local\Programs\Antigravity\Antigravity.exe"
KNOWN = {ag.ntpath.normcase(EXE)}


def _dll(entries):
    dll = Mock()
    rows = iter(entries)

    def take(snapshot, output):
        try:
            pid, name = next(rows)
        except StopIteration:
            return False
        output._obj.th32ProcessID = pid
        output._obj.szExeFile = name
        return True

    def session(pid, output):
        output._obj.value = 9 if pid == 777 else 1
        return True

    def query(handle, flags, path, size):
        path.value = EXE.upper() if handle == 103 else r"D:\Other\Antigravity.exe"
        return True

    dll.ProcessIdToSessionId.side_effect = session
    dll.CreateToolhelp32Snapshot.return_value = 42
    dll.Process32FirstW.side_effect = dll.Process32NextW.side_effect = take
    dll.OpenProcess.side_effect = lambda rights, inherit, pid: None if pid == 1 else pid + 100
    dll.QueryFullProcessImageNameW.side_effect = query
    return dll


def _read(dll, error=ag._NO_MORE_FILES):
    with patch.object(ag, "os", SimpleNamespace(name="nt", getpid=lambda: 99)), \
            patch.object(ag, "_kernel", return_value=dll), \
            patch.object(ag, "_installations", return_value=KNOWN), \
            patch.object(ag.ct, "get_last_error", create=True, return_value=error):
        return ag.read_status()


class AntigravityTests(unittest.TestCase):
    def test_not_installed_does_not_scan(self):
        with patch.object(ag, "os", SimpleNamespace(name="nt")), \
                patch.object(ag, "_installations", return_value=set()), \
                patch.object(ag, "_kernel") as kernel:
            self.assertIsNone(ag.read_status())
            kernel.assert_not_called()

    def test_non_windows_does_not_scan(self):
        with patch.object(ag, "os", SimpleNamespace(name="posix")), \
                patch.object(ag, "_installations") as installations:
            self.assertIsNone(ag.read_status())
            installations.assert_not_called()

    def test_detection_only_probes_standard_desktop_executables(self):
        env = {"LOCALAPPDATA": r"C:\Users\PRIVATE\AppData\Local",
               "ProgramFiles": r"\\host\untrusted", "ProgramW6432": "relative"}
        with patch.object(ag, "os", SimpleNamespace(environ=env)), \
                patch.object(ag.Path, "is_file", return_value=True) as exists:
            self.assertEqual(ag._installations(), KNOWN)
            exists.assert_called_once()

    def test_desktop_running_never_implies_agent_activity(self):
        dll = _dll([(3, "ANTIGRAVITY.EXE"), (4, "Antigravity.exe")])
        self.assertEqual(_read(dll), {
            "client": "Antigravity", "id": "antigravity:desktop", "state": "unknown",
            "kind": "app", "installed": True, "running": True, "read_only": True,
        })
        dll.OpenProcess.assert_called_once_with(ag._QUERY_LIMITED_INFORMATION, False, 3)
        self.assertEqual([c.args[0] for c in dll.CloseHandle.call_args_list], [103, 42])

    def test_other_users_ide_cli_and_helpers_not_counted(self):
        dll = _dll([(777, "Antigravity.exe"), (5, "Antigravity IDE.exe"),
                    (6, "agy.exe"), (7, "AntigravityHelper.exe")])
        self.assertIs(_read(dll)["running"], False)
        dll.OpenProcess.assert_not_called()
        dll.CloseHandle.assert_called_once_with(42)

    def test_same_name_other_location_not_counted(self):
        dll = _dll([(2, "Antigravity.exe")])
        row = _read(dll)
        self.assertIs(row["running"], False)
        self.assertEqual(row["state"], "unknown")
        self.assertEqual([c.args[0] for c in dll.CloseHandle.call_args_list], [102, 42])

    def test_access_denied_or_incomplete_scan_is_unknown_not_closed(self):
        self.assertIsNone(_read(_dll([(1, "Antigravity.exe")]))["running"])
        self.assertIsNone(_read(_dll([]), error=5)["running"])
        dll = _dll([])
        dll.CreateToolhelp32Snapshot.return_value = ag.ct.c_void_p(-1).value
        self.assertIsNone(_read(dll)["running"])
        dll.CloseHandle.assert_not_called()

    def test_second_process_can_confirm_presence(self):
        dll = _dll([(1, "Antigravity.exe"), (3, "Antigravity.exe")])
        self.assertIs(_read(dll)["running"], True)

    def test_windows_error_releases_both_handles_and_leaks_no_metadata(self):
        dll = _dll([(3, "Antigravity.exe")])
        dll.QueryFullProcessImageNameW.side_effect = OSError("PRIVATE")
        row = _read(dll)
        self.assertIsNone(row["running"])
        self.assertNotIn("PRIVATE", str(row))
        self.assertEqual([c.args[0] for c in dll.CloseHandle.call_args_list], [103, 42])


if __name__ == "__main__":
    unittest.main()
