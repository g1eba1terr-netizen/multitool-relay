import json, os, secrets, sys, hashlib, urllib.request, urllib.error, subprocess, tempfile
from pathlib import Path
from time import strftime

src=Path(__file__).resolve().parent
home=Path.home()
root=Path(os.environ["LOCALAPPDATA"])/"MultiToolOpenCodeBridgeGlobal"
oc=Path(os.environ.get("XDG_CONFIG_HOME") or home/".config")/"opencode"/"opencode.json"
mt=home/".config"/"gigatool"/"opencode.json"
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


modules=("worker.mjs","engine.mjs","legacy-engine.mjs","bridge.py")
targets={ "open":oc, "multi":mt, **{n:root/n for n in modules},
    "work":root/"workspace"/"opencode.json", "runtime":root/"runtime.json", "enabled":root/"enabled"}
rollback_path=root/"rollback-local.json"

def existing(p):
    return p.read_bytes() if p.exists() else None

def encode(data):
    return (json.dumps(data,ensure_ascii=False,indent=2)+"\n").encode("utf-8")

def digest(raw):
    return None if raw is None else hashlib.sha256(raw).hexdigest()

def install_transaction(writes):
    prior={k:existing(targets[k]) for k in writes}
    changed={k:v for k,v in writes.items() if prior[k]!=v}
    if not changed:
        print("Configuration unchanged.")
        return
    prior={k:prior[k] for k in changed}
    import base64
    journal={k:{"old":None if v is None else base64.b64encode(v).decode("ascii"),
                "after":digest(changed[k])} for k,v in prior.items()}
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
    if any(digest(existing(targets[k]))!=v["after"] for k,v in history.items()):
        raise SystemExit("Rollback stopped: config or bridge files changed after installation. Nothing was overwritten.")
    install_transaction({k:None if v["old"] is None else base64.b64decode(v["old"],validate=True) for k,v in history.items()})
    print("Previous files restored. Restart MultiTool and reload OpenCode settings if they were already running.")

def doctor():
    o,_=load(oc); m,_=load(mt)
    provider=o.get("providers",{}).get(provider_id,{})
    if provider.get("settings",{}).get("baseURL")!="http://127.0.0.1:37923/v1":
        raise SystemExit("OpenCode: MultiTool provider not installed.")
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
    print("OpenCode configuration and local bridge: four models available.")
    if "--live" not in sys.argv:return
    try:
        reply=call("/v1/chat/completions",{"model":"deepseek-v4.1-flash","tool_choice":"none","messages":[{"role":"user","content":"Reply with only the number 899."}]})
        match=reply["choices"][0]["message"]["content"].strip()=="899"
    except urllib.error.HTTPError as e:raise SystemExit(f"Live request failed (HTTP {e.code}); local bridge is reachable.")
    except (OSError,ValueError,KeyError,IndexError,TypeError):raise SystemExit("Live request did not return a usable answer.")
    if not match: raise SystemExit("Live request returned an unexpected answer.")
    print("Live DeepSeek reply verified.")

def ensure_vendor(location):
    location.mkdir(parents=True,exist_ok=True)
    vendor=location/"vendor-r73"
    check="import sys;sys.path.insert(0,sys.argv[1]);from importlib.metadata import version;from jsonschema import Draft202012Validator; from referencing import Registry; assert version('jsonschema')=='4.25.1'; assert version('rpds-py')=='0.30.0'; Draft202012Validator({'type':'integer'},registry=Registry()).validate(1)"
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


def main():
    if "--rollback" in sys.argv:return rollback()
    if "--doctor" in sys.argv:return doctor()
    o,oo=load(oc); m,mo=load(mt)
    writes={}
    providers=o.setdefault("providers",{})
    plugins=m.setdefault("plugin",[])
    if not isinstance(providers,dict) or not isinstance(plugins,list): raise SystemExit("Unsupported configuration types.")
    current=providers.get(provider_id)
    keyref="{file:"+((root/"local.key").as_posix())+"}"
    endpoint="http://127.0.0.1:37923/v1"
    owned=isinstance(current,dict) and current.get("settings",{}).get("baseURL")==endpoint and current.get("settings",{}).get("apiKey")==keyref
    remove="--uninstall" in sys.argv
    levels={"deepseek-v4.1-flash":("low","medium","high","max"),"deepseek-v4-flash":("low","medium","high","max"),"gigachat-4":("high","low")}
    if current is not None and not owned: raise SystemExit("Provider name collision; existing provider was not changed.")
    if remove:
        providers.pop(provider_id,None)
        if not providers:o.pop("providers",None)
        m["plugin"]=[p for p in plugins if p!=plugin_uri]
        if not m["plugin"]:m.pop("plugin",None)
    else:
        ensure_vendor(root)
        if not (root/"local.key").exists():
            with (root/"local.key").open("x",encoding="ascii") as f: f.write(secrets.token_urlsafe(32))
        writes.update({n:(src/n).read_bytes() for n in modules})
        writes.update(work=encode({"permission":{"*":"deny"}}),
                      runtime=encode({"python":sys.executable}),enabled=existing(root/"enabled") or b"")
        if plugin_uri not in plugins:plugins.append(plugin_uri)
        providers[provider_id]={
          "name":"MultiTool Relay","package":"@opencode/ai/providers/openai-compatible",
          "settings":{"baseURL":endpoint,"apiKey":keyref},
          "models":{m:{"name":n,"capabilities":{"tools":True,"input":["text","image"]+(["pdf"] if m=="gigachat-4-moa" else []),"output":["text"],**({"reasoning":{"supported":True,"effort":list(levels[m])}} if m in levels else {})},"limit":{"context":65536,"output":8192}, "variants":[{"id":x,"headers":{"X-MultiTool-Variant":x}} for x in levels.get(m,())]} for m,n in [
              ("deepseek-v4.1-flash","MultiTool DeepSeek V4.1 Flash"),
              ("deepseek-v4-flash","MultiTool DeepSeek V4 Flash"), ("gigachat-4","MultiTool GigaChat 4"), ("gigachat-4-moa","MultiTool GigaChat 4 MoA")]}
        }
        if owned:
            for model,new_model in providers[provider_id]["models"].items():
                limit=current.get("models",{}).get(model,{}).get("limit",{})
                if isinstance(limit,dict):
                    candidate={k:v for k,v in limit.items() if k in {"context","input","output"} and type(v) is int and v>0}
                    merged={**new_model["limit"],**candidate}
                    if merged["output"]<merged["context"] and merged.get("input",1)<=merged["context"]:
                        new_model["limit"]=merged
    if remove:writes["enabled"]=None
    if existing(oc)!=oo or existing(mt)!=mo:
        raise SystemExit("Config changed during setup; no files were overwritten.")
    writes.update(open=encode(o) if o or oo is not None else None,
                  multi=encode(m) if m or mo is not None else None)
    install_transaction(writes)
    if remove:
        print("Unregistered. Restart MultiTool and reload OpenCode settings.")
    else:
        print("Installed. Start or restart MultiTool and reload OpenCode settings. Run install.ps1 -Doctor -Live to check.")

if __name__=="__main__": main()

