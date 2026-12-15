import argparse, json, os, secrets, sys, hashlib, urllib.request, urllib.error, subprocess, tempfile
import shutil
from pathlib import Path
from stat import FILE_ATTRIBUTE_REPARSE_POINT
from time import strftime

src=Path(__file__).resolve().parent
home=Path.home()
root=Path(os.environ["LOCALAPPDATA"])/"MultiToolOpenCodeBridgeGlobal"
oc=Path(os.environ.get("XDG_CONFIG_HOME") or home/".config")/"opencode"/"opencode.json"
mt=home/".config"/"gigatool"/"opencode.json"
t3=Path(os.environ.get("T3CODE_HOME",home/".t3"))/"userdata"/"settings.json"
provider_id="multitool-local"
plugin_uri=(root/"worker.mjs").as_uri()

def load(p):
    if p.with_suffix(".jsonc").exists(): raise SystemExit(f"JSONC config exists: {p.with_suffix('.jsonc')}; no changes made.")
    if not p.exists(): return {},None
    raw=p.read_bytes()
    try: doc=json.loads(raw.decode("utf-8-sig"))
    except (ValueError,UnicodeError): raise SystemExit(f"Invalid or non-JSON configuration: {p}; no changes made.")
    if not isinstance(doc,dict): raise SystemExit(f"Configuration is not an object: {p}")
    return doc,raw

def put(p,raw):
    if raw is None:
        if p.exists(): p.unlink()
        return
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp=p.with_name(p.name+".mtbridge-"+secrets.token_hex(4)+".tmp")
    tmp.write_bytes(raw)
    os.replace(tmp,p)

def emit(p,data):
    put(p,(json.dumps(data,ensure_ascii=False,indent=2)+"\n").encode("utf-8"))


modules=("worker.mjs","engine.mjs","legacy-engine.mjs","bridge.py","widget.ps1","widget-icons.json","relay_sessions.py","relay_harness_overview.py","relay_t3_native.py","relay_antigravity.py","relay_antigravity_activity.py","relay_codex.py","relay_antigravity_quota.py","relay_opencode_quota.py")
targets={ "open":oc, "multi":mt, **{n:root/n for n in modules},
    "work":root/"workspace"/"opencode.json", "runtime":root/"runtime.json", "enabled":root/"enabled",
    "t3":t3, "limits":root/"model-limits.json", "t3_open":root/"t3-opencode.json"}
rollback_path=root/"rollback-local.json"

def existing(p):
    return p.read_bytes() if p.exists() else None

def encode(data):
    return (json.dumps(data,ensure_ascii=False,indent=2)+"\n").encode("utf-8")

def digest(raw):
    return None if raw is None else hashlib.sha256(raw).hexdigest()

def install_transaction(writes, expected=None):
    prior={k:existing(targets[k]) for k in writes}
    if expected and any(prior[k]!=before for k,before in expected.items()):
        raise SystemExit("Config changed during setup; no files were overwritten.")
    changed={k:v for k,v in writes.items() if prior[k]!=v}
    if not changed:
        print("Configuration unchanged.")
        return
    prior={k:prior[k] for k in changed}
    import base64
    journal={k:{"old":None if v is None else base64.b64encode(v).decode("ascii"),
                "after":digest(changed[k]),"path":str(targets[k].resolve())} for k,v in prior.items()}
    old_journal=existing(rollback_path)
    done=[]
    try:
        for k,v in changed.items():
            put(targets[k],v)
            done.append(k)
        put(rollback_path,encode(journal))
    except OSError:
        for k in reversed(done): put(targets[k],prior[k])
        if existing(rollback_path)!=old_journal: put(rollback_path,old_journal)
        raise

def rollback():
    import base64
    if not rollback_path.is_file(): raise SystemExit("No saved installation change to roll back.")
    history=json.loads(rollback_path.read_bytes())
    if not history or set(history)-set(targets): raise SystemExit("Invalid rollback journal.")
    if any("path" in v and Path(v["path"])!=targets[k].resolve() for k,v in history.items()):
        raise SystemExit("Rollback stopped: this backup belongs to different configuration paths.")
    if any(digest(existing(targets[k]))!=v["after"] for k,v in history.items()):
        raise SystemExit("Rollback stopped: config or bridge files changed after installation. Nothing was overwritten.")
    install_transaction({k:None if v["old"] is None else base64.b64decode(v["old"],validate=True) for k,v in history.items()})
    print("Previous files restored. Restart MultiTool and reopen the client that uses Relay.")

def check_purge_root():
    resolved=root.resolve()
    if any(profile.resolve().is_relative_to(resolved) for profile in (t3.parent.parent,oc.parent,mt.parent)):
        raise SystemExit("An application profile is inside the Relay data folder. Move that profile before using -Purge.")
    try:
        attributes=getattr(root.lstat(),"st_file_attributes",0)
    except FileNotFoundError:
        return
    if (root.is_symlink() or attributes & FILE_ATTRIBUTE_REPARSE_POINT or not root.is_dir()
            or resolved!=root.parent.resolve()/"MultiToolOpenCodeBridgeGlobal"):
        raise SystemExit("Relay data folder is not a regular directory at its standard location. Cleanup stopped.")


def purge_runtime():
    check_purge_root()
    if root.exists():
        try:
            shutil.rmtree(root)
        except OSError:
            raise SystemExit("Relay is unregistered. Close MultiTool and any T3 or OpenCode processes still using Relay, then rerun -Uninstall -Purge to delete the remaining files.") from None
    print("Relay's runtime, cached CLI, local key and installer backups are removed.")


def relay_key_ref():
    return "{file:"+(root/"local.key").as_posix()+"}"


def owns_relay_provider(config):
    providers=config.get("providers")
    provider=providers.get(provider_id) if isinstance(providers,dict) else None
    settings=provider.get("settings") if isinstance(provider,dict) else None
    return (isinstance(settings,dict) and settings.get("baseURL")=="http://127.0.0.1:37923/v1"
            and settings.get("apiKey")==relay_key_ref())


V41_MODEL="deepseek-v4.1-flash"
V41_STOCK_CONTEXT=512000
LEGACY_V41_LIMIT={"context":65536,"output":8192}


def doctor(with_t3=False, live=False):
    open_config=oc
    if with_t3:
        from opencode_cli import OPENCODE_ID, is_opencode_2
        settings,_=load(t3)
        providers=settings.get("providerInstances",{})
        entry=providers.get(OPENCODE_ID) if isinstance(providers,dict) else None
        driver=entry.get("config") if isinstance(entry,dict) and entry.get("driver")=="opencode" and entry.get("enabled") is True else None
        binary=driver.get("binaryPath") if isinstance(driver,dict) else None
        if not isinstance(binary,str) or not is_opencode_2(Path(binary)):
            raise SystemExit("T3: OpenCode profile for Relay is missing, disabled, or its OpenCode 2 CLI does not work.")
        if any(isinstance(item,dict) and item.get("name")=="OPENCODE_CONFIG" and item.get("value")==str(targets["t3_open"])
               for item in (entry.get("environment") or [])):
            open_config=targets["t3_open"]
        print("T3 Code registration and OpenCode 2 CLI verified.")
    o,_=load(open_config); m,_=load(mt)
    provider=o.get("providers",{}).get(provider_id,{})
    if provider.get("settings",{}).get("baseURL")!="http://127.0.0.1:37923/v1":
        if not with_t3 and targets["t3_open"].is_file():
            raise SystemExit("OpenCode: MultiTool provider not installed globally. Relay is configured for T3 only; run install.ps1 -T3 -Doctor to check T3.")
        raise SystemExit("OpenCode: MultiTool provider not installed.")
    if provider["settings"].get("apiKey")!=relay_key_ref():
        raise SystemExit("OpenCode: the provider's local key reference is missing or incorrect. No files were changed.")
    if not (root/"enabled").is_file() or plugin_uri not in m.get("plugin",[]):
        raise SystemExit("MultiTool: bridge plugin not registered or not enabled.")
    if not (root/"local.key").is_file(): raise SystemExit("Bridge local key is missing.")
    headers={"Authorization":"Bearer "+(root/"local.key").read_text().strip(),"Content-Type":"application/json"}
    origin="http://127.0.0.1:37923"
    def call(path,payload=None):
        req=urllib.request.Request(origin+path,data=None if payload is None else json.dumps(payload).encode(),headers=headers)
        with urllib.request.urlopen(req,timeout=35 if payload else 4) as r:return json.load(r)
    try: found=call("/v1/models")
    except urllib.error.HTTPError as e: raise SystemExit(f"Local bridge did not accept the check (HTTP {e.code}).")
    except (OSError,ValueError): raise SystemExit("Bridge is not responding. Check whether MultiTool is open and restart it if the plugin was just installed.")
    ids=set(m.get("id") for m in found.get("data",[]) if isinstance(m,dict))
    wanted={"deepseek-v4.1-flash","deepseek-v4-flash","gigachat-4","gigachat-4-moa"}
    if not wanted.issubset(ids) or not wanted.issubset(provider.get("models",{})):
        raise SystemExit("The bridge and OpenCode model lists do not match.")
    stage=None
    try:
        health=call("/health")
        if isinstance(health,dict) and isinstance(health.get("worker"),dict):
            stage=health["worker"].get("stage")
    except (urllib.error.HTTPError,OSError,ValueError):
        pass
    suffix=f" (worker: {stage})" if isinstance(stage,str) and stage else ""
    print(f"OpenCode and bridge catalogs agree: four models configured{suffix}. This does not test individual replies.")
    if not live:return
    try:
        reply=call("/v1/chat/completions",{"model":"deepseek-v4.1-flash","tool_choice":"none","messages":[{"role":"user","content":"Reply with only the number 899."}]})
        match=reply["choices"][0]["message"]["content"].strip()=="899"
    except urllib.error.HTTPError as e:raise SystemExit(f"Live request failed (HTTP {e.code}); local bridge is reachable.")
    except (OSError,ValueError,KeyError,IndexError,TypeError):raise SystemExit("Live request did not return a usable answer.")
    if not match: raise SystemExit("Live request returned an unexpected answer.")
    print("Live DeepSeek reply verified.")

def ensure_vendor(location):
    location.mkdir(parents=True,exist_ok=True)
    vendor=location/"vendor-r74"
    check="import sys;sys.path.insert(0,sys.argv[1]);from importlib.metadata import version;from jsonschema import Draft202012Validator; from referencing import Registry; from pypdf import PdfReader; assert version('jsonschema')=='4.25.1'; assert version('rpds-py')=='0.30.0'; assert version('pypdf')=='7.3.1'; Draft202012Validator({'type':'integer'},registry=Registry()).validate(1)"
    def verified(path):
        return subprocess.run([sys.executable,"-I","-c",check,str(path)],capture_output=True,timeout=15).returncode==0
    if vendor.exists():
        if not verified(vendor):raise SystemExit("Local R7.3 validator files are invalid. No bridge configuration was changed.")
        return vendor
    lockfile=src/"requirements-lock.txt"
    if not lockfile.is_file():raise SystemExit("Missing bundled validator lock file. No bridge configuration was changed.")
    with tempfile.TemporaryDirectory(prefix="mt-validator-",dir=location) as td:
        stage=Path(td)/"deps"
        cmd=[sys.executable,"-I","-m","pip","--isolated","install","--disable-pip-version-check","--no-index","--only-binary=:all:","--require-hashes","--no-compile","--find-links",str(src/"wheelhouse"),"--target",str(stage),"-r",str(lockfile)]
        r=subprocess.run(cmd,capture_output=True,text=True,timeout=55)
        if r.returncode or not verified(stage):
            raise SystemExit("Bundled validator setup failed. Use supported 64-bit CPython with pip (3.11–3.14). No bridge configuration was changed.")
        try: os.replace(stage,vendor)
        except OSError:
            if not vendor.exists() or not verified(vendor):raise
    return vendor


def installed_desktop(folder, names):
    locations=[Path(os.environ["LOCALAPPDATA"])/"Programs"]
    locations.extend(Path(os.environ[key]) for key in ("ProgramFiles","ProgramFiles(x86)") if os.environ.get(key))
    for name in names:
        if shutil.which(name) or any((location/folder/name).is_file() for location in locations):
            return True
    if sys.platform=="win32":
        import winreg
        for hive in (winreg.HKEY_CURRENT_USER,winreg.HKEY_LOCAL_MACHINE):
            for name in names:
                try:
                    with winreg.OpenKey(hive,rf"Software\Microsoft\Windows\CurrentVersion\App Paths\{name}") as key:
                        if Path(os.path.expandvars(winreg.QueryValue(key,None).strip('"'))).is_file(): return True
                except OSError:
                    continue
    return False


def check_desktops(with_t3):
    missing=[]
    if installed_desktop("MultiTool",("MultiTool.exe",)):
        print("Found MultiTool Desktop. Sign in there before running the live check.",flush=True)
    else:
        missing.append("Install MultiTool Desktop from https://multitool.works/ and sign in.")
    if with_t3:
        if installed_desktop("t3code",("T3 Code.exe","T3 Code (Beta).exe","T3 Code (Alpha).exe","T3 Code (Nightly).exe")):
            print("Found T3 Code Desktop.",flush=True)
        else:
            missing.append("Install T3 Code Desktop from https://t3.codes/download.")
    return missing


def show_status():
    if not (root/"local.key").is_file():
        raise SystemExit("Relay is not installed (missing local key).")
    headers={"Authorization":"Bearer "+(root/"local.key").read_text().strip()}
    try:
        req=urllib.request.Request("http://127.0.0.1:37923/health",headers=headers)
        with urllib.request.urlopen(req,timeout=4) as r:
            data=json.load(r)
    except (urllib.error.HTTPError,OSError,ValueError):
        raise SystemExit("MultiTool Relay is not responding on http://127.0.0.1:37923/. Check that MultiTool Desktop is open.")
    def fmt(sec):
        return f"{sec}s" if sec<60 else f"{sec//60}m {sec%60}s"
    active=data.get("active")
    if isinstance(active,dict):
        model=active.get("model") or "unknown"
        variant=f" ({active['variant']})" if active.get("variant") else ""
        stage=active.get("stage") or "generating"
        elapsed=fmt(int(active.get("elapsed_sec",0)))
        idle=fmt(int(active.get("idle_sec",0)))
        chars=int(active.get("chars",0))
        print(f"MultiTool Relay: WORKING | {model}{variant} | {stage} | {elapsed} | {chars} chars | last activity {idle} ago")
    else:
        count=len(data.get("models") or [])
        stage=(data.get("worker") or {}).get("stage") or "listening"
        print(f"MultiTool Relay: READY | {count} models | worker: {stage} | http://127.0.0.1:37923/")


def open_monitor():
    import urllib.parse, webbrowser
    if not (root/"local.key").is_file():
        raise SystemExit("Relay is not installed (missing local key).")
    key=(root/"local.key").read_text().strip()
    url=f"http://127.0.0.1:37923/#key={urllib.parse.quote(key,safe='')}"
    webbrowser.open(url)
    print("Opened MultiTool Relay Live Monitor in your browser (http://127.0.0.1:37923/).")


def open_widget():
    if not (root/"local.key").is_file():
        raise SystemExit("Relay is not installed (missing local key).")
    script=root/"widget.ps1" if (root/"widget.ps1").is_file() else src/"widget.ps1"
    if not script.is_file():
        raise SystemExit("Widget script is missing.")
    shell=shutil.which("powershell.exe") or shutil.which("powershell") or "powershell.exe"
    flags=getattr(subprocess,"CREATE_NO_WINDOW",0)|getattr(subprocess,"CREATE_NEW_PROCESS_GROUP",0)
    subprocess.Popen(
        [shell,"-NoProfile","-ExecutionPolicy","Bypass","-STA","-WindowStyle","Hidden","-File",str(script),"-Root",str(root)],
        stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
        creationflags=flags,close_fds=True,
    )
    print("MultiTool Relay widget requested. Use Ctrl+Shift+M to show or collapse it.")


def main():
    parser=argparse.ArgumentParser(description="Install MultiTool Relay for OpenCode and optionally T3 Code.")
    operation=parser.add_mutually_exclusive_group()
    operation.add_argument("--rollback",action="store_true")
    operation.add_argument("--doctor",action="store_true")
    operation.add_argument("--status",action="store_true")
    operation.add_argument("--monitor",action="store_true")
    operation.add_argument("--widget",action="store_true")
    operation.add_argument("--uninstall",action="store_true")
    parser.add_argument("--live",action="store_true")
    parser.add_argument("--t3",action="store_true")
    parser.add_argument("--target",choices=("opencode","t3","both"))
    parser.add_argument("--purge",action="store_true",help="Remove the managed Relay runtime and T3 registration on uninstall")
    parser.add_argument("--opencode-binary",type=Path)
    args=parser.parse_args()
    if args.live and not args.doctor: parser.error("--live requires --doctor.")
    if args.purge and not args.uninstall: parser.error("--purge requires --uninstall.")
    if args.target and (args.t3 or args.rollback or args.doctor or args.uninstall):
        parser.error("--target is only for installation and cannot be combined with --t3.")
    if args.opencode_binary and (not (args.t3 or args.target) or args.rollback or args.doctor or args.uninstall):
        parser.error("--opencode-binary requires an installation target.")
    if args.rollback:return rollback()
    if args.status:return show_status()
    if args.monitor:return open_monitor()
    if args.widget:return open_widget()
    if args.doctor:return doctor(args.t3,args.live)
    with_t3=args.t3 or args.target in ("t3","both")
    open_slot="t3_open" if args.target=="t3" else "open"
    if args.target:
        missing=check_desktops(with_t3)
        if args.target in ("opencode","both"):
            from opencode_cli import resolve_opencode_cli
            try:
                args.opencode_binary=resolve_opencode_cli(root,explicit=args.opencode_binary,allow_download=False)
            except SystemExit as error:
                missing.append(str(error))
            else:
                print(f"Found OpenCode 2 CLI: {args.opencode_binary}",flush=True)
        if missing:
            raise SystemExit("Installation prerequisites:\n"+"\n".join(missing)+"\nRelay configuration was not changed.")
    o,oo=load(targets[open_slot]); m,mo=load(mt)
    writes={}
    expected={open_slot:oo,"multi":mo}
    providers=o.setdefault("providers",{})
    plugins=m.setdefault("plugin",[])
    if not isinstance(providers,dict) or not isinstance(plugins,list): raise SystemExit("Unsupported configuration types.")
    current=providers.get(provider_id)
    keyref=relay_key_ref()
    endpoint="http://127.0.0.1:37923/v1"
    owned=owns_relay_provider(o)
    remove=args.uninstall
    levels={"deepseek-v4.1-flash":("low","medium","high","max"),"deepseek-v4-flash":("low","medium","high","max"),"gigachat-4":("high","low")}
    if current is not None and not owned: raise SystemExit("Provider name collision; existing provider was not changed.")
    if args.purge: check_purge_root()
    if with_t3 or args.purge:
        from opencode_cli import OPENCODE_ID, opencode_provider
        settings,before=load(t3)
        instances=settings.get("providerInstances",{})
        if not isinstance(instances,dict): raise SystemExit("Unsupported T3 provider configuration.")
        previous=instances.get(OPENCODE_ID)
        registration=opencode_provider(previous,unregister=remove,binary_path=args.opencode_binary,managed_root=root)
        if registration is not None:
            from opencode_cli import configure_t3_open_code
            registration=configure_t3_open_code(registration,targets["t3_open"],open_slot=="t3_open")
            if args.target=="t3":
                print(f"OpenCode CLI for T3: {registration['config']['binaryPath']}",flush=True)
        if remove:
            writes["t3_open"]=None
        elif open_slot=="open" and targets["t3_open"].exists():
            writes["t3_open"]=None
        legacy=instances.get("multitool-relay")
        legacy_runtime=root.parent/"MultiToolAcp"
        legacy_config=legacy.get("config") if isinstance(legacy,dict) else None
        migrate_legacy=(not remove and isinstance(legacy_config,dict) and legacy.get("driver")=="acpRegistry"
                        and legacy.get("displayName")=="MultiTool Relay" and legacy_config.get("source")=="local"
                        and legacy_config.get("commandArgs")==[str(legacy_runtime/name)
                            for name in ("acp-agent.mjs","acp-runtime.json")])
        if migrate_legacy:
            instances["multitool-relay"]={**legacy,"enabled":False,"displayName":"MultiTool Relay (ACP)"}
        if args.purge:
            runtime=root.resolve()
            for name,instance in instances.items():
                if name==OPENCODE_ID or not isinstance(instance,dict) or not isinstance(instance.get("config"),dict):
                    continue
                config=instance["config"]
                executables=(config.get("binaryPath"),config.get("commandPath"))
                if any(isinstance(path,str) and path and Path(path).expanduser().resolve().is_relative_to(runtime)
                       for path in executables):
                    raise SystemExit("Another T3 provider uses a binary in the Relay data folder. Change its binary path before using -Purge.")
        if registration!=previous or migrate_legacy:
            if remove:
                instances.pop(OPENCODE_ID)
            else:
                instances[OPENCODE_ID]=registration
            settings["providerInstances"]=instances
            writes["t3"]=encode(settings)
            expected["t3"]=before
    # Keep the destination's overrides. When switching profiles, seed a new
    # destination from the other Relay-owned profile before any uninstall cache.
    saved_limits={}
    if owned and isinstance(current.get("models"),dict):
        saved_limits={name:model.get("limit") for name,model in current["models"].items() if isinstance(model,dict)}
    else:
        source_slot="open" if open_slot=="t3_open" else "t3_open"
        if (not remove or with_t3) and targets[source_slot].is_file():
            try:
                source,raw=load(targets[source_slot])
            except SystemExit:
                # T3-only must not depend on parsing an unrelated OpenCode
                # config. Never ignore a bad profile if we plan to remove it.
                if source_slot in writes: raise
            else:
                if source_slot in writes: expected[source_slot]=raw
                source_providers=source.get("providers")
                prior=source_providers.get(provider_id) if isinstance(source_providers,dict) else None
                prior_settings=prior.get("settings") if isinstance(prior,dict) else None
                if (isinstance(prior_settings,dict) and prior_settings.get("baseURL")==endpoint
                        and prior_settings.get("apiKey")==keyref and isinstance(prior.get("models"),dict)):
                    saved_limits={name:model.get("limit") for name,model in prior["models"].items() if isinstance(model,dict)}
        if not remove and not saved_limits:
            saved_limits,_=load(targets["limits"])
    if remove:
        if saved_limits and not args.purge: writes["limits"]=encode(saved_limits)
        providers.pop(provider_id,None)
        if not providers:o.pop("providers",None)
        m["plugin"]=[p for p in plugins if p!=plugin_uri]
        if not m["plugin"]:m.pop("plugin",None)
    else:
        ensure_vendor(root)
        if not (root/"local.key").exists():
            with (root/"local.key").open("x",encoding="ascii") as f: f.write(secrets.token_urlsafe(32))
        writes.update({n:(src/n).read_bytes() for n in modules})
        runtime,runtime_before=load(targets["runtime"])
        expected["runtime"]=runtime_before
        runtime["python"]=sys.executable
        # Store only the CLI that passed the installer's OpenCode version check.
        cli_path=(registration["config"]["binaryPath"] if with_t3 else args.opencode_binary)
        if cli_path:
            runtime["opencode_binary"]=str(cli_path)
        else:
            runtime.pop("opencode_binary",None)
        writes.update(work=encode({"permission":{"*":"deny"}}),
                      runtime=encode(runtime),enabled=existing(root/"enabled") or b"")
        if plugin_uri not in plugins:plugins.append(plugin_uri)
        providers[provider_id]={
          "name":"MultiTool Relay","package":"@opencode/ai/providers/openai-compatible",
          "settings":{"baseURL":endpoint,"apiKey":keyref,"headers":{"X-Relay-Harness":"OpenCode"}},
          "models":{m:{"name":n,"capabilities":{"tools":True,"input":["text","image","pdf"],"output":["text"],**({"reasoning":{"supported":True,"effort":list(levels[m])}} if m in levels else {})},"limit":{"context":V41_STOCK_CONTEXT if m==V41_MODEL else 65536,"output":8192}, "variants":[{"id":x,"headers":{"X-MultiTool-Variant":x}} for x in levels.get(m,())]} for m,n in [
              ("deepseek-v4.1-flash","MultiTool DeepSeek V4.1 Flash"),
              ("deepseek-v4-flash","MultiTool DeepSeek V4 Flash"), ("gigachat-4","MultiTool GigaChat 4"), ("gigachat-4-moa","MultiTool GigaChat 4 MoA")]}
        }
        for model,new_model in providers[provider_id]["models"].items():
            limit=saved_limits.get(model)
            # Run inside the installer transaction. Preserve any custom context,
            # reserved output or explicit input limit; do not infer from size alone.
            if model==V41_MODEL and limit==LEGACY_V41_LIMIT:
                print(f"Updating the legacy DeepSeek V4.1 Flash context to {V41_STOCK_CONTEXT} tokens.",flush=True)
                continue
            if isinstance(limit,dict):
                candidate={k:v for k,v in limit.items() if k in {"context","input","output"} and type(v) is int and v>0}
                merged={**new_model["limit"],**candidate}
                if merged["output"]<merged["context"] and merged.get("input",1)<=merged["context"]:
                    new_model["limit"]=merged
    if remove:writes["enabled"]=None
    elif open_slot=="t3_open":
        # A T3-private installation can coexist with a previously registered
        # desktop provider. Do not register or rewrite an unrelated profile.
        try:
            secondary,secondary_raw=load(oc)
        except (SystemExit,OSError):
            pass
        else:
            if secondary_raw is not None and owns_relay_provider(secondary):
                models=secondary["providers"][provider_id].get("models")
                model=models.get(V41_MODEL) if isinstance(models,dict) else None
                if isinstance(model,dict) and model.get("limit")==LEGACY_V41_LIMIT:
                    model["limit"]={**LEGACY_V41_LIMIT,"context":V41_STOCK_CONTEXT}
                    writes["open"]=encode(secondary)
                    expected["open"]=secondary_raw
    writes[open_slot]=encode(o) if o or oo is not None else None
    writes["multi"]=encode(m) if m or mo is not None else None
    install_transaction(writes,expected)
    if remove:
        if args.purge: purge_runtime()
        print("Unregistered. Restart MultiTool and reopen the client that uses Relay.")
    elif with_t3:
        if migrate_legacy:
            print("Disabled the old direct ACP entry. Old T3 threads are still available; select a Relay OpenCode model for new work.")
        clients="OpenCode and T3 Code" if open_slot=="open" else "T3 Code"
        print(f"Installed for {clients}. Restart MultiTool and reopen the selected clients.")
        print("Check the installation with install.ps1 -T3 -Doctor -Live.")
    else:
        print("Installed. Start or restart MultiTool and reload OpenCode settings. Run install.ps1 -Doctor -Live to check.")

if __name__=="__main__": main()

