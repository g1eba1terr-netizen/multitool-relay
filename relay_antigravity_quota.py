"""Read Antigravity CLI quotas on demand, independently of the desktop app.

Google documents 'agy usage --json' from 1.5.22:
https://antigravity.google/docs/cli/commands/usage/
Only the signed native Windows install is eligible. No shell shims, prompts,
profile inspection, direct backend requests, or interactive sign-in fallback.
"""
import ctypes
import json
import os
import re
import subprocess
import tempfile
import threading
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

_MIN_VERSION = (1, 5, 22)
_FAMILIES = {
    "gemini": "Gemini", "gemini models": "Gemini",
    "gemini 4 argon": "Gemini 4 Argon",
    "claude and gpt models": "Claude/GPT", "claude/gpt": "Claude/GPT",
    "claude and gpt": "Claude/GPT", "claude/gpt models": "Claude/GPT",
}
_WINDOWS = {"weekly": 10080, "5h": 300}
_BUCKETS = {
    "gemini-5h": ("Gemini", 300), "gemini-weekly": ("Gemini", 10080),
    "3p-5h": ("Claude/GPT", 300), "3p-weekly": ("Claude/GPT", 10080),
    "gemini-argon-wtu-weekly": ("Gemini 4 Argon", 10080),
}


def _reset_seconds(value):
    if not isinstance(value, str) or not 1 <= len(value) <= 64:
        return None
    try:
        stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if stamp.tzinfo is not None:
            seconds = int(stamp.timestamp())
            if 0 < seconds <= 253402300799:
                return seconds
    except (OSError, OverflowError, ValueError):
        pass
    return None


def _fraction(bucket):
    # The CLI may instead return a remaining *count*. Never treat that as a
    # fraction, infer a denominator, or turn a missing value into 0 or 100%.
    data = bucket.get("remaining", bucket)
    if not isinstance(data, dict):
        return None
    if "case" in data:
        return data.get("value") if data["case"] == "remainingFraction" else None
    return data.get("remaining_fraction", data.get("remainingFraction"))


def quota_windows(payload):
    """Only export known family labels, percentages and timings. No free text."""
    if not isinstance(payload, dict) or "error" in payload:
        return []
    if "command" in payload:
        cmd = payload["command"]
        if (payload.get("status") != "SUCCESS" or not isinstance(cmd, dict)
                or cmd.get("name") != "usage"):
            return []
        payload = cmd.get("data")
    if not isinstance(payload, dict) or payload.get("status", "SUCCESS") != "SUCCESS" or "error" in payload:
        return []
    groups = payload.get("groups")
    if not isinstance(groups, list):
        return []
    result = {}
    for group in groups:
        if not isinstance(group, dict) or group.get("disabled", False) is not False:
            continue
        name = group.get("name", group.get("displayName", group.get("display_name")))
        family = _FAMILIES.get(name.strip().lower()) if isinstance(name, str) else None
        if not isinstance(group.get("buckets"), list):
            continue
        for bucket in group["buckets"]:
            if not isinstance(bucket, dict) or bucket.get("disabled", False) is not False:
                continue
            f = _fraction(bucket)
            if type(f) not in (int, float) or not 0 <= f <= 1:
                continue
            key = bucket.get("id", bucket.get("bucketId", bucket.get("bucket_id")))
            known = _BUCKETS.get(key) if isinstance(key, str) else None
            period = bucket.get("window")
            minutes = _WINDOWS.get(period) if isinstance(period, str) else None
            label = family
            if known:
                label = family or known[0]
                if period is None:
                    minutes = known[1]
                if (label, minutes) != known:
                    continue
            if not label or not minutes:
                continue
            resets = _reset_seconds(bucket.get("reset_time", bucket.get("resetTime")))
            row = dict(label=label, remaining=round(f * 100, 6), minutes=minutes, resets=resets)
            # Do not pick a winner among conflicting readings for one allowance.
            identifier = (label, minutes)
            if result.setdefault(identifier, row) != row:
                result[identifier] = None
    return sorted((r for r in result.values() if r), key=lambda r: (r["label"] != "Gemini", r["label"], r["minutes"]))


def _launcher():
    # Official Windows installer: https://antigravity.google/cli/install.ps1
    # No search of PATH, project directories or a desktop app's internal tools.
    if os.name != "nt":
        return None
    root = Path(os.environ.get("LOCALAPPDATA", ""))
    if not root.is_absolute() or not re.fullmatch("[A-Za-z]:", root.drive):
        return None
    exe = root / "agy" / "bin" / "agy.exe"
    if exe.is_file() and exe.resolve(strict=True) == exe:
        return exe
    return None


def _run(command, cwd, env, deadline, limit):
    if time.monotonic() >= deadline:
        raise TimeoutError
    proc = subprocess.Popen(
        command, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        stdout=subprocess.PIPE, shell=False, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    output = []

    def drain():
        try:
            with proc.stdout:
                output.append(proc.stdout.read(limit + 1))
        except OSError:
            pass

    # communicate() would buffer arbitrary output, including diagnostics.
    reader = threading.Thread(target=drain, daemon=True)
    try:
        reader.start()
        reader.join(max(0, deadline - time.monotonic()))
        if reader.is_alive():
            raise TimeoutError
        if not output or len(output[0]) > limit:
            raise ValueError("invalid output size")
        if proc.wait(timeout=max(0, deadline - time.monotonic())) != 0:
            raise ValueError("command failed")
        return output[0]
    finally:
        if proc.poll() is None:
            try:
                proc.kill()
                proc.wait(timeout=0.3)
            except (OSError, subprocess.TimeoutExpired):
                pass


def _google_signed(exe, handle):
    """Verify Authenticode offline, and check the signer from that same chain."""
    from ctypes import wintypes as wt
    from uuid import UUID

    class File(ctypes.Structure):
        _fields_ = [("size", wt.DWORD), ("path", wt.LPCWSTR), ("file", wt.HANDLE),
                    ("subject", wt.LPVOID)]

    class Trust(ctypes.Structure):
        _fields_ = [
            ("size", wt.DWORD), ("policy", wt.LPVOID), ("sip", wt.LPVOID),
            ("ui", wt.DWORD), ("revocation", wt.DWORD), ("union", wt.DWORD),
            ("file", ctypes.POINTER(File)), ("action", wt.DWORD), ("state", wt.HANDLE),
            ("url", wt.LPWSTR), ("flags", wt.DWORD), ("context", wt.DWORD),
            ("signature", wt.LPVOID),
        ]

    class ProviderCert(ctypes.Structure):
        # Only the first two fields of the Windows-owned CRYPT_PROVIDER_CERT.
        _fields_ = [("size", wt.DWORD), ("cert", wt.LPVOID)]

    trust = ctypes.WinDLL("wintrust")
    crypt = ctypes.WinDLL("crypt32")
    trust.WinVerifyTrust.argtypes = [wt.HWND, wt.LPVOID, ctypes.POINTER(Trust)]
    trust.WinVerifyTrust.restype = wt.LONG
    provider = trust.WTHelperProvDataFromStateData
    provider.argtypes, provider.restype = [wt.HANDLE], wt.LPVOID
    signer = trust.WTHelperGetProvSignerFromChain
    signer.argtypes, signer.restype = [wt.LPVOID, wt.DWORD, wt.BOOL, wt.DWORD], wt.LPVOID
    certificate = trust.WTHelperGetProvCertFromChain
    certificate.argtypes, certificate.restype = [wt.LPVOID, wt.DWORD], ctypes.POINTER(ProviderCert)
    name = crypt.CertGetNameStringW
    name.argtypes = [wt.LPVOID, wt.DWORD, wt.DWORD, wt.LPVOID, wt.LPWSTR, wt.DWORD]
    name.restype = wt.DWORD

    # WINTRUST_ACTION_GENERIC_VERIFY_V2; WTD_UI_NONE, WTD_CHOICE_FILE,
    # WTD_STATEACTION_VERIFY, WTD_CACHE_ONLY_URL_RETRIEVAL (no network lookup).
    guid = ctypes.create_string_buffer(UUID("00aac56b-cd44-11d0-8cc2-00c04fc295ee").bytes_le)
    info = File(ctypes.sizeof(File), str(exe), handle, None)
    check = Trust(size=ctypes.sizeof(Trust), ui=2, union=1, file=ctypes.pointer(info),
                  action=1, flags=0x1000)
    try:
        if trust.WinVerifyTrust(-1, guid, ctypes.byref(check)) != 0 or not check.state:
            return False
        data = provider(check.state)
        publisher = signer(data, 0, False, 0) if data else None
        leaf = certificate(publisher, 0) if publisher else None
        if not leaf or not leaf.contents.cert:
            return False
        cn = ctypes.create_unicode_buffer(256)
        # CERT_NAME_ATTR_TYPE, common name (2.5.4.3).
        return name(leaf.contents.cert, 3, 0, b"2.5.4.3", cn, len(cn)) > 1 and cn.value == "Google LLC"
    finally:
        if check.state:
            check.action = 2  # WTD_STATEACTION_CLOSE
            trust.WinVerifyTrust(-1, guid, ctypes.byref(check))


@contextmanager
def _verified_launcher(exe):
    """Keep the binary read-locked from signature verification through usage."""
    from ctypes import wintypes as wt
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.argtypes = [wt.LPCWSTR, wt.DWORD, wt.DWORD, wt.LPVOID, wt.DWORD, wt.DWORD, wt.HANDLE]
    kernel.CreateFileW.restype = wt.HANDLE
    kernel.CloseHandle.argtypes = [wt.HANDLE]
    # GENERIC_READ, FILE_SHARE_READ only, OPEN_EXISTING
    handle = kernel.CreateFileW(str(exe), 0x80000000, 1, None, 3, 0, None)
    if handle == wt.HANDLE(-1).value:
        raise OSError("cannot pin executable")
    try:
        if not _google_signed(exe, handle):
            raise ValueError("publisher not verified")
        yield
    finally:
        kernel.CloseHandle(handle)


def _failure(code):
    return {"quota": [], "warning": "antigravity_" + code}


def read_quota(timeout=25.0):
    """A single deadline covers verification, the version gate and the report."""
    if type(timeout) not in (float, int) or not 0 < timeout <= 60:
        return _failure("timeout")
    deadline = time.monotonic() + timeout
    try:
        exe = _launcher()
        if exe is None:
            return _failure("cli_missing")
        with tempfile.TemporaryDirectory(prefix="relay-agy-") as cwd:
            # Only the CLI's own current sign-in. Do not forward API keys,
            # explicit credential overrides or commands for launching browsers.
            env = {key: os.environ[key] for key in (
                "USERPROFILE", "APPDATA", "LOCALAPPDATA", "HOMEDRIVE", "HOMEPATH",
                "SYSTEMROOT", "WINDIR", "SYSTEMDRIVE", "PROGRAMDATA", "PROCESSOR_ARCHITECTURE",
            ) if key in os.environ}
            env.update(TEMP=cwd, TMP=cwd, PATH=cwd, BROWSER=str(Path(cwd) / "no-browser.exe"),
                       AGY_CLI_DISABLE_AUTO_UPDATE="true")
            with _verified_launcher(exe):
                version = _run([str(exe), "--version"], cwd, env, deadline, 4096).strip()
                if not re.fullmatch(rb"[0-9]{1,6}\.[0-9]{1,6}\.[0-9]{1,6}", version):
                    return _failure("cli_old")
                if tuple(map(int, version.split(b"."))) < _MIN_VERSION:
                    return _failure("cli_old")
                raw = _run([str(exe), "usage", "--json"], cwd, env, deadline, 1024 * 1024)
        quota = quota_windows(json.loads(raw))
        return {"quota": quota, "warning": None} if quota else _failure("no_quota")
    except (TimeoutError, subprocess.TimeoutExpired):
        return _failure("timeout")
    except (OSError, ValueError, RecursionError):
        # Never expose CLI diagnostics, account identifiers, or sign-in URLs.
        return _failure("unavailable")
