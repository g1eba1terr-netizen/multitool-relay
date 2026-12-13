"""Read-only Windows presence indicator for Antigravity Desktop.

A matching process is NOT a session, agent state, signed-in account or quota.
Do not launch agy, open a profile, or use logs/command lines for this check.
"""
import ctypes as ct
from ctypes import wintypes as wt
from functools import lru_cache
import ntpath
import os
from pathlib import Path


_EXE = "Antigravity.exe"
_SNAPSHOT_PROCESSES = 0x2
_QUERY_LIMITED_INFORMATION = 0x1000
_NO_MORE_FILES = 18


def _installations():
    found = set()
    for key, folder in (("LOCALAPPDATA", "Programs"), ("ProgramFiles", ""),
                        ("ProgramW6432", ""), ("ProgramFiles(x86)", "")):
        root = os.environ.get(key)
        if not root or not ntpath.isabs(root) or root.startswith(("\\\\", "//")):
            continue
        path = Path(root) / folder / "Antigravity" / _EXE
        canonical = ntpath.normcase(ntpath.normpath(str(path)))
        if canonical not in found and path.is_file():
            found.add(canonical)
    return found


class _Entry(ct.Structure):
    # PROCESSENTRY32W; th32DefaultHeapID is pointer-sized.
    _fields_ = [
        ("dwSize", wt.DWORD), ("cntUsage", wt.DWORD), ("th32ProcessID", wt.DWORD),
        ("th32DefaultHeapID", ct.c_size_t), ("th32ModuleID", wt.DWORD),
        ("cntThreads", wt.DWORD), ("th32ParentProcessID", wt.DWORD),
        ("pcPriClassBase", wt.LONG), ("dwFlags", wt.DWORD),
        ("szExeFile", wt.WCHAR * wt.MAX_PATH),
    ]


@lru_cache(maxsize=1)
def _kernel():
    dll = ct.WinDLL("kernel32", use_last_error=True)
    for name, result, args in (
        ("CreateToolhelp32Snapshot", wt.HANDLE, [wt.DWORD, wt.DWORD]),
        ("Process32FirstW", wt.BOOL, [wt.HANDLE, ct.POINTER(_Entry)]),
        ("Process32NextW", wt.BOOL, [wt.HANDLE, ct.POINTER(_Entry)]),
        ("ProcessIdToSessionId", wt.BOOL, [wt.DWORD, ct.POINTER(wt.DWORD)]),
        ("OpenProcess", wt.HANDLE, [wt.DWORD, wt.BOOL, wt.DWORD]),
        ("QueryFullProcessImageNameW", wt.BOOL,
         [wt.HANDLE, wt.DWORD, wt.LPWSTR, ct.POINTER(wt.DWORD)]),
        ("CloseHandle", wt.BOOL, [wt.HANDLE]),
    ):
        func = getattr(dll, name)
        func.argtypes, func.restype = args, result
    return dll


def _matches(dll, pid, own_session, installations):
    session = wt.DWORD()
    if not dll.ProcessIdToSessionId(pid, ct.byref(session)):
        return None
    if session.value != own_session:
        return False
    handle = dll.OpenProcess(_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return None
    try:
        path = ct.create_unicode_buffer(32768)
        length = wt.DWORD(len(path))
        if not dll.QueryFullProcessImageNameW(handle, 0, path, ct.byref(length)):
            return None
        return ntpath.normcase(ntpath.normpath(path.value)) in installations
    finally:
        dll.CloseHandle(handle)


def _running(installations):
    dll = _kernel()
    session = wt.DWORD()
    if not dll.ProcessIdToSessionId(os.getpid(), ct.byref(session)):
        return None
    snapshot = dll.CreateToolhelp32Snapshot(_SNAPSHOT_PROCESSES, 0)
    if snapshot in (None, 0, ct.c_void_p(-1).value):
        return None
    try:
        entry = _Entry()
        entry.dwSize = ct.sizeof(entry)
        unknown = False
        more = dll.Process32FirstW(snapshot, ct.byref(entry))
        while more:
            # Check the image path only for the exact application name.
            if entry.szExeFile.casefold() == _EXE.casefold():
                match = _matches(dll, entry.th32ProcessID, session.value, installations)
                if match:
                    return True
                unknown |= match is None
            more = dll.Process32NextW(snapshot, ct.byref(entry))
        return None if unknown or ct.get_last_error() != _NO_MORE_FILES else False
    finally:
        dll.CloseHandle(snapshot)


def read_status():
    """Single app row or None. running=None means Windows did not confirm status."""
    if os.name != "nt":
        return None
    try:
        installations = _installations()
    except OSError:
        return None
    if not installations:
        return None
    try:
        running = _running(installations)
    except (OSError, AttributeError):
        running = None
    return {
        "client": "Antigravity", "id": "antigravity:desktop", "state": "unknown",
        "kind": "app", "installed": True, "running": running, "read_only": True,
    }
