"""Read-only Codex adapter for the Relay widget.

read_sessions() reads bounded tails for local lifecycle markers. It never
exports text, thread names or paths. read_quota() is separate, on demand and
uses only the official CLI rate-limit RPC, not credentials or a model turn.
This is a recent-activity hint, NOT an inventory of all running Codex threads:
older resumed threads, ephemeral clients and markers outside the tail can be absent.
The rollout format is private to Codex. See openai/codex, codex-rs/protocol/
src/protocol.rs (EventMsg) and codex-rs/rollout/src/recorder.rs.
"""
import datetime as dt
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import threading
import time


_DAYS = 3
_ENTRIES_PER_DAY = 128
_FILES = 12
_BYTES = 128 * 1024
_FINISHED_TAIL = 8192
_LINES = 512
_RUNNING_MS = 10 * 60 * 1000
_ID = r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}"
_FILE = re.compile(
    rf"rollout-[0-9]{{4}}-[0-9]{{2}}-[0-9]{{2}}T[0-9]{{2}}-[0-9]{{2}}-[0-9]{{2}}-"
    rf"({_ID})(?:_{_ID})?\.jsonl", re.ASCII | re.IGNORECASE)
# Filter the canonical top-level envelope in bytes before decoding anything.
# Some Codex builds insert an ordinal between timestamp and type.
_MARKER = re.compile(
    rb'^\s*\{\s*"timestamp"\s*:\s*"[0-9T.:+Z-]{19,40}"\s*,\s*'
    rb'(?:"ordinal"\s*:\s*[0-9]+\s*,\s*)?'
    rb'"type"\s*:\s*"event_msg"\s*,\s*"payload"\s*:\s*\{\s*"type"\s*:\s*'
    rb'"(task_started|turn_started|task_complete|turn_complete|turn_aborted|error)"')
_UNAVAILABLE = "codex_events_unavailable"
_PARTIAL = "codex_events_partial"


def _regular(info):
    # No junctions, cloud placeholders, other reparse points, or symlinks.
    return not (stat.S_ISLNK(info.st_mode) or
                getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def _directory(path):
    info = path.lstat()
    return _regular(info) and stat.S_ISDIR(info.st_mode)


def _candidates(home, today):
    if (not home.is_absolute() or ".." in home.parts
            or os.name == "nt" and not re.fullmatch("[A-Za-z]:", home.drive)):
        raise ValueError("invalid local directory")
    root = home / "sessions"
    if not _directory(home) or not _directory(root):
        raise ValueError("no local sessions")
    files, partial = [], False
    for offset in range(_DAYS):
        day = today - dt.timedelta(days=offset)
        year = root / f"{day.year:04}"
        month = year / f"{day.month:02}"
        folder = month / f"{day.day:02}"
        try:
            if not all(_directory(p) for p in (year, month, folder)):
                partial = True
                continue
            with os.scandir(folder) as entries:
                for i, entry in enumerate(entries):
                    if i >= _ENTRIES_PER_DAY:
                        partial = True
                        break
                    match = _FILE.fullmatch(entry.name)
                    if not match:
                        continue
                    try:
                        info = entry.stat(follow_symlinks=False)
                    except OSError:
                        partial = True
                        continue
                    if _regular(info) and stat.S_ISREG(info.st_mode):
                        files.append((info.st_mtime_ns, match[1].lower(), Path(entry.path)))
        except FileNotFoundError:
            continue  # No activity that day.
        except OSError:
            partial = True
    files.sort(reverse=True)
    return files[:_FILES], partial


def _tail(path, now_ms):
    # Validate again at open time. Never read to EOF on a growing rollout.
    before = path.lstat()
    if not _regular(before) or not stat.S_ISREG(before.st_mode):
        raise OSError("not a local file")
    with path.open("rb", buffering=0) as fp:
        info = os.fstat(fp.fileno())
        if not os.path.samestat(before, info):
            raise OSError("changed while opening")
        size = min(info.st_size, _BYTES)
        # Frequent polls need not reread long finished conversations. File
        # age is ONLY an I/O hint; never a source for status or updated time.
        cold = now_ms - info.st_mtime_ns // 1_000_000 > _RUNNING_MS
        probe = min(size, _FINISHED_TAIL) if cold else size
        offset = info.st_size - probe
        fp.seek(offset)
        data = fp.read(probe)
        if probe < size:
            tail = data.rsplit(b"\n", 2)
            marker = (_MARKER.match(tail[1], 0, 256)
                      if len(tail) == 3 and not tail[2] else None)
            if not marker or marker[1] not in (b"task_complete", b"turn_complete"):
                offset = info.st_size - size
                fp.seek(offset)
                data = fp.read(size - probe) + data
    if offset:
        data = data.partition(b"\n")[2]
    # Codex appends JSONL; wait for the closing newline before trusting a record.
    return data.rsplit(b"\n", _LINES + 1)[:-1][-_LINES:]


def _event(line, now_ms):
    marker = _MARKER.match(line, 0, 256)
    if not marker:
        return None
    record = json.loads(line)
    payload = record["payload"]
    kind = marker[1].decode("ascii")
    if (record["type"] != "event_msg" or not isinstance(payload, dict)
            or payload.get("type") != kind):
        raise ValueError("invalid event")
    when = dt.datetime.fromisoformat(record["timestamp"].replace("Z", "+00:00"))
    if when.tzinfo is None:
        raise ValueError("missing time zone")
    updated = round(when.timestamp() * 1000)
    if updated > now_ms + 60_000 or updated <= 0:
        raise ValueError("invalid event clock")
    turn = payload.get("turn_id")
    if turn is not None and (not isinstance(turn, str) or len(turn) > 128):
        raise ValueError("invalid turn")
    if kind in ("task_started", "turn_started"):
        state = "running"
    elif kind == "error":
        # An unpaired error does not prove the turn ended or needs approval.
        state = "unknown"
    elif payload.get("error") is not None or payload.get("reason") == "budget_limited":
        state = "failed"
    elif kind == "turn_aborted":
        state = "idle"  # user interruption/replacement isn't a successful completion
    else:
        state = "done"
    return updated, turn, state


def _latest(path, now_ms):
    latest, active = None, None
    for line in _tail(path, now_ms):
        event = _event(line, now_ms)
        if not event:
            continue
        updated, turn, state = event
        if latest and updated < latest[0]:
            continue  # A replayed older start must not resurrect a finished task.
        if state == "running":
            active = turn
        elif active and turn and active != turn:
            continue  # A late terminal marker for a superseded turn.
        elif state != "unknown":
            active = None
        latest = (updated, state)
    if not latest:
        return None
    updated, state = latest
    if state == "running" and now_ms - updated > _RUNNING_MS:
        state = "unknown"  # a crash may leave a start without a terminal event
    return updated, state


def read_events():
    """Return only UUIDs, states, Unix ms and a non-sensitive diagnostic."""
    try:
        now_ms = time.time_ns() // 1_000_000
        today = dt.datetime.fromtimestamp(now_ms / 1000).date()
        home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
        files, partial = _candidates(home, today)
    except (ValueError, RuntimeError, OSError):
        return {"sessions": [], "warning": _UNAVAILABLE}
    sessions = {}
    for _, sid, path in files:
        try:
            latest = _latest(path, now_ms)
        except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError, RecursionError):
            partial = True
            continue
        if latest is None:
            continue
        updated, state = latest
        prior = sessions.get(sid)
        if prior is None or updated > prior["updated"]:
            sessions[sid] = {"id": sid, "state": state, "updated": updated}
        elif updated == prior["updated"] and state != prior["state"]:
            # A revert can leave two rollouts for one thread. At equal clocks
            # we cannot determine which file is authoritative from mtime.
            prior["state"] = "unknown"
    rows = sorted(sessions.values(), key=lambda row: -row["updated"])
    warning = _UNAVAILABLE if files and not rows else _PARTIAL if partial else None
    return {"sessions": rows, "warning": warning}


def read_sessions():
    """The local overview never starts Codex or makes network calls."""
    return [dict(client="Codex", read_only=True, **row)
            for row in read_events()["sessions"]]


_MAX_FRAME = 256 * 1024
_MAX_BYTES = 2 * 1024 * 1024
_MAX_FRAMES = 128


def _codex_exe():
    # Never start a shell wrapper, a relative binary from a project, or a UNC
    # path. Probe fixed native npm layouts rather than globbing node_modules.
    windows = os.name == "nt"

    def local(p):
        return p.is_absolute() and (not windows or re.fullmatch("[A-Za-z]:", p.drive))

    if windows:
        appdata = Path(os.environ.get("APPDATA") or "")
        if local(appdata):
            npm = appdata / "npm" / "node_modules" / "@openai"
            layouts = (("x64", "x86_64"), ("arm64", "aarch64"))
            if os.environ.get("PROCESSOR_ARCHITECTURE", "").upper() == "ARM64":
                layouts = layouts[::-1]
            for base in (npm / "codex" / "node_modules" / "@openai", npm):
                for arch, target in layouts:
                    vendor = base / ("codex-win32-" + arch) / "vendor" / (target + "-pc-windows-msvc")
                    for subdir in ("bin", "codex"):
                        exe = vendor / subdir / "codex.exe"
                        if exe.is_file():
                            return exe
    name = "codex.exe" if windows else "codex"
    for item in os.get_exec_path()[:128]:
        directory = Path(item.strip('"'))
        if not local(directory):
            continue
        exe = directory / name
        if exe.is_file() and os.access(exe, os.X_OK):
            return exe
    return None


def _window_value(value, maximum):
    return value if type(value) is int and 0 < value <= maximum else None


def quota_windows(response):
    """Return only quotas for Codex itself, never an unrelated model/credit pool."""
    if not isinstance(response, dict):
        return []
    buckets = response.get("rateLimitsByLimitId")
    bucket = buckets.get("codex") if isinstance(buckets, dict) else None
    if not isinstance(bucket, dict) or not bucket:
        bucket = response.get("rateLimits")
    if not isinstance(bucket, dict) or bucket.get("limitId") not in (None, "codex"):
        return []
    result = []
    for key in ("primary", "secondary"):
        window = bucket.get(key)
        if not isinstance(window, dict):
            continue
        used = window.get("usedPercent")
        if type(used) not in (int, float) or not 0 <= used <= 100:
            continue
        # Unknown is not zero. Resets are Unix seconds, not JavaScript milliseconds.
        result.append({
            "remaining": 100 - used,
            "minutes": _window_value(window.get("windowDurationMins"), 2**31 - 1),
            "resets": _window_value(window.get("resetsAt"), 253402300799),
        })
    return result


def _failure(code):
    return {"quota": [], "warning": code}


def _exchange(stdin, stdout):
    def send(payload):
        stdin.write(json.dumps(payload).encode("ascii") + b"\n")
        stdin.flush()

    def replies():
        total = 0
        for _ in range(_MAX_FRAMES):
            line = stdout.readline(_MAX_FRAME + 1)
            total += len(line)
            if not line or len(line) > _MAX_FRAME or total > _MAX_BYTES:
                break
            item = json.loads(line)
            if isinstance(item, dict) and "method" not in item:
                yield item

    # A notification or an unrelated server request is not an RPC response.
    frames = replies()

    def receive(expected):
        for item in frames:
            if type(item.get("id")) is int and item["id"] == expected:
                if "error" not in item and isinstance(item.get("result"), dict):
                    return item["result"]
                break
        raise ValueError("Codex RPC unavailable")

    send({"id": 1, "method": "initialize", "params": {
        "clientInfo": {"name": "multitool_relay", "title": "MultiTool Relay", "version": "0.1.0"}
    }})
    receive(1)
    send({"method": "initialized"})
    send({"id": 2, "method": "account/rateLimits/read"})
    response = receive(2)
    quota = quota_windows(response)
    # The provider can explicitly block usage even with a positive window.
    # Never infer access, or a recovery time, from percentages.
    warning = None if quota else "codex_no_quota"
    if response.get("ordinaryUsageAllowed") is False:
        warning = "codex_restricted"
    return {"quota": quota, "warning": warning}


def read_quota(timeout=6.0):
    """One handshake + one read. A single deadline covers both, including I/O."""
    if type(timeout) not in (int, float) or not 0 < timeout <= 60:
        return _failure("codex_timeout")
    deadline = time.monotonic() + timeout
    try:
        exe = _codex_exe()
        if time.monotonic() >= deadline:
            return _failure("codex_timeout")
        if exe is None:
            return _failure("codex_missing")
        process = subprocess.Popen(
            [str(exe), "app-server"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, cwd=Path(__file__).resolve().parent,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), shell=False,
        )
    except (OSError, ValueError):
        return _failure("codex_unavailable")

    result = _failure("codex_unavailable")

    def run():
        nonlocal result
        try:
            with process.stdout, process.stdin:
                result = _exchange(process.stdin, process.stdout)
        except (OSError, ValueError, RecursionError):
            # Never pass RPC errors (which may contain account metadata) to the UI.
            pass

    worker = threading.Thread(target=run, name="relay-codex-quota", daemon=True)
    try:
        worker.start()
        worker.join(max(0, deadline - time.monotonic()))
        if worker.is_alive():
            return _failure("codex_timeout")
        return result
    finally:
        # EOF normally stops the server; only ever stop this private child,
        # never the user's running Desktop/CLI. No unbounded wait on a bad pipe.
        try:
            process.wait(timeout=max(0, min(0.5, deadline - time.monotonic())))
        except subprocess.TimeoutExpired:
            try:
                process.kill()
                process.wait(timeout=0.5)
            except (subprocess.TimeoutExpired, OSError):
                pass
            if worker.is_alive():
                worker.join(0.1)
