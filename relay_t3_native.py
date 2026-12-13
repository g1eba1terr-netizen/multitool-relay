"""Read-only T3 v2 metadata for non-Relay-OpenCode threads.

A T3 provider instance is the thread's selection, not proof that a particular
model produced an answer. No transcript, title, account, tool or approval body
is read. The existing multitool-opencode path stays in relay_sessions.py.
"""
import re
import sqlite3

_PROVIDER = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.:-]{0,149}")
_MODEL = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.:+/-]{0,199}")
_NATIVE = re.compile(r"ses_[A-Za-z0-9_-]{1,120}")
_ANTIGRAVITY = re.compile(r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}")
_TERMINAL = {"completed": "done", "failed": "failed", "cancelled": "idle",
             "interrupted": "idle", "rolled_back": "idle"}

# Use the newest user-visible run by ordinal, not a thread's last edit or an
# arbitrary child task. No title, path or full JSON payload enters Python.
_THREADS = """
    select t.thread_id, t.provider_instance_id provider, t.updated_at,
           case when json_valid(t.payload_json)
                then json_extract(t.payload_json, '$.modelSelection.model') end model,
           case when json_valid(t.payload_json)
                then json_extract(t.payload_json, '$.modelSelection.instanceId') end chosen,
           r.run_id, r.provider_instance_id run_provider, r.status, r.completed_at,
           case when json_valid(r.payload_json)
                then json_extract(r.payload_json, '$.startedAt') end started_at,
           case when json_valid(r.payload_json)
                then json_extract(r.payload_json, '$.activeAttemptId') end attempt,
           p.provider_thread_id binding, p.status binding_state,
           p.provider_thread_id = r.provider_thread_id current_run,
           p.driver,
           case when p.driver in ('opencode','antigravity') and json_valid(p.payload_json)
                then json_extract(p.payload_json, '$.nativeThreadRef.nativeId') end native
    from {p}threads t
    join projection_projects x on x.project_id=t.project_id
        and x.archived_at is null and x.deleted_at is null and x.workspace_root<>''
    left join {p}runs r on r.thread_id=t.thread_id and r.ordinal=(
        select max(ordinal) from {p}runs where thread_id=t.thread_id)
    left join {p}provider_threads p on p.thread_id=t.thread_id
        and p.provider_thread_id=t.active_provider_thread_id
        and p.provider_instance_id=t.provider_instance_id
    where t.provider_instance_id<>'multitool-opencode'
      and t.archived_at is null and t.deleted_at is null
    order by t.updated_at desc
"""

# T3 v2 can leave run_attempts.provider_turn_id NULL. The exact projection
# link goes in the opposite direction: provider_turns.run_attempt_id.
_ACTIVE = """
    select a.status attempt_state, v.status turn_state, v.started_at, v.completed_at,
           v.ordinal, (select max(q.created_at) from {p}runtime_requests q
                       where q.thread_id=v.thread_id and q.provider_turn_id=v.provider_turn_id
                       and q.status='pending' and q.resolved_at is null) asked
    from {p}run_attempts a
    join {p}provider_turns v on v.thread_id=a.thread_id and v.run_attempt_id=a.attempt_id
        and v.provider_thread_id=a.provider_thread_id
    where a.thread_id=? and a.run_id=? and a.attempt_id=?
      and a.provider_thread_id=? and a.provider_instance_id=?
    order by v.ordinal desc limit 2
"""


def _state(db, sql, row, stamp):
    """Return state, start, end and last confirmed event time."""
    unknown = ("unknown", 0, 0, 0)
    if row["run_id"] is None:
        return unknown if row["binding_state"] == "active" else ("idle", 0, 0, 0)
    if row["run_provider"] != row["provider"]:
        return unknown
    status = row["status"]
    start, end = stamp(row["started_at"]), stamp(row["completed_at"])
    if status in _TERMINAL:
        if start and end and end < start:
            return unknown
        return _TERMINAL[status], start, end, end or start
    if (status not in ("running", "waiting") or row["completed_at"] is not None
            or not row["current_run"] or not row["attempt"] or row["binding_state"] != "active"):
        return unknown
    turns = db.execute(sql, (row["thread_id"], row["run_id"], row["attempt"],
                             row["binding"], row["provider"])).fetchall()
    if not turns or (len(turns) == 2 and turns[0]["ordinal"] == turns[1]["ordinal"]):
        return unknown
    turn = turns[0]
    start = start or stamp(turn["started_at"])
    if (not start or turn["completed_at"] is not None or turn["attempt_state"] != "running"
            or turn["turn_state"] != "running"):
        return unknown
    asked = stamp(turn["asked"])
    if asked and asked >= start:
        return "ask", start, 0, asked  # observation only; no request handle
    if status == "running" and turn["asked"] is None:
        return "running", start, 0, start
    return unknown


def _model(row):
    name = row["model"]
    if (row["chosen"] not in (None, row["provider"]) or not isinstance(name, str)
            or not _MODEL.fullmatch(name) or ".." in name or "//" in name or ":/" in name):
        return ""
    return name.rsplit("/", 1)[-1]


def t3_native_list(warnings=None, *, database=None, prefix=None, ident=None, epoch_ms=None):
    """Return (read-only rows, [], exact linked "ses_..." IDs or Antigravity UUIDs).

    Pass the existing Relay helpers to avoid a circular import when the adapter
    is run as a script. Defaults also support direct use by tests and tooling.
    """
    if any(x is None for x in (database, prefix, ident, epoch_ms)):
        import relay_sessions as relay
        database = database or relay.database
        prefix = relay.PREFIX if prefix is None else prefix
        ident = ident or relay.ident
        epoch_ms = epoch_ms or relay.epoch_ms
    if not isinstance(prefix, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,99}", prefix):
        raise ValueError("invalid projection prefix")
    warnings = [] if warnings is None else warnings
    active_sql = _ACTIVE.format(p=prefix)
    sessions, links = {}, {}
    try:
        db = database()
        try:
            db.execute("begin")
            for row in db.execute(_THREADS.format(p=prefix)):
                provider = row["provider"]
                if not isinstance(provider, str) or not _PROVIDER.fullmatch(provider):
                    warnings.append("T3:partial")
                    continue
                try:
                    sid = ident(row["thread_id"])
                except ValueError:
                    warnings.append("T3:partial")
                    continue
                if sid in sessions:
                    # A tie or inconsistent duplicate cannot prove activity.
                    sessions[sid].update(state="unknown", started=0, ended=0)
                    links.pop(sid, None)
                    warnings.append("T3:partial")
                    continue
                try:
                    state, start, end, event = _state(db, active_sql, row, epoch_ms)
                except sqlite3.Error:
                    # Older schemas can lack turn-level evidence. Keep the
                    # other sessions visible; never synthesize activity.
                    warnings.append("T3:partial")
                    state, start, end, event = "unknown", 0, 0, 0
                sessions[sid] = dict(client="T3", id=sid, provider=provider, model=_model(row),
                                     read_only=True, state=state, started=start, ended=end,
                                     updated=event or epoch_ms(row["updated_at"]))
                native = row["native"]
                if not isinstance(native, str):
                    continue
                if row["driver"] == "opencode" and _NATIVE.fullmatch(native):
                    links[sid] = native
                elif row["driver"] == "antigravity" and _ANTIGRAVITY.fullmatch(native):
                    links[sid] = native.lower()
        finally:
            db.close()
    except (OSError, sqlite3.Error):
        warnings.append("T3:native")
        return [], [], set()
    return list(sessions.values()), [], set(links.values())
