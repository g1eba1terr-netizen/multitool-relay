"""Read-only harness overview for the existing Relay widget.

Loads only shipped sibling modules. No session messages, paths, permission
payloads, account data, or process command lines cross this interface.
"""
import concurrent.futures
import importlib.util
import math
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
STATES = {"ask", "running", "done", "failed", "idle", "unknown", "interrupted"}
ID = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_:-]{0,149}")
GUID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", re.I)
IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+/@:-]{0,149}")


def _load(name):
    # -I omits the script directory. Resolve explicit shipped modules, never
    # PATH/current dir or arbitrary Python names from an incoming operation.
    if name not in {"relay_t3_native", "relay_antigravity", "relay_antigravity_activity",
                    "relay_codex", "relay_antigravity_quota", "relay_opencode_quota"}:
        raise ValueError("unrecognized harness adapter")
    spec = importlib.util.spec_from_file_location(name, ROOT / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
    except Exception:
        sys.modules.pop(name, None)
        raise
    return module


def read_t3(relay, warnings):
    native = _load("relay_t3_native")
    rows, _, linked = native.t3_native_list(
        warnings, database=relay.database, prefix=relay.PREFIX,
        ident=relay.ident, epoch_ms=relay.epoch_ms,
    )
    return rows, linked


def read_antigravity():
    return _load("relay_antigravity").read_status()


def read_antigravity_activity():
    """Use a separately verified lifecycle adapter, if the build ships it."""
    if not (ROOT / "relay_antigravity_activity.py").is_file():
        return []
    source = _load("relay_antigravity_activity")
    return source.read_sessions()



def read_codex_sessions():
    if not (ROOT / "relay_codex.py").is_file():
        return []
    return _load("relay_codex").read_sessions()


def read_codex_quota():
    return _load("relay_codex").read_quota()


def read_antigravity_quota():
    return _load("relay_antigravity_quota").read_quota()


def read_opencode_quota(get):
    return _load("relay_opencode_quota").read_quota(get=get)


def _safe_name(value):
    if (not isinstance(value, str) or not IDENTIFIER.fullmatch(value)
            or "://" in value or re.match(r"^[A-Za-z]:", value)):
        return ""
    return value

def _row(raw):
    if not isinstance(raw, dict):
        return None
    client = raw.get("client")
    sid = raw.get("id")
    if client not in ("OpenCode", "T3", "Antigravity", "Codex") or not isinstance(sid, str) or not ID.fullmatch(sid):
        return None
    stamp = raw.get("updated")
    state = raw.get("state")
    model, provider = raw.get("model"), raw.get("provider")
    return {
        "client": client,
        "id": sid,
        "model": _safe_name(model),
        "provider": _safe_name(provider),
        "state": state if isinstance(state, str) and state in STATES else "unknown",
        "updated": stamp if type(stamp) is int and 0 <= stamp < 253402300799000 else 0,
        "read_only": True,
    }


def _rows(raw):
    return raw if isinstance(raw, (list, tuple)) else []


def read_overview(relay):
    issues, warnings, combined, linked_oc, linked_agy, apps = set(), [], [], set(), set(), []
    try:
        existing = relay.kompik_list()
        combined.extend(_rows(existing.get("sessions")))
        issues.update(v for v in _rows(existing.get("issues")) if v in ("OpenCode", "T3"))
        if existing.get("warnings"):
            warnings.append("relay:partial")
    except Exception:
        issues.update(("OpenCode", "T3"))
    try:
        raw_t3, linked = read_t3(relay, warnings)
        combined.extend(_rows(raw_t3))
        linked_oc = {v for v in linked if isinstance(v, str) and v.startswith("ses_") and ID.fullmatch(v)}
        linked_agy = {v.lower() for v in linked if isinstance(v, str) and GUID.fullmatch(v)}
    except Exception:
        issues.add("T3")
    try:
        app = read_antigravity()
        if isinstance(app, dict) and app.get("installed") is True:
            running = app.get("running")
            apps.append(dict(client="Antigravity", id="antigravity:desktop", kind="app",
                             installed=True, running=running if type(running) is bool else None,
                             state="unknown", read_only=True))
    except Exception:
        issues.add("Antigravity")
    try:
        combined.extend(row for row in _rows(read_antigravity_activity())
                        if isinstance(row, dict) and row.get("client") == "Antigravity")
    except Exception:
        issues.add("Antigravity")
    try:
        combined.extend(row for row in _rows(read_codex_sessions())
                        if isinstance(row, dict) and row.get("client") == "Codex")
    except Exception:
        issues.add("Codex")
    rows = {}
    for candidate in combined:
        row = _row(candidate)
        if row is None:
            continue
        if row["client"] == "OpenCode" and row["id"] in linked_oc:
            continue
        if row["client"] == "Antigravity" and row["id"].lower() in linked_agy:
            continue
        if row["client"] == "Antigravity" and row["state"] in {"running", "ask"}:
            if not any(app["running"] is True for app in apps):
                row["state"] = "unknown"
        rows.setdefault((row["client"], row["id"]), row)
    priority = {"ask": 0, "running": 1}
    return dict(sessions=sorted(rows.values(), key=lambda r: (
                    priority.get(r["state"], 2), -r["updated"], r["client"], r["id"])),
                apps=apps, issues=sorted(issues), warnings=["partial"] if warnings else [])


def _quota_window(raw):
    if not isinstance(raw, dict):
        return None
    remaining = raw.get("remaining")
    if type(remaining) not in (int, float) or not 0 <= remaining <= 100 or not math.isfinite(remaining):
        return None
    minutes, resets = raw.get("minutes"), raw.get("resets")
    out = dict(remaining=remaining,
               minutes=minutes if type(minutes) is int and 1 <= minutes <= 525600 else None,
               resets=resets if type(resets) is int and 1 <= resets <= 253402300799 else None)
    label = raw.get("label")
    if isinstance(label, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 ._+/-]{0,69}", label):
        out["label"] = label
    return out


def _quota_provider(client, read):
    try:
        raw = read()
        if not isinstance(raw, dict):
            raise TypeError("invalid quota data")
        windows = []
        seen = set()
        for record in _rows(raw.get("quota"))[:32]:
            window = _quota_window(record)
            if window is None:
                continue
            key = (window.get("label", ""), window["minutes"], window["resets"])
            if key not in seen:
                seen.add(key)
                windows.append(window)
            if len(windows) >= 16:
                break
        warning = raw.get("warning")
        if isinstance(warning, str) and warning in {"codex_restricted", "antigravity_restricted"}:
            status = "restricted"
        elif windows:
            status = "available"
        elif isinstance(warning, str) and warning in {"codex_missing", "antigravity_cli_missing",
                                                       "antigravity_cli_old", "antigravity_not_configured",
                                                       "antigravity_cli_not_found", "no_linked_plan", "opencode_no_linked_plan"}:
            status = "not_configured"
        else:
            status = "unavailable"
        return dict(client=client, status=status, windows=windows)
    except Exception:
        return dict(client=client, status="unavailable", windows=[])


def read_quotas(relay=None):
    """Only invoke via the explicit quota page, never by the session poll."""
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        codex = pool.submit(_quota_provider, "Codex", read_codex_quota)
        antigravity = pool.submit(_quota_provider, "Antigravity", read_antigravity_quota)
        opencode = None
        if relay is not None and (ROOT / "relay_opencode_quota.py").is_file():
            opencode = pool.submit(_quota_provider, "OpenCode",
                                   lambda: read_opencode_quota(relay.api))
        return dict(providers=[codex.result(), antigravity.result(),
            opencode.result() if opencode else dict(client="OpenCode", status="unsupported", windows=[]),
            dict(client="T3", status="unsupported", windows=[])])
