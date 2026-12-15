"""Relay's Windows widget adapter. One request via stdin, one JSON result via stdout.

Read the T3 projection and query the OpenCode CLI. A decision on a still-pending
OpenCode or T3 permission decision is the only write. Context and token statistics are read-only.
"""
import concurrent.futures
import datetime
import json
import os
import re
import sqlite3
import subprocess
import sys
import time
import uuid
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parent
T3 = Path(os.environ.get("T3CODE_HOME", Path.home() / ".t3"))
PROVIDER = "multitool-local"
PREFIX = "orchestration_v2_projection_"
CLIENTS = ("T3", "OpenCode")
DEADLINE = None


class StaleRequest(ValueError):
    """The permission is no longer the request that the user reviewed."""


def _local_path(path):
    # Never search the current directory, arbitrary PATH entries or UNC shares.
    return (path.is_absolute() and ".." not in path.parts
            and (os.name != "nt" or re.fullmatch(r"[a-zA-Z]:", path.drive)))


def executable():
    def version(p):
        match = re.fullmatch(r"(?:opencode-)?v?(2)\.(\d{1,6})\.(\d{1,6})(?:[-+][\w.-]+)?", p.parent.name, re.I)
        return tuple(map(int, match.groups())) if match else ()

    # Prefer updated Desktop binaries, then a managed CLI. A clean Desktop install
    # also has a bundled CLI even before its first update creates a Roaming copy.
    folders = []
    if os.environ.get("APPDATA"):
        folders.append((Path(os.environ["APPDATA"]) / "ai.opencode.desktop/cli", "*/opencode-cli.exe"))
    folders.append((ROOT / "tools", "opencode-*/opencode.exe"))
    for base, pattern in folders:
        if not _local_path(base):
            continue
        for p in sorted(base.glob(pattern), key=version, reverse=True):
            if version(p) >= (2, 0, 18) and p.is_file() and not p.is_symlink():
                return p

    if os.environ.get("LOCALAPPDATA"):
        bundled = Path(os.environ["LOCALAPPDATA"]) / "Programs/ai.opencode.desktop/resources/opencode-cli.exe"
        if _local_path(bundled) and bundled.is_file() and not bundled.is_symlink():
            return bundled

    # Optional explicit path validated at installation. Never run an arbitrary
    # executable, script or shell command from a malformed override.
    try:
        settings = json.loads((ROOT / "runtime.json").read_text(encoding="utf-8-sig"))
        custom = settings.get("opencode_binary") if isinstance(settings, dict) else None
        if isinstance(custom, str) and custom:
            p = Path(custom)
            if (_local_path(p) and p.name.lower() in {"opencode-cli.exe", "opencode.exe", "opencode2.exe"}
                    and p.is_file() and not p.is_symlink()):
                return p
    except (OSError, ValueError):
        pass
    raise FileNotFoundError("OpenCode CLI unavailable")


def command(args):
    # Leave time for WPF to receive a partial result before its 45-second limit.
    remaining = 18 if DEADLINE is None else min(18, DEADLINE - time.monotonic())
    if remaining < 0.5:
        raise TimeoutError()
    out = subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True, timeout=remaining,
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), check=True)
    data = json.loads(out.stdout.decode("utf-8-sig").strip() or "{}")
    if isinstance(data, dict) and data.get("error"):
        raise RuntimeError("command failed")
    return data


def api(path, body=None):
    args = [str(executable()), "api", "GET" if body is None else "POST", "/api/" + path]
    if body is not None:
        args += ["--data", json.dumps(body, ensure_ascii=False)]
    result = command(args)
    if "data" not in result and not path.endswith("/reply"):
        raise RuntimeError("missing API response")
    return result.get("data")


def ident(s):
    # T3 migration IDs can include a namespace before a colon.
    if not isinstance(s, str) or not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_:-]{0,149}", s):
        raise ValueError("invalid id")
    return s


def database():
    uri = (T3 / "userdata/statev2.sqlite").resolve().as_uri()
    db = sqlite3.connect(uri + "?mode=ro", uri=True, timeout=1)
    db.row_factory = sqlite3.Row
    db.execute("pragma query_only=on")
    db.execute("pragma trusted_schema=off")
    return db


def epoch_ms(value):
    """Use 0 for missing timestamps. Never start a clock from the thread's creation time."""
    if type(value) in (int, float) and 0 < value < 253402300799000:
        return int(value)
    if isinstance(value, str):
        try:
            date = datetime.datetime.fromisoformat(value)
            if date.tzinfo is not None:
                return epoch_ms(date.timestamp() * 1000)
        except (ValueError, OverflowError, OSError):
            pass
    return 0


def checkpoint_stats(db, row):
    # Only count the exact checkpoint for this run. Missing snapshots are
    # unknown, not zero. Older T3 versions may have no checkpoint table.
    if row["state"] != "completed" or not row["checkpoint"]:
        return {}
    record = db.execute(
        f"select payload_json from {PREFIX}checkpoints "
        "where checkpoint_id=? and run_id=? and thread_id=? and status='ready'",
        (row["checkpoint"], row["run_id"], row["thread_id"]),
    ).fetchone()
    if not record:
        return {}
    files = json.loads(record[0]).get("files")
    if not isinstance(files, list):
        return {}
    result = {"files": len(files)}
    for key in ("additions", "deletions"):
        if all(isinstance(f, dict) and type(f.get(key)) is int and f[key] >= 0 for f in files):
            result[key] = sum(f[key] for f in files)
    return result


def t3_request(db, sid):
    # Link the pending record to its matching approval card, never by title or time.
    try:
        row=db.execute(f"""select p.payload_json, i.payload_json, p.runtime_request_id
            from {PREFIX}runtime_requests p join {PREFIX}turn_items i
            on i.thread_id=p.thread_id and json_extract(i.payload_json,'$.requestId')=p.runtime_request_id
            where p.thread_id=? and p.status='pending' and p.resolved_at is null
            order by p.created_at desc limit 1""",(sid,)).fetchone()
        if not row:
            return None
        p,item=json.loads(row[0]),json.loads(row[1])
        options={o["decision"] for o in item["options"]}
        if (p["id"]!=row[2] or p["responseCapability"]["type"]!="live" or
            item["type"]!="approval_request" or item["status"]!="waiting" or
            not {"accept","decline"}<=options or not item.get("prompt")):
            return None
        extra={}
        for option in item["options"]:
            if option["decision"]=="accept" and option.get("warning"):
                extra["Warning"]=option["warning"]
        if p["kind"]=="file-change":
            changes=db.execute(f"""select payload_json from {PREFIX}turn_items
                where thread_id=? and json_extract(payload_json,'$.runId')=?
                and json_extract(payload_json,'$.type')='file_change'
                and json_extract(payload_json,'$.ordinal')<? order by rowid desc limit 1""",
                (sid,item["runId"],item["ordinal"])).fetchone()
            if changes:
                change=json.loads(changes[0])
                if change.get("fileName")==item["prompt"]:
                    for key in ("diffStr","oldStr","newStr"):
                        if change.get(key):extra[key]=change[key]
        for key in ("command","cwd","detail","description","diff","input","resources"):
            if item.get(key):extra[key]=item[key]
        return dict(id=p["id"],sessionID=sid,resources=[item["prompt"]],action=p["kind"],metadata=extra)
    except (sqlite3.Error,TypeError,KeyError,ValueError):
        return None


# Windows PowerShell provides ClientWebSocket without optional Python libraries.
# Only the fixed program is on the command line. The temporary credential goes via stdin.
_WS = r"""
$ErrorActionPreference='Stop'
$data=[Console]::ReadLine() | ConvertFrom-Json
$socket=New-Object System.Net.WebSockets.ClientWebSocket
$cancel=New-Object System.Threading.CancellationTokenSource
$cancel.CancelAfter(8000)
try {
    $socket.Options.Proxy=$null
    $socket.Options.SetRequestHeader('Authorization',('Bearer '+$data.token))
    $socket.ConnectAsync([Uri]$data.url,$cancel.Token).GetAwaiter().GetResult() | Out-Null
    $raw=[Text.Encoding]::UTF8.GetBytes($data.packet)
    $socket.SendAsync([ArraySegment[byte]]::new($raw),'Text',$true,$cancel.Token).GetAwaiter().GetResult() | Out-Null
    $buffer=New-Object byte[] 65536
    while($socket.State -eq 'Open'){
        $message=New-Object IO.MemoryStream
        do {
            $part=$socket.ReceiveAsync([ArraySegment[byte]]::new($buffer),$cancel.Token).GetAwaiter().GetResult()
            if($part.MessageType -eq 'Close' -or $message.Length -gt 1048576){throw 'Interrupted'}
            $message.Write($buffer,0,$part.Count)
        } while(!$part.EndOfMessage)
        $reply=[Text.Encoding]::UTF8.GetString($message.ToArray()) | ConvertFrom-Json
        if($reply._tag -eq 'Exit' -and $reply.requestId -eq '1'){
            if($reply.exit._tag -ne 'Success'){throw 'Request refused'}
            Write-Output 'OK'
            break
        }
    }
} finally { $socket.Dispose(); $cancel.Dispose() }
"""


def t3_decide(sid,expected,decision):
    import uuid
    def current():
        db=database()
        try:
            return t3_request(db,sid)
        finally:
            db.close()
    if not expected or expected!=current():
        raise StaleRequest()
    state=json.loads((T3/'userdata/server-runtime.json').read_bytes())
    port=state["port"]
    if not isinstance(port,int) or state["origin"]!=f"http://127.0.0.1:{port}":
        raise ValueError("Nonlocal server")
    app=Path(os.environ["LOCALAPPDATA"])/"Programs/t3code"
    def auth(*args):
        return subprocess.run([app/"T3 Code (Beta).exe",app/"resources/server.asar/apps/server/dist/bin.mjs",
            "auth","session",*args],env=dict(os.environ,ELECTRON_RUN_AS_NODE="1",T3CODE_DESKTOP_CLI_LAUNCHER="1",T3CODE_HOME=str(T3)),
            stdin=subprocess.DEVNULL,capture_output=True,check=True,timeout=12,creationflags=subprocess.CREATE_NO_WINDOW).stdout
    issued=json.loads(auth("issue","--json","--ttl","1m","--scope","orchestration:read","--scope","orchestration:operate","--label","MultiTool Relay"))
    try:
        if expected!=current():
            raise StaleRequest()
        payload=dict(type="runtime-request.respond",threadId=sid,requestId=expected["id"],
                     commandId=str(uuid.uuid4()),decision={"once":"accept","reject":"decline"}[decision])
        packet=dict(_tag="Request",id="1",tag="orchestration.dispatchCommand",payload=payload,headers=[])
        data=dict(token=issued["token"],url=f"ws://127.0.0.1:{port}/ws?orchestrationProtocol=2",packet=json.dumps(packet))
        shell=Path(os.environ["SystemRoot"])/"System32/WindowsPowerShell/v1.0/powershell.exe"
        result=subprocess.run([shell,"-NoProfile","-NonInteractive","-Command",_WS],input=(json.dumps(data)+"\n").encode(),
            capture_output=True,check=True,timeout=13,creationflags=subprocess.CREATE_NO_WINDOW)
        if result.stdout.strip()!=b"OK":
            raise RuntimeError("No confirmation")
        return dict(done=True)
    finally:
        try:
            auth("revoke",issued["sessionId"])
        except (OSError,subprocess.SubprocessError):
            pass  # The server also expires the one-minute grant.



def _kompik_model_id(value):
    # A provider-qualified model may contain a slash (e.g. vendor/name).
    # Do not forward arbitrary JSON objects, paths or URIs to the widget.
    if (isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.:+/-]{0,199}", value)
            and ".." not in value and "//" not in value and ":/" not in value):
        return value
    return ""


def _kompik_provider_id(value):
    return isinstance(value, str) and bool(re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.:-]{0,149}", value))


def _kompik_t3_list(warnings):
    """T3 Relay projection for Compic: query no chat text or permission content."""
    db = database()
    try:
        db.execute("begin")
        sessions, linked = [], set()
        # Keep visibility and activity rules aligned with t3_list. Do not fetch
        # payloads or join messages, files or checkpoints just to discard them.
        for row in db.execute(f"""
            select t.thread_id, t.provider_instance_id, t.updated_at,
                   case when json_valid(t.payload_json)
                       then json_extract(t.payload_json, '$.modelSelection.model') end model,
                   r.status state, r.completed_at,
                   case when json_valid(r.payload_json)
                       then json_extract(r.payload_json, '$.startedAt') end started,
                   p.kind pending, p.created_at asked_at
            from {PREFIX}threads t
            join projection_projects x on t.project_id=x.project_id
                and x.archived_at is null and x.deleted_at is null and x.workspace_root<>''
            left join {PREFIX}runs r on r.run_id=(
                select run_id from {PREFIX}runs where thread_id=t.thread_id order by ordinal desc limit 1)
            left join {PREFIX}runtime_requests p on p.rowid=(
                select rowid from {PREFIX}runtime_requests where thread_id=t.thread_id
                and resolved_at is null and status not in ('resolved','cancelled','expired','failed')
                order by created_at desc limit 1)
            where t.provider_instance_id='multitool-opencode'
              and t.deleted_at is null and t.archived_at is null order by t.updated_at desc"""):
            try:
                sid = ident(row["thread_id"])
            except ValueError:
                warnings.append("T3:partial")
                continue
            state = row["state"]
            running = state in ("running", "started", "queued", "active", "in_progress", "pending", "starting")
            updated = max(epoch_ms(row["asked_at"]), epoch_ms(row["completed_at"]),
                          epoch_ms(row["started"])) or epoch_ms(row["updated_at"])
            name = _kompik_model_id(row["model"])
            sessions.append(dict(client="T3", id=sid, provider=row["provider_instance_id"],
                                 model=name.rsplit("/", 1)[-1],
                                 updated=updated, state="ask" if row["pending"] else "running" if running else
                                 "failed" if state=="failed" else "done" if state=="completed" else "idle"))
        for (native,) in db.execute(f"""
            select case when json_valid(payload_json)
                then json_extract(payload_json, '$.nativeThreadRef.nativeId') end
            from {PREFIX}provider_threads where provider_instance_id='multitool-opencode'"""):
            if native:
                try:
                    linked.add(ident(native))
                except ValueError:
                    warnings.append("T3:partial")
        return sessions, [], linked
    finally:
        db.close()


def t3_list(warnings=None, *, metadata_only=False):
    warnings = warnings if warnings is not None else []
    if metadata_only:
        return _kompik_t3_list(warnings)
    db = database()
    try:
        db.execute("begin")
        projects = {r[0]: r[1] for r in db.execute(
            "select project_id,workspace_root from projection_projects "
            "where archived_at is null and deleted_at is null order by updated_at desc") if r[1]}
        has_checkpoints = db.execute(
            "select 1 from sqlite_master where type='table' and name=?", (PREFIX+"checkpoints",)
        ).fetchone()
        sessions = []
        # Each indexed subquery picks one row per thread. In particular, never
        # show the previous turn's answer as the current turn's live preview.
        for row in db.execute(f"""
            select t.thread_id, t.title, t.project_id, t.updated_at, t.payload_json, t.runtime_mode,
                   r.run_id, r.status state, r.completed_at,
                   json_extract(r.payload_json,'$.startedAt') started,
                   json_extract(r.payload_json,'$.checkpointId') checkpoint,
                   json_extract(r.payload_json,'$.modelSelection') turn_model,
                   p.kind pending, p.created_at asked_at,
                   substr(coalesce(m.search_text,json_extract(m.payload_json,'$.text')),1,200) preview
            from {PREFIX}threads t
            left join {PREFIX}runs r on r.run_id=(
                select run_id from {PREFIX}runs where thread_id=t.thread_id order by ordinal desc limit 1)
            left join {PREFIX}runtime_requests p on p.rowid=(
                select rowid from {PREFIX}runtime_requests where thread_id=t.thread_id
                and resolved_at is null and status not in ('resolved','cancelled','expired','failed')
                order by created_at desc limit 1)
            left join {PREFIX}messages m on m.message_id=(
                select message_id from {PREFIX}messages where thread_id=t.thread_id
                and run_id=r.run_id and role='assistant' order by created_at desc, rowid desc limit 1)
            where t.provider_instance_id='multitool-opencode'
              and t.deleted_at is null and t.archived_at is null order by t.updated_at desc"""):
            if row["project_id"] not in projects:
                continue
            try:
                data = json.loads(row["payload_json"])
                path = data.get("worktreePath") or projects[row["project_id"]]
                choice = json.loads(row["turn_model"] or "null") or data.get("modelSelection") or {}
                model = (choice.get("model") or "").split("/")[-1]
                variant = next((o.get("value") for o in choice.get("options") or []
                                if isinstance(o, dict) and o.get("id") == "variant"), "")
                sid = ident(row["thread_id"])
                started = epoch_ms(row["started"])
                ended = epoch_ms(row["completed_at"])
                # A view, rename or pin should not turn a previously read result
                # into a new one. Prefer actual execution and request times.
                updated = max(epoch_ms(row["asked_at"]), ended, started) or epoch_ms(row["updated_at"])
                viewed = epoch_ms(data.get("lastVisitedAt"))
            except (ValueError, TypeError, AttributeError, OverflowError):
                warnings.append("T3:partial")
                continue
            diff = {}
            if has_checkpoints:
                try:
                    diff = checkpoint_stats(db, row)
                except (sqlite3.Error, ValueError, TypeError, AttributeError):
                    warnings.append("T3:partial")
            state = row["state"]
            running = state in ("running", "started", "queued", "active", "in_progress", "pending", "starting")
            sessions.append(dict(client="T3", id=sid, title=row["title"] or "", path=path,
                model=model, mode=row["runtime_mode"], updated=updated, viewed=viewed,
                started=started, ended=ended, variant=variant or "", branch=data.get("branch") or "",
                state="ask" if row["pending"] else "running" if running else
                      "failed" if state=="failed" else "done" if state=="completed" else "idle",
                kind=row["pending"], preview=" ".join((row["preview"] or "").split()), **diff))
            if row["pending"]:
                request=t3_request(db,sid)
                if request and request["action"]==row["pending"]:
                    sessions[-1]["request"]=request
        linked = set()
        for row in db.execute(f"select payload_json from {PREFIX}provider_threads where provider_instance_id='multitool-opencode'"):
            try:
                ref = json.loads(row[0]).get("nativeThreadRef") or {}
                if ref.get("nativeId"):
                    linked.add(ident(ref["nativeId"]))
            except (ValueError, TypeError, AttributeError):
                warnings.append("T3:partial")
        return sessions, list(dict.fromkeys(projects.values())), linked
    finally:
        db.close()


def oc_item(item, active=None, *, include_native=False):
    model = item.get("model") or {}
    stamp = item["time"]
    provider = model.get("providerID")
    if item.get("parentID") or stamp.get("archived") or stamp.get("deleted"):
        return None
    if provider != PROVIDER and (not include_native or not _kompik_provider_id(provider)):
        return None
    sid = ident(item["id"])
    busy = epoch_ms(stamp.get("busy"))
    idle = epoch_ms(stamp.get("idle"))
    running = sid in active if active is not None else busy > idle
    # /active and /session are snapshots taken at slightly different times.
    # If the last settlement predates the current run, do not reuse its outcome.
    started = busy if not running or busy > idle else 0
    ended = idle if not running and idle >= busy else 0
    outcome = item.get("outcome") if not running and idle >= busy else None
    state = "running" if running else "done" if outcome == "succeeded" else "failed" if outcome == "failed" else "idle"
    row = dict(client="OpenCode", id=sid, title=item.get("title") or "", model=model["id"],
                path=(item.get("location") or {}).get("directory", ""),
                started=started, ended=ended, updated=ended or started or epoch_ms(stamp.get("updated")),
                viewed=epoch_ms(stamp.get("viewed")), variant=model.get("variant") or "",
                branch="", preview="", state=state)
    if include_native:
        row.update(provider=provider, model=_kompik_model_id(row["model"]), title="", path="", variant="")
        # A native row is observational only, even when it has a live request.
        row["read_only"] = provider != PROVIDER
        if active is None:
            row.update(state="unknown", started=0, ended=0, updated=epoch_ms(stamp.get("updated")))
    return row


def oc_list(warnings=None, *, include_native=False):
    warnings = warnings if warnings is not None else []
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        recent = pool.submit(api, "session?limit=60")
        try:
            active = api("session/active")
            if not isinstance(active, dict):
                raise ValueError("invalid active list")
        except Exception:
            active = None
            warnings.append("OpenCode:activity")
        items = recent.result()
        # Older sessions can resume without appearing in the recent page.
        if not isinstance(items,list):
            raise ValueError("invalid recent session list")
        seen = {item["id"] for item in items if isinstance(item,dict) and isinstance(item.get("id"),str)}
        missing = []
        for sid in active or {}:
            try:
                if ident(sid) not in seen:
                    missing.append(sid)
            except ValueError:
                warnings.append("OpenCode:partial")
        missing_jobs = [(sid,pool.submit(api, "session/"+sid)) for sid in missing[:12]]
        for sid,job in missing_jobs:
            try:
                item = job.result()
                if not isinstance(item,dict) or item.get("id")!=sid:
                    raise ValueError("mismatched session")
                items.append(item)
            except Exception:
                warnings.append("OpenCode:partial")
        if len(missing)>12:
            warnings.append("OpenCode:partial")
        sessions = []
        for item in items:
            try:
                row = oc_item(item, active, include_native=include_native)
                if row:
                    sessions.append(row)
            except (AttributeError, KeyError, ValueError, TypeError):
                warnings.append("OpenCode:partial")
        # A failed or stale permission lookup must not hide all other sessions.
        checks = [(row, pool.submit(api, "session/"+row["id"]+"/permission"))
                  for row in sessions if row["state"]=="running" and not row.get("read_only")]
        for row, job in checks:
            try:
                pending = job.result()
                if pending:
                    request = pending[0]
                    if request.get("sessionID") != row["id"]:
                        raise StaleRequest()
                    ident(request.get("id"))
                    if include_native:
                        row["state"] = "ask"
                    else:
                        row.update(state="ask", request=request, kind=request.get("action"))
            except Exception:
                warnings.append("OpenCode:permissions")
    return sessions, list(dict.fromkeys(s["path"] for s in sessions if s["path"])), set()


def board(*, include_native=False):
    sessions, issues, projects, linked = [], [], {}, set()
    warnings = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        opencode = (pool.submit(oc_list, warnings, include_native=True) if include_native
                    else pool.submit(oc_list, warnings))
        t3 = (pool.submit(t3_list, warnings, metadata_only=True) if include_native
              else pool.submit(t3_list, warnings))
        jobs = {"T3":t3, "OpenCode":opencode}
        for name, job in jobs.items():
            try:
                items, projects[name], refs = job.result()
                linked.update(refs)
                sessions.extend(items)
            except Exception:
                issues.append(name)
    sessions = [s for s in sessions if s["client"]=="T3" or s["id"] not in linked]
    sessions.sort(key=lambda s: ({"ask":0,"running":1}.get(s["state"],2), -s["updated"]))
    return dict(sessions=sessions, projects=projects, issues=issues, warnings=sorted(set(warnings)))


def kompik_list():
    """Experimental metadata feed; no chat text, paths, or permission payloads."""
    result = board(include_native=True)
    fields = ("client", "id", "model", "provider", "state", "updated")
    rows = {}
    for item in result["sessions"]:
        key = item["client"], item["id"]
        if key not in rows:
            rows[key] = {k: item[k] for k in fields if k in item}
    return dict(sessions=list(rows.values()), issues=result["issues"], warnings=result["warnings"])


def kompik_focus(sid):
    """Read the last confirmed provider for one visible OpenCode session.

    OpenCode 2.x returns newest-first messages, scoped by the route (the
    individual messages need not have sessionID). A selection, start timestamp
    or failed attempt with zero output is not evidence of a model response.
    This deliberately never calls transcript() or infers anything from text.
    """
    if not isinstance(sid, str) or not re.fullmatch(r"ses_[A-Za-z0-9_-]{1,120}", sid):
        raise ValueError("invalid OpenCode id")
    if conversation_origins("OpenCode", sid) != [sid]:
        return {"error": "missing_session"}
    route = "session/" + sid
    session = api(route)
    when = session.get("time") if isinstance(session, dict) else None
    if (not isinstance(when, dict) or session.get("id") != sid or session.get("parentID")
            or when.get("archived") or when.get("deleted")):
        return {"error": "missing_session"}

    result = {"client": "OpenCode", "id": sid}
    messages = api(route + "/message?limit=8")
    if (not isinstance(messages, list) or len(messages) > 8
            or any(not isinstance(m, dict) or m.get("sessionID", sid) != sid for m in messages)):
        return {"error": "unavailable"}

    previous_at = None
    for message in messages:
        if message.get("type") != "assistant":
            continue
        stamp = message.get("time")
        tokens = message.get("tokens")
        first = epoch_ms(stamp.get("firstToken")) if isinstance(stamp, dict) else 0
        output = tokens.get("output") if isinstance(tokens, dict) else None
        if not first and not (type(output) is int and output > 0):
            continue

        # Do not jump over a response without reliable attribution or invent
        # a transition across an unsupported provider/ambiguous time order.
        model = message.get("model")
        provider = model.get("providerID") if isinstance(model, dict) else None
        if not _kompik_provider_id(provider):
            break
        if not isinstance(stamp, dict):
            break
        created = epoch_ms(stamp.get("created"))
        completed = epoch_ms(stamp.get("completed"))
        at = first or completed or epoch_ms(stamp.get("streamed"))
        if not at or at < created or (completed and at > completed):
            break
        if previous_at is not None and at > previous_at:
            return {"client": "OpenCode", "id": sid}
        if at == previous_at:
            break
        previous_at = at
        if "last_response_provider" not in result:
            result.update(last_response_provider=provider, last_response_at=at)
            name = _kompik_model_id(model.get("id"))
            if name:
                result["last_response_model"] = name
        elif provider != result["last_response_provider"]:
            # Consecutive tool calls can all be served by the same provider.
            result["previous_response_provider"] = provider
            break
    return result


def text_parts(parts, kinds):
    if not isinstance(parts,list):
        return ""
    out=[]
    for p in parts:
        if isinstance(p,dict) and p.get("type") in kinds:
            value=p.get("text")
            if isinstance(value,str) and value.strip():
                out.append(value)
    return "\n".join(out)


def context_count(value, minimum=0):
    return value if type(value) is int and minimum <= value <= 2147483647 else None


def context_record(source, used=None, limit=None):
    return dict(used=context_count(used), limit=context_count(limit, 1), source=source)


def native_model_id(model):
    if not isinstance(model, dict):
        return None
    value = model.get("id") or model.get("modelID")
    return value if isinstance(value, str) and value.strip() else None


def open_context_used(messages, sid, model, minimum_completed=0):
    # OpenCode v2 projects messages newest first. Never reuse an older
    # assistant when a newer assistant failed or did not report usage.
    selected = native_model_id(model)
    if selected is None or not isinstance(messages, list):
        return None
    for item in messages:
        if not isinstance(item, dict) or item.get("sessionID", sid) != sid:
            return None
        if item.get("type") in ("user", "compaction", "summary"):
            return None
        if item.get("type") != "assistant":
            continue
        observed = item.get("model") or {}
        stamp = item.get("time") or {}
        if (not isinstance(observed, dict) or not isinstance(stamp, dict)
                or observed.get("providerID") != model.get("providerID")
                or native_model_id(observed) != selected
                or epoch_ms(stamp.get("completed")) < max(1, minimum_completed) or item.get("error")
                or item.get("finish") in ("error", "unknown")
                or item.get("summary") is True):
            return None
        parts = item.get("content")
        steps = [part for part in parts if isinstance(part, dict) and part.get("type") == "step-finish"] if isinstance(parts, list) else []
        tokens = steps[-1].get("tokens") if steps else item.get("tokens")
        if not isinstance(tokens, dict) or not isinstance(tokens.get("cache"), dict):
            return None
        cache = tokens["cache"]
        values = [context_count(value) for value in (tokens.get("input"), tokens.get("output"),
                                                    cache.get("read"), cache.get("write"))]
        return context_count(sum(values)) if None not in values and any(values) else None
    return None


def open_context_limit(item, model):
    location = item.get("location") or {}
    directory = location.get("directory") if isinstance(location, dict) else None
    if not isinstance(directory, str) or not _local_path(Path(directory)):
        return None
    records = api("model?location%5Bdirectory%5D=" + quote(directory, safe=""))
    if not isinstance(records, list):
        return None
    selected_id = model.get("id") or model.get("modelID")
    provider_id = model.get("providerID")
    if not isinstance(selected_id, str) or not isinstance(provider_id, str):
        return None
    matches = [record for record in records if isinstance(record, dict)
               and record.get("providerID") == provider_id
               and selected_id in (record.get("id"), record.get("modelID"))]
    if len(matches) != 1 or not isinstance(matches[0].get("limit"), dict):
        return None
    limit = matches[0]["limit"]
    return context_count(limit.get("input") if "input" in limit else limit.get("context"), 1)


def open_context_target(sid):
    if not isinstance(sid, str) or not re.fullmatch(r"ses_[A-Za-z0-9_-]{1,120}", sid):
        raise ValueError("invalid OpenCode id")
    session = api("session/" + sid)
    stamp = session.get("time") if isinstance(session, dict) else None
    if (not isinstance(stamp, dict) or session.get("id") != sid or session.get("parentID")
            or stamp.get("archived") or stamp.get("deleted")):
        raise StaleRequest("missing OpenCode session")
    return session


def open_context(sid, messages):
    session = open_context_target(sid)
    model = session.get("model")
    if not isinstance(model, dict) or not _kompik_provider_id(model.get("providerID")):
        return None
    used = open_context_used(messages, sid, model, epoch_ms(session["time"].get("busy")))
    try:
        limit = open_context_limit(session, model)
    except Exception:
        limit = None
    return context_record("OpenCode", used, limit)


def t3_context(sid):
    # The active provider thread is the exact T3 attribution boundary.
    # Consume the native usedTokens as-is; cached input is already included.
    db = database()
    try:
        row = db.execute(f"""select v.status, v.completed_at,
                            json_type(v.payload_json, '$.tokenUsage.usedTokens'),
                            json_extract(v.payload_json, '$.tokenUsage.usedTokens'),
                            json_type(v.payload_json, '$.tokenUsage.maxTokens'),
                            json_extract(v.payload_json, '$.tokenUsage.maxTokens')
                 from {PREFIX}threads t
                 join {PREFIX}provider_threads p on p.thread_id=t.thread_id
                        and p.provider_thread_id=t.active_provider_thread_id
                 join {PREFIX}provider_turns v on v.thread_id=p.thread_id
                        and v.provider_thread_id=p.provider_thread_id
                 where t.thread_id=? and t.archived_at is null and t.deleted_at is null
                   and p.driver='opencode'
                 order by v.ordinal desc, v.rowid desc limit 1""", (sid,)).fetchone()
        if row is None:
            return None
        if row[0] != "completed" or not row[1] or row[2] != "integer":
            return context_record("T3/OpenCode")
        return context_record("T3/OpenCode", row[3], row[5] if row[4] == "integer" else None)
    finally:
        db.close()


def response_usage(prompt, completion):
    a, b = context_count(prompt), context_count(completion)
    if a is None or b is None or not (a or b):
        return None
    total = context_count(a + b)
    if total is None:
        return None
    return dict(prompt_tokens=a, completion_tokens=b, total_tokens=total)


def open_response_usage(item, sid):
    stamp = item.get("time")
    if (item.get("sessionID", sid) != sid or not isinstance(stamp, dict)
            or not epoch_ms(stamp.get("completed")) or item.get("error")
            or item.get("summary") is True or item.get("finish") in ("error","unknown")):
        return None
    parts = item.get("content")
    steps = [x for x in parts if isinstance(x, dict) and x.get("type")=="step-finish"] if isinstance(parts, list) else []
    # A multi-step projection can contain cumulative, repeated context.
    # With no unambiguous one-response attribution, leave usage absent.
    if len(steps) > 1:
        return None
    tokens = steps[0].get("tokens") if steps else item.get("tokens")
    if not isinstance(tokens, dict) or not isinstance(tokens.get("cache"), dict):
        return None
    cache = tokens["cache"]
    fields = [context_count(v) for v in (tokens.get("input"), cache.get("read"), cache.get("write"),
                                      tokens.get("output"), tokens.get("reasoning"))]
    if None in fields:
        return None
    usage = response_usage(sum(fields[:3]),sum(fields[3:]))
    if usage and tokens.get("total") is not None and context_count(tokens["total"]) != usage["total_tokens"]:
        return None
    return usage


def t3_response_usages(db, sid, message_ids):
    """Exact attribution only: one assistant output, one terminal provider turn,
    complete single-model main-agent usage matching its one measured step."""
    if not message_ids:
        return {}
    slots = ",".join("?" for _ in message_ids)
    rows = db.execute(f"""select json_extract(i.payload_json,'$.messageId'), v.payload_json
                from {PREFIX}turn_items i
                join {PREFIX}provider_turns v on v.thread_id=i.thread_id
                     and v.provider_thread_id=i.provider_thread_id
                     and v.provider_turn_id=i.provider_turn_id
                join {PREFIX}provider_threads p on p.thread_id=v.thread_id
                     and p.provider_thread_id=v.provider_thread_id
                where i.thread_id=? and p.driver='opencode' and i.type='assistant_message'
                  and i.status='completed' and v.status='completed' and v.completed_at is not null
                  and json_extract(i.payload_json,'$.messageId') in ({slots})
                  and (select count(*) from {PREFIX}turn_items j where j.thread_id=i.thread_id
                       and j.provider_turn_id=i.provider_turn_id and j.type='assistant_message')=1""",
                      (sid, *message_ids))
    results = {}
    seen = set()
    for mid, raw in rows:
        if mid in seen:
            results.pop(mid, None)
            continue
        seen.add(mid)
        data = json.loads(raw)
        step, turn = data.get("tokenUsage"), data.get("turnTokenUsage")
        if not isinstance(step, dict) or not isinstance(turn, dict):
            continue
        models = turn.get("models")
        if (turn.get("usageScope")!="main_agent" or turn.get("usageStatus")!="complete"
                or turn.get("hasSubagents") is not False or not isinstance(models,list)
                or len(models)!=1 or not isinstance(models[0],str) or not models[0]):
            continue
        values = [context_count(v) for v in (step.get("inputTokens"),step.get("outputTokens"),
                       step.get("reasoningOutputTokens"),turn.get("inputTokens"),turn.get("outputTokens"))]
        if None in values or values[0]!=values[3] or values[1]+values[2]!=values[4]:
            continue
        usage = response_usage(values[3],values[4])
        if usage:
            results[mid] = usage
    return results


def transcript(client, sid, *, include_context=False):
    lines = []
    context = None
    if client=="T3":
        db=database()
        try:
            # Multiple messages can share a timestamp. Use projection insertion
            # order for ties, and do not let tool events displace chat messages.
            rows=db.execute(f"select role,payload_json from {PREFIX}messages where thread_id=? "
                            "and role in ('user','assistant') order by created_at desc, rowid desc limit 24",(sid,))
            rows = [(role,json.loads(raw)) for role,raw in rows]
            usages = {}
            if include_context:
                try:
                    keys = [data["id"] for role,data in rows if role=="assistant" and isinstance(data.get("id"),str)]
                    usages = t3_response_usages(db,sid,keys)
                except (OSError,ValueError,sqlite3.Error):
                    pass
            for role, data in reversed(rows):
                content=data.get("text","")
                if isinstance(content,str) and content.strip():
                    line = dict(role=role,text=content)
                    if role=="assistant" and isinstance(data.get("id"),str) and data["id"] in usages:
                        line["usage"] = usages[data["id"]]
                    lines.append(line)
        finally:
            db.close()
        if include_context:
            try:
                context = t3_context(sid)
            except Exception:
                pass
    else:
        messages = api("session/"+sid+"/message?limit=40")
        if include_context:
            try:
                context = open_context(sid, messages)
            except Exception:
                pass
        for msg in reversed(messages):
            if msg["type"]=="user":
                lines.append(dict(role="user",text=msg.get("text","")))
            if msg["type"]=="assistant":
                parts=msg.get("content") or []
                answer=parts if isinstance(parts,str) else text_parts(parts,("text",))
                reasoning=text_parts(parts,("reasoning","reasoning_summary"))
                if answer or reasoning:
                    line = dict(role="assistant",text=answer,reasoning=reasoning)
                    usage = open_response_usage(msg,sid) if include_context else None
                    if usage is not None:
                        line["usage"] = usage
                    lines.append(line)
    # Transcript content is never an attribution signal.
    for line in lines:
        for field in ("text","reasoning"):
            value=line.get(field)
            if isinstance(value,str) and len(value)>40000:
                line[field]=":"+value[-40000:]
    data = dict(messages=lines[-24:])
    if context is not None:
        data["context"] = context
    return data


def decide(req):
    sid = ident(req["id"])
    expected = req["request"]
    if req["client"]=="T3":
        if (req["decision"] not in ("once","reject") or expected.get("sessionID")!=sid
                or not expected.get("id","").startswith("runtime-request:")):
            raise ValueError("Invalid decision")
        return t3_decide(sid,expected,req["decision"])
    rid = ident(expected["id"])
    decision = req["decision"]
    if req["client"]!="OpenCode" or expected.get("sessionID")!=sid or decision not in ("once","reject"):
        raise ValueError("invalid decision")
    if decision=="once" and not expected.get("resources"):
        raise ValueError("no resources to review")
    route = "session/"+sid+"/permission"
    current = api(route)
    if expected not in current:
        raise StaleRequest("stale permission")
    api(route+"/"+rid+"/reply", {"decision":decision})
    return dict(done=True)


def t3_target(sid):
    """Resolve a visible local T3 session without modifying its database."""
    sid = ident(sid)
    try:
        db = database()
        try:
            row = db.execute(f"select 1 from {PREFIX}threads where thread_id=? "
                             "and archived_at is null and deleted_at is null", (sid,)).fetchone()
        finally:
            db.close()
        if row is None:
            return {"error":"missing_session"}
        env = str(uuid.UUID((T3 / "userdata/environment-id").read_text(encoding="utf-8-sig").strip()))
        return {"environment":env}
    except (OSError, sqlite3.Error, ValueError):
        return {"error":"unavailable"}


def source_target(native_id, harness=""):
    """Resolve only an exact OpenCode-native ID; never match by prompt or time."""
    if not isinstance(native_id,str) or not re.fullmatch(r"ses_[A-Za-z0-9_-]{1,120}",native_id):
        raise ValueError("invalid source id")
    mapped = []
    try:
        db = database()
    except sqlite3.OperationalError:
        if (T3 / "userdata/statev2.sqlite").is_file():
            return {}
    else:
        try:
            mapped = db.execute(f"""select distinct p.thread_id,t.archived_at,t.deleted_at
                from {PREFIX}provider_threads p join {PREFIX}threads t on t.thread_id=p.thread_id
                where p.provider_instance_id='multitool-opencode'
                and json_extract(p.payload_json,'$.nativeThreadRef.nativeId')=? limit 2""",(native_id,)).fetchall()
        except sqlite3.Error:
            return {}
        finally:
            db.close()
    if harness=="T3":
        if len(mapped)==1 and mapped[0][1] is None and mapped[0][2] is None:
            return {"target":{"client":"T3","id":ident(mapped[0][0])}}
        return {}
    # Both harnesses can see the same native OpenCode DB. A T3 binding makes
    # an unmarked or desktop claim ambiguous; never silently open the other app.
    if mapped or harness!="OpenCode":
        return {}
    try:
        oc = api("session/" + native_id)
        when=oc.get("time") if isinstance(oc,dict) else None
        open_visible = isinstance(oc,dict) and oc.get("id")==native_id and not (
            isinstance(when,dict) and (when.get("archived") or when.get("deleted")))
    except (OSError,ValueError,RuntimeError,subprocess.SubprocessError):
        open_visible = False
    return {"target":{"client":"OpenCode","id":native_id}} if open_visible else {}


def conversation_origins(client, sid):
    """Read only exact native IDs owned by this chat, never infer from content."""
    sid=ident(sid)
    native_pattern=r"ses_[A-Za-z0-9_-]{1,120}"
    store=T3/"userdata/statev2.sqlite"
    if not store.is_file():
        return [sid] if client=="OpenCode" and re.fullmatch(native_pattern,sid) else []
    try:
        db=database()
        try:
            if client=="OpenCode":
                if not re.fullmatch(native_pattern,sid):
                    return []
                row=db.execute(f"""select 1 from {PREFIX}provider_threads
                    where provider_instance_id='multitool-opencode'
                    and json_extract(payload_json,'$.nativeThreadRef.nativeId')=? limit 1""",(sid,)).fetchone()
                return [sid] if row is None else []
            rows=db.execute(f"""with refs as (
                    select thread_id,json_extract(payload_json,'$.nativeThreadRef.nativeId') native,updated_at
                    from {PREFIX}provider_threads where provider_instance_id='multitool-opencode'
                ) select r.native from refs r join {PREFIX}threads t on t.thread_id=r.thread_id
                where r.thread_id=? and t.archived_at is null and t.deleted_at is null
                and not exists (select 1 from refs p where p.native=r.native and p.thread_id<>r.thread_id)
                group by r.native order by max(r.updated_at) desc limit 64""",(sid,)).fetchall()
            return [row[0] for row in rows if isinstance(row[0],str) and re.fullmatch(native_pattern,row[0])]
        finally:
            db.close()
    except (OSError,sqlite3.Error):
        return []


def codex_desktop_installed():
    """Check the current user's registered OpenAI Codex MSIX family only."""
    if os.name != "nt":
        return None
    import ctypes as ct
    from ctypes import wintypes as wt

    # No package names, install directories or registry dumps are read into UI.
    try:
        get_packages = ct.WinDLL("kernel32", use_last_error=True).GetPackagesByPackageFamily
        get_packages.argtypes = [wt.LPCWSTR, ct.POINTER(wt.UINT), ct.POINTER(wt.LPWSTR),
                                 ct.POINTER(wt.UINT), wt.LPWSTR]
        get_packages.restype = wt.LONG
        count, length = wt.UINT(), wt.UINT()
        status = get_packages("OpenAI.Codex_2p2nqsd0c76g0", ct.byref(count), None, ct.byref(length), None)
        if status == 0:
            return count.value > 0
        if status == 122 and count.value > 0:  # ERROR_INSUFFICIENT_BUFFER: package found.
            return True
    except (AttributeError, OSError):
        pass
    return None


def quota_capabilities(source):
    """Report the exact existing resolver's result, not command-line sign-in."""
    config = (("Codex", "relay_codex", "_codex_exe", codex_desktop_installed),
              ("Antigravity", "relay_antigravity_quota", "_launcher",
               lambda: bool(source._load("relay_antigravity")._installations())))
    providers = []
    for name, module, resolver, desktop_check in config:
        cli, desktop = "unknown", None
        if os.name == "nt":
            try:
                cli = "missing" if getattr(source._load(module), resolver)() is None else "present"
            except Exception:
                pass
            if cli == "missing":
                try:
                    result = desktop_check()
                    desktop = result if type(result) is bool else None
                except Exception:
                    pass
        providers.append(dict(client=name, cli=cli, desktop=desktop))
    return dict(capabilities=providers)


def handle(req):
    op=req["op"]
    if op=="list":
        return board()
    if op in ("harness_overview","harness_quotas","harness_quota_capabilities"):
        import importlib.util
        spec = importlib.util.spec_from_file_location("relay_harness_overview", ROOT / "relay_harness_overview.py")
        source = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(source)
        if op=="harness_quota_capabilities":
            return quota_capabilities(source)
        return (source.read_quotas(sys.modules[__name__]) if op=="harness_quotas" else source.read_overview(sys.modules[__name__]))
    if op=="kompik_list":
        return kompik_list()
    if op=="kompik_focus":
        if req.get("client", "OpenCode") != "OpenCode":
            raise ValueError("invalid focus client")
        return kompik_focus(req["id"])
    if op=="source_target":
        return source_target(req["id"],req.get("harness",""))
    if req.get("client") not in CLIENTS:
        raise ValueError("unknown client")
    if op=="t3_target" and req["client"]=="T3":
        return t3_target(req["id"])
    if op=="read":
        client=req["client"]
        sid=ident(req["id"])
        result=transcript(client,sid,include_context=True)
        if req.get("relay") is True:
            result["relay_origins"]=conversation_origins(client,sid)
        return result
    if op=="decide":
        return decide(req)
    raise ValueError("unknown operation")


if __name__=="__main__":
    DEADLINE = time.monotonic()+34
    req = {}
    try:
        req=json.loads(sys.stdin.buffer.read().decode("utf-8-sig"))
        result=handle(req)
    except StaleRequest:
        result={"error":"stale"}
    except (TimeoutError,subprocess.TimeoutExpired):
        result={"error":"timeout"}
    except (ValueError, KeyError, TypeError):
        result={"error":"invalid"}
    except Exception:
        result={"error":"unconfirmed" if req.get("op")=="decide" else "unavailable"}
    print(json.dumps(result,ensure_ascii=True))

