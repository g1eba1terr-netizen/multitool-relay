"""Isolated Python entrypoint for the WPF Setup package."""
import json, os, shutil, socket, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import setup_global as relay
import opencode_cli as cli

def status(label,**data):
    print('RELAY:'+json.dumps(dict(label=label,**data),ensure_ascii=True),flush=True)

def installed_target():
    """Offer the current Relay registration on upgrade, not all installed apps."""
    if not (relay.root/'enabled').is_file():
        return None
    def config(slot):
        try:
            return relay.load(relay.targets[slot])[0]
        except (SystemExit,OSError):
            return {}
    global_relay=relay.owns_relay_provider(config('open'))
    private_relay=relay.owns_relay_provider(config('t3_open'))
    instances=config('t3').get('providerInstances')
    entry=instances.get(cli.OPENCODE_ID) if isinstance(instances,dict) else None
    if isinstance(entry,dict) and entry.get('enabled') is True and entry.get('driver')=='opencode':
        options=entry.get('config')
        environment=entry.get('environment',[])
        if not isinstance(options,dict) or options.get('serverUrl') or not isinstance(environment,list):
            return None
        overrides=[item.get('value') for item in environment if isinstance(item,dict)
                   and item.get('name')=='OPENCODE_CONFIG']
        marker=[item.get('value') for item in environment if isinstance(item,dict)
                and item.get('name')==cli.T3_RELAY_CLIENT['name']]
        if (entry.get('displayName')!=cli.LEGACY_OPENCODE_NAME and not
                (entry.get('displayName')==cli.OPENCODE_NAME and marker==[cli.T3_RELAY_CLIENT['value']])):
            return None
        if overrides==[str(relay.targets['t3_open'])] and private_relay:
            return 't3'
        if not overrides and global_relay:
            return 'both'
        return None
    return 'opencode' if global_relay else None


def detect():
    t3=relay.installed_desktop("t3code",("T3 Code.exe","T3 Code (Beta).exe","T3 Code (Alpha).exe","T3 Code (Nightly).exe"))
    desktop=relay.installed_desktop("ai.opencode.desktop",("OpenCode.exe","OpenCode Desktop.exe"))
    have_cli=any(p.is_file() for p in cli.desktop_cli_candidates()) or bool(shutil.which('opencode.exe') or shutil.which('opencode-cli.exe') or shutil.which('opencode2.exe'))
    cached=relay.root/'tools'/('opencode-'+cli.VERSION)/'opencode.exe'
    return dict(multi=relay.installed_desktop("MultiTool",("MultiTool.exe",)),t3=t3,desktop=desktop,
                cli=have_cli,cached=cached.is_file() and cli.sha256(cached)==cli.CLI_SHA256,
                installed=(relay.root/'enabled').is_file(),backup=relay.rollback_path.is_file(),exists=relay.root.exists(),
                guide=(HERE/'relay-windows-guide.html').is_file(),target=installed_target())

def run_relay(*args):
    sys.argv=['setup_global.py',*args]
    relay.main()

def copy_versioned(src,target):
    # A running bridge can still have its previous copy loaded. Never replace it.
    if target.parent.is_symlink() or target.parent.is_junction() or target.is_junction():
        raise SystemExit("The embedded Python location must not be a shortcut.")
    if target.exists():
        if target.is_symlink() or not target.is_dir() or any(
            not (target/f.name).is_file() or cli.sha256(f)!=cli.sha256(target/f.name)
            for f in src.iterdir() if f.is_file()):
            raise SystemExit('Embedded Python is inconsistent. Restore or remove the previous installation before retrying.')
        return
    target.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='relay-runtime-',dir=target.parent) as staging:
        folder=Path(staging)/'copy'
        shutil.copytree(src,folder)
        os.replace(folder,target)

def child(exe,*args,env=None):
    return subprocess.run([str(exe),'-I','-B','-u','-X','utf8',str(HERE/'host.py'),*args],env=env,cwd=HERE).returncode

def vendor_upgrade(vendor):
    # Retain the older extension for rollback and embedded Python for upgrades.
    # Source bytes come from the SHA-256-verified cp314 wheel. Do not replace
    # an existing module, and refuse to merge into a different package set.
    src=HERE/'vendor-r74'
    native=Path('rpds')/'rpds.cp314-win_amd64.pyd'
    for directory in (vendor,vendor/'rpds'):
        if not directory.is_dir() or directory.is_junction() or directory.is_symlink():
            raise SystemExit('Invalid Relay library directory. No program configuration was changed.')
    if (vendor/native).exists():
        if cli.sha256(vendor/native)!=cli.sha256(src/native):raise SystemExit('The existing rpds library does not match this version of Relay.')
        return
    if not all((vendor/item.name).is_dir() for item in src.glob('*.dist-info')) or not all(
            (vendor/item.relative_to(src)).is_file() and cli.sha256(item)==cli.sha256(vendor/item.relative_to(src))
            for item in src.rglob('*.py')):
        raise SystemExit('The installed library versions differ from the bundled ones. No program configuration was changed.')
    with tempfile.TemporaryDirectory(prefix='relay-upgrade-',dir=vendor) as work:
        pending=Path(work)/native.name
        shutil.copyfile(src/native,pending)
        os.rename(pending,vendor/native)


def check_health(py,root,env):
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0))
        port=sock.getsockname()[1]
    key=(root/'local.key').read_text(encoding='ascii').strip()
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    proc=subprocess.Popen([str(py),'-I','-B',str(root/'bridge.py'),'serve'],cwd=root,
                            env={**env,'MT_BRIDGE_PORT':str(port)},stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL)
    try:
        for _ in range(100):
            if proc.poll() is not None:raise RuntimeError('The sandbox bridge stopped unexpectedly')
            try:
                req=urllib.request.Request('http://127.0.0.1:'+str(port)+'/health',headers={'Authorization':'Bearer '+key})
                with opener.open(req,timeout=1) as result:doc=json.load(result)
            except OSError:
                time.sleep(.1)
                continue
            if doc.get('status')!='ok' or len(doc.get('models',[]))!=4:
                raise RuntimeError('Unexpected sandbox bridge health')
            return
        raise RuntimeError('Sandbox bridge health check timed out')
    finally:
        if proc.poll() is None:proc.terminate()
        proc.wait(timeout=5)


def install(mode,binary=None):
    if mode not in ('opencode','t3','both'):raise SystemExit('Unknown target.')
    if relay.root.exists():relay.check_purge_root()
    status('dependencies')
    if not binary:
        missing=relay.check_desktops(mode in ('both','t3'))
        if mode!='t3':
            try:binary=str(cli.resolve_opencode_cli(relay.root,allow_download=False))
            except SystemExit as exc:missing.append(str(exc))
        if missing:raise SystemExit('\n'.join(missing))
    # CPython is kept at a permanent path; setup_global records sys.executable.
    status('runtime')
    engine=relay.root/'tools'/'python-3.14.11-x64'
    copy_versioned(HERE/'python',engine)
    vendor=relay.root/'vendor-r74'
    if not vendor.exists():
        with tempfile.TemporaryDirectory(prefix='relay-libs-',dir=relay.root) as stage:
            target=Path(stage)/'vendor-r74'
            shutil.copytree(HERE/'vendor-r74',target)
            os.replace(target,vendor)
    else:vendor_upgrade(vendor)
    status('register')
    return child(engine/'python.exe','configure',mode,*([binary] if binary else []))

def configure(mode,binary=None):
    args=['--target',mode]
    if binary:args.extend(['--opencode-binary',binary])
    run_relay(*args)
    status('validate')
    config=relay.targets['t3_open'] if mode=='t3' else relay.oc
    provider=relay.load(config)[0]['providers'][relay.provider_id]
    runtime,_=relay.load(relay.targets['runtime'])
    names={'deepseek-v4.1-flash','deepseek-v4-flash','gigachat-4','gigachat-4-moa'}
    if (provider['settings'].get('apiKey')!=relay.relay_key_ref() or set(provider['models'])!=names or
          relay.plugin_uri not in relay.load(relay.mt)[0].get('plugin',[]) or
          runtime['python']!=sys.executable or not (relay.root/'enabled').is_file() or
          not (relay.root/'local.key').read_text(encoding='ascii').strip() or not all((HERE/n).read_bytes()==(relay.root/n).read_bytes() for n in relay.modules)):
        raise SystemExit('Relay files do not match the requested setup. Use rollback before trying again.')
    if mode!='opencode':
        entry=relay.load(relay.t3)[0]['providerInstances'][cli.OPENCODE_ID]
        variables={item['name']:item.get('value') for item in entry.get('environment',[])}
        if (not entry['enabled'] or entry['driver']!='opencode' or
               not Path(entry['config']['binaryPath']).is_file() or
               (mode=='t3' and variables.get('OPENCODE_CONFIG')!=str(config))):
            raise SystemExit('T3 configuration did not pass verification.')
    status('verified',target=mode)

def self_test():
    # Dedicated child environments. No live MultiTool, desktop profiles, registry or shortcuts.
    if not sys.flags.isolated or sys.version_info[:3]!=(3,14,11):raise RuntimeError('Wrong interpreter')
    if not (HERE/'python'/'LICENSE.txt').is_file():raise RuntimeError('Missing license.')
    with tempfile.TemporaryDirectory(prefix='Relay Setup QA ') as d:
        home=Path(d)
        env=dict(os.environ,HOME=d,USERPROFILE=d,LOCALAPPDATA=str(home/'local'),APPDATA=str(home/'roaming'),
                 XDG_CONFIG_HOME=str(home/'cfg'),T3CODE_HOME=str(home/'test-t3'))
        local=home/'local'
        root=local/'MultiToolOpenCodeBridgeGlobal'
        oc=home/'cfg'/'opencode'/'opencode.json'
        oc.parent.mkdir(parents=True)
        orig=b'{"providers":{"untouched":{"name":"Other"}}}'
        oc.write_bytes(orig)
        for rel in ('MultiTool/MultiTool.exe','t3code/T3 Code (Beta).exe'):
            app=local/'Programs'/rel
            app.parent.mkdir(parents=True)
            app.touch()
        binary=home/'OpenCode Test.cmd'
        binary.write_text('@echo opencode v2.5.1\n',encoding='ascii')
        def check(*args):
            if child(sys.executable,*args,env=env):raise RuntimeError('Sandbox setup step failed: '+args[0])
        check('install','t3',str(binary))
        private=root/'t3-opencode.json'
        if not private.is_file() or oc.read_bytes()!=orig:raise RuntimeError('Private profile unexpectedly changed global config')
        model=relay.V41_MODEL
        def limit(p,override=None):
            doc=json.loads(p.read_bytes())
            limits=doc['providers'][relay.provider_id]['models'][model]
            if override is not None:
                limits['limit']=override
                p.write_bytes(relay.encode(doc))
            return limits['limit']
        def probe(mode):
            result=subprocess.run([sys.executable,'-I','-B',str(HERE/'host.py'),'probe'],env=env,
                                  capture_output=True,text=True,timeout=15,check=True)
            line=next(line for line in result.stdout.splitlines() if line.startswith('RELAY:'))
            if json.loads(line[6:]).get('target')!=mode:raise RuntimeError('Wrong upgrade target: '+mode)
        probe('t3')
        limit(private,relay.LEGACY_V41_LIMIT)
        old_t3=(home/'test-t3'/'userdata'/'settings.json').read_bytes()
        check('install','t3',str(binary))
        if (limit(private)['context']!=relay.V41_STOCK_CONTEXT or oc.read_bytes()!=orig or
                old_t3!=(home/'test-t3'/'userdata'/'settings.json').read_bytes()):
            raise RuntimeError('Private T3 migration did not preserve the existing registration')
        cfg=root/'runtime.json'
        runtime=json.loads(cfg.read_bytes())
        runtime.update(parallel_requests=1,idle_timeout=137,request_deadline=900)
        cfg.write_bytes(relay.encode(runtime))
        native=root/'vendor-r74'/'rpds'/'rpds.cp314-win_amd64.pyd'
        older=native.with_name('rpds.cp313-win_amd64.pyd')
        native.unlink()
        older.write_bytes(b'previous ABI placeholder')
        check('install','both',str(binary))
        if older.read_bytes()!=b'previous ABI placeholder' or not native.is_file():raise RuntimeError('Interpreter upgrade did not retain the previous ABI')
        if (root/'t3-opencode.json').exists() or json.loads(cfg.read_bytes())!=runtime:raise RuntimeError('Upgrade did not retain runtime preferences')
        probe('both')
        journal=(root/'rollback-local.json').read_bytes()
        check('install','both',str(binary))
        if (root/'rollback-local.json').read_bytes()!=journal:raise RuntimeError('Repair changed the previous transaction')
        check('rollback')
        if oc.read_bytes()!=orig or not (root/'t3-opencode.json').exists():raise RuntimeError('Rollback did not restore the profiles')
        check('install','both',str(binary))
        limit(oc,relay.LEGACY_V41_LIMIT)
        check('install','both',str(binary))
        if limit(oc)['context']!=relay.V41_STOCK_CONTEXT:
            raise RuntimeError('Shared profile did not migrate')
        custom={'context':128000,'output':8192}
        limit(oc,custom)
        check('install','both',str(binary))
        if limit(oc)!=custom:raise RuntimeError('Shared profile custom limit was overwritten')
        check('install','t3',str(binary))
        limit(private,relay.LEGACY_V41_LIMIT)
        limit(oc,relay.LEGACY_V41_LIMIT)
        check('install','t3',str(binary))
        if any(limit(p)['context']!=relay.V41_STOCK_CONTEXT for p in (oc,private)):
            raise RuntimeError('Parallel desktop and private T3 profiles did not both migrate')
        check('install','both',str(binary))
        check('disable')
        if (root/'enabled').exists():raise RuntimeError('Disable failed')
        check('install','opencode',str(binary))
        if not (root/'enabled').is_file():raise RuntimeError('OpenCode installation failed')
        py=Path(json.loads(cfg.read_bytes())['python'])
        result=subprocess.run([str(py),'-I','-B','-c','import runpy,sys; runpy.run_path(sys.argv[1])',str(root/'bridge.py')],cwd=home,env=env)
        if result.returncode:raise RuntimeError('Installed bridge cannot import packaged dependencies')
        check_health(py,root,env)
        check('purge')
        if root.exists() or json.loads(oc.read_bytes())!=json.loads(orig):raise RuntimeError('Purge left managed files or changed an unrelated provider')
        status('selftest',ok=True,python='3.14.11',targets=['t3','both','opencode'],repair=True,rollback=True,disable=True,purge=True,bridgeImports=True,health=True,sideBySideABI=True,contextMigration=True)

def main(argv):
    mode=argv[0]
    if mode=='probe':status('probe',**detect())
    elif mode=='selftest':self_test()
    elif mode=='install':return install(*argv[1:])
    elif mode=='configure':configure(*argv[1:])
    elif mode=='disable':run_relay('--t3','--uninstall')
    elif mode=='rollback':run_relay('--rollback')
    elif mode=='purge':run_relay('--uninstall','--purge')
    else:raise SystemExit('Unsupported setup mode.')

if __name__=='__main__':
    try:sys.exit(main(sys.argv[1:]))
    except Exception as error:
        print(type(error).__name__+': '+str(error),file=sys.stderr)
        sys.exit(1)

