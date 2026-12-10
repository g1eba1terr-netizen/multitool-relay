import hmac, json, os, shutil, subprocess, tempfile, sys, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

import opencode_cli

src=Path(__file__).parent


def check_opencode_cli(cli, home, root, env):
    model = 'deepseek-v4-flash'
    expected_auth = 'Bearer ' + (root / 'local.key').read_text().strip()
    marker = 'BRIDGE-INSTALL-OK'
    authenticated_models = []

    class Completion(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            if self.path != '/v1/chat/completions':
                return self.send_error(404)
            if not hmac.compare_digest(self.headers.get('Authorization', ''), expected_auth):
                return self.send_error(401)
            request = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            authenticated_models.append(request.get('model'))
            self.send_response(200)
            self.send_header('Content-Type', 'text/event-stream')
            self.end_headers()
            for delta, finish in [({'role':'assistant','content':marker}, None), ({}, 'stop')]:
                chunk = {'id':'chatcmpl-install-test','object':'chat.completion.chunk','created':0,'model':model,
                         'choices':[{'index':0,'delta':delta,'finish_reason':finish}]}
                self.wfile.write(('data: ' + json.dumps(chunk) + '\n\n').encode())
            self.wfile.write(b'data: [DONE]\n\n')

    with ThreadingHTTPServer(('127.0.0.1', 0), Completion) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        project = home / 'open-project'
        project.mkdir()
        # Override only the endpoint in this test project. OpenCode loads the provider package,
        # model capabilities and key reference from the config written by the installer.
        override = {'providers':{'multitool-local':{'settings':{'baseURL':f'http://127.0.0.1:{server.server_port}/v1'}}},
                    'permission':{'*':'deny'}}
        (project / 'opencode.json').write_text(json.dumps(override), encoding='utf8')
        isolated = {**env, **{f'XDG_{kind.upper()}_HOME':str(home/kind) for kind in ('data','state','cache')}}
        try:
            response = subprocess.run([str(cli), '--standalone', 'run', '--archived', '--format', 'json',
                                       '--model', f'multitool-local/{model}', 'Reply with a short marker.'],
                                      cwd=project, env=isolated, capture_output=True, text=True, timeout=45)
        finally:
            server.shutdown()
            thread.join(2)
    events = [json.loads(line) for line in response.stdout.splitlines() if line.startswith('{')]
    errors = [event.get('error', {}).get('type') for event in events if event.get('type') == 'error']
    assert response.returncode == 0 and model in authenticated_models, (response.returncode, errors)
    assert any(event.get('part', {}).get('text') == marker for event in events), errors
    print('PASS OpenCode CLI routes the installed provider and resolves its local key reference', flush=True)


with tempfile.TemporaryDirectory(prefix="mt-r7-install-") as d:
    home=Path(d)
    oc=home/'cfg'/'opencode'/'opencode.json'
    multi=home/'.config'/'gigatool'/'opencode.json'
    root=home/'local'/'MultiToolOpenCodeBridgeGlobal'
    env={**os.environ,'USERPROFILE':d,'HOME':d,'XDG_CONFIG_HOME':str(home/'cfg'),'LOCALAPPDATA':str(home/'local')}
    oc.parent.mkdir(parents=True); multi.parent.mkdir(parents=True)
    write=lambda p,v:p.write_text(json.dumps(v),encoding='utf8')
    read=lambda p:json.loads(p.read_text(encoding='utf8'))
    write(oc,{'providers':{'fake':{'name':'Other'}}}); write(multi,{'plugin':['existing-plugin']})
    def run(*args,ok=True):
        p=subprocess.run([sys.executable,str(src/'setup_global.py'),*args],env=env,capture_output=True,text=True,timeout=100)
        assert (p.returncode==0)==ok,(args,p.returncode,p.stdout,p.stderr)
        return p.stdout+p.stderr
    base1=oc.read_bytes(); base2=multi.read_bytes()
    run()
    a=read(oc)
    assert len(a['providers']['multitool-local']['models'])==4
    assert a['providers']['fake']['name']=='Other'
    assert len(read(multi)['plugin'])==2
    assert (root/'enabled').is_file()
    print('PASS clean installation',flush=True)
    if len(sys.argv)>1:
        check_opencode_cli(Path(sys.argv[1]).resolve(strict=True),home,root,env)
    journal=(root/'rollback-local.json').read_bytes()
    run()
    assert (root/'rollback-local.json').read_bytes()==journal
    assert len(read(multi)['plugin'])==2
    print('PASS repeat installation without duplicate or new backup',flush=True)
    a['providers']['multitool-local']['models']['deepseek-v4.1-flash']['limit']={'context':524288,'input':516096,'output':8192}
    a['providers']['multitool-local']['models']['gigachat-4']['limit']={'context':180000,'input':171808,'output':8192}
    write(oc,a)
    (root/'bridge.py').write_text('# sample old module',encoding='utf8')
    old=oc.read_bytes()
    run()
    for m,n in [('deepseek-v4.1-flash',524288),('gigachat-4',180000)]:
        assert read(oc)['providers']['multitool-local']['models'][m]['limit']['context']==n
    print('PASS upgrade keeps local context and other providers',flush=True)
    run('--rollback')
    assert oc.read_bytes()==old and (root/'bridge.py').read_text()=='# sample old module'
    print('PASS rollback restores both config and previous module byte-for-byte',flush=True)
    run()
    a=read(oc);a['unrelated_later']=1;write(oc,a)
    before=oc.read_bytes()
    assert 'Nothing was overwritten' in run('--rollback',ok=False)
    assert oc.read_bytes()==before
    print('PASS rollback refuses to overwrite a subsequent user edit',flush=True)
    run('--uninstall')
    assert not (root/'enabled').exists() and 'multitool-local' not in read(oc)['providers']
    assert read(oc)['unrelated_later']==1 and read(multi)['plugin']==['existing-plugin']
    assert 'provider not installed' in run('--doctor',ok=False)
    print('PASS uninstall keeps unrelated config; doctor detects missing config',flush=True)
    a=read(oc);a['providers']['multitool-local']={'settings':{'baseURL':'http://other'} };write(oc,a)
    prior=oc.read_bytes()
    assert 'collision' in run(ok=False) and oc.read_bytes()==prior
    print('PASS installation refuses to overwrite unrelated provider',flush=True)

    project=home/'project'
    project.mkdir()
    acp=(home/'acp').resolve()
    t3=home/'t3'
    t3.mkdir()
    settings=t3/'settings.json'
    other={'driver':'codex','enabled':False}
    write(settings,{'providerInstances':{'codex':other}})

    def install_script(script,*args,ok=True,test_env=None):
        result=subprocess.run([sys.executable,str(src/script),*map(str,args)],env=test_env or env,
                              capture_output=True,text=True,timeout=20)
        assert (result.returncode==0)==ok,(script,result.stdout,result.stderr)
        return result.stdout+result.stderr

    acp_args=(project,'--runtime',acp,'--global-worker')
    t3_args=('--runtime',acp,'--settings',settings)
    install_script('setup_acp.py',*acp_args,'--read-only')
    assert not (project/'opencode.json').exists() and read(acp/'acp-runtime.json')['readOnly'] is True
    assert read(multi)['plugin']==['existing-plugin',(acp/'acp-worker.mjs').as_uri()]
    install_script('setup_t3.py',*t3_args)
    registered=read(settings)['providerInstances']
    assert registered['codex']==other
    assert registered['multitool-relay']['config']['commandArgs']==[str(acp/'acp-agent.mjs'),str(acp/'acp-runtime.json')]
    install_script('setup_t3.py',*t3_args)
    assert len(list(t3.glob('settings.json.relay-*.bak')))==1
    install_script('setup_t3.py',*t3_args,'--unregister')
    install_script('setup_acp.py',*acp_args,'--unregister')
    assert read(settings)['providerInstances']=={'codex':other} and read(multi)['plugin']==['existing-plugin']
    print('PASS T3 registration is scoped, repeatable and removable',flush=True)

    native_cli=home/'local'/'Programs'/'ai.opencode.desktop'/'resources'/'opencode-cli.exe'
    native_cli.parent.mkdir(parents=True)
    native_cli.touch()
    native_args=('--opencode','--settings',settings)
    install_script('setup_t3.py',*native_args,test_env={**env,'PATH':str(home)})
    native=read(settings)['providerInstances']
    assert native['codex']==other
    assert native['multitool-opencode']=={
        'displayName':'MultiTool Relay (OpenCode)', 'driver':'opencode', 'enabled':True,
        'config':{'binaryPath':str(native_cli.resolve())},
    }
    before=settings.read_bytes()
    backup_count=len(list(t3.glob('settings.json.relay-*.bak')))
    assert 'unchanged' in install_script('setup_t3.py',*native_args)
    assert settings.read_bytes()==before and len(list(t3.glob('settings.json.relay-*.bak')))==backup_count
    install_script('setup_t3.py',*native_args,'--unregister')
    assert read(settings)['providerInstances']=={'codex':other}
    write(settings,{'providerInstances':{'multitool-opencode':other}})
    conflict=settings.read_bytes()
    assert 'different registration' in install_script('setup_t3.py',*native_args,ok=False)
    assert settings.read_bytes()==conflict
    print('PASS T3 OpenCode registration, detection, idempotence, removal and collision handling',flush=True)

    t3_home=home/'t3-profile'
    unified_settings=t3_home/'userdata'/'settings.json'
    unified_settings.parent.mkdir(parents=True)
    env['T3CODE_HOME']=str(t3_home)
    write(oc,{'providers':{'fake':{'name':'Other'}}})
    write(unified_settings,{'providerInstances':{'codex':other,'multitool-opencode':other}})
    snapshot=[path.read_bytes() for path in (oc,multi,unified_settings)]
    version_cli=home/'OpenCode CLI.cmd'
    version_cli.write_text('@echo opencode v2.3.0\n',encoding='ascii')
    pwsh=shutil.which('pwsh') or shutil.which('powershell')

    def installer(*args,ok=True,selection=None):
        result=subprocess.run([pwsh,'-NoProfile','-File',str(src/'install.ps1'),*map(str,args)],
                              env=env,input=selection,capture_output=True,text=True,timeout=100)
        assert (result.returncode==0)==ok,(args,result.stdout,result.stderr)
        return result.stdout+result.stderr

    def unified(*args,ok=True):
        return installer('-T3',*args,ok=ok)

    assert 'different registration' in unified('-OpenCodeBinary',version_cli,ok=False)
    assert snapshot==[path.read_bytes() for path in (oc,multi,unified_settings)]
    write(unified_settings,{'providerInstances':{'codex':other},'otherSetting':True})
    assert 'OpenCode 2.0.18' in unified('-OpenCodeBinary',home/'missing.exe',ok=False)
    original=[path.read_bytes() for path in (oc,multi,unified_settings)]
    unified('-OpenCodeBinary',version_cli)
    after=[path.read_bytes() for path in (oc,multi,unified_settings)]
    assert read(unified_settings)['providerInstances']['multitool-opencode']['config']['binaryPath']==str(version_cli.resolve())
    assert read(unified_settings)['providerInstances']['codex']==other
    assert read(oc)['providers']['fake']['name']=='Other'
    assert read(multi)['plugin'][0]=='existing-plugin'
    assert 'unchanged' in unified('-OpenCodeBinary',version_cli)
    assert after==[path.read_bytes() for path in (oc,multi,unified_settings)]
    run('--rollback')
    assert original==[path.read_bytes() for path in (oc,multi,unified_settings)]
    unified('-OpenCodeBinary',version_cli)
    configured=read(oc)
    configured['providers']['multitool-local']['models']['gigachat-4']['limit']['context']=190000
    write(oc,configured)
    unified('-Uninstall')
    assert 'multitool-local' not in read(oc)['providers'] and not (root/'enabled').exists()
    assert read(unified_settings)=={'providerInstances':{'codex':other},'otherSetting':True}
    assert 'is missing' in unified('-Doctor',ok=False)
    unified('-OpenCodeBinary',version_cli)
    assert (root/'enabled').exists() and 'multitool-opencode' in read(unified_settings)['providerInstances']
    assert read(oc)['providers']['multitool-local']['models']['gigachat-4']['limit']['context']==190000
    print('PASS one PowerShell command installs, rolls back, removes and restores Relay in all three profiles',flush=True)

    legacy_runtime=root.parent/'MultiToolAcp'
    configured=read(unified_settings)
    configured['providerInstances']['multitool-relay']={
        'driver':'acpRegistry','displayName':'MultiTool Relay','enabled':True,
        'config':{'source':'local','commandArgs':[str(legacy_runtime/name)
                  for name in ('acp-agent.mjs','acp-runtime.json')]},
    }
    write(unified_settings,configured)
    assert 'Disabled the old direct ACP entry' in unified('-OpenCodeBinary',version_cli)
    configured=read(unified_settings)
    legacy=configured['providerInstances']['multitool-relay']
    assert legacy['displayName']=='MultiTool Relay (ACP)' and not legacy['enabled']
    legacy['enabled']=True
    write(unified_settings,configured)
    assert 'unchanged' in unified('-OpenCodeBinary',version_cli)
    assert read(unified_settings)['providerInstances']['multitool-relay']['enabled']
    configured['providerInstances'].pop('multitool-relay')
    write(unified_settings,configured)
    print('PASS legacy ACP is renamed and disabled once without blocking explicit opt-in',flush=True)

    cache=root/'tools'/'opencode-2.3.0'/'opencode.exe'
    cache.parent.mkdir(parents=True)
    cache.write_bytes(b'test managed CLI')
    history=t3_home/'userdata'/'history.db'
    history.write_bytes(b'test thread history')
    configured=read(unified_settings)
    configured['providerInstances']['custom']={'driver':'opencode','config':{'binaryPath':str(cache)}}
    write(unified_settings,configured)
    snapshot=[path.read_bytes() for path in (oc,multi,unified_settings)]
    assert 'Another T3 provider uses a binary' in installer('-Uninstall','-Purge',ok=False)
    assert (root/'enabled').is_file() and cache.is_file()
    assert snapshot==[path.read_bytes() for path in (oc,multi,unified_settings)]
    configured['providerInstances'].pop('custom')
    write(unified_settings,configured)
    env['T3CODE_HOME']=str(root/'separate-t3-profile')
    assert 'An application profile is inside' in installer('-Uninstall','-Purge',ok=False)
    env['T3CODE_HOME']=str(t3_home)
    assert cache.is_file() and (root/'enabled').is_file()
    installer('-Uninstall','-Purge')
    assert not root.exists()
    assert read(unified_settings)=={'providerInstances':{'codex':other},'otherSetting':True}
    assert read(oc)=={'providers':{'fake':{'name':'Other'}}}
    assert read(multi)=={'plugin':['existing-plugin']}
    assert version_cli.is_file() and history.read_bytes()==b'test thread history'
    installer('-Uninstall','-Purge')
    assert not root.exists()
    print('PASS complete cleanup removes only Relay data and unregisters both clients',flush=True)

    apps=Path(env['LOCALAPPDATA'])/'Programs'
    missing=installer('-Target','Both','-OpenCodeBinary',version_cli,ok=False)
    assert 'Install MultiTool Desktop' in missing and 'Install T3 Code Desktop' in missing
    assert not root.exists()
    multi_app=apps/'MultiTool'/'MultiTool.exe'
    multi_app.parent.mkdir(parents=True)
    multi_app.touch()
    assert 'OpenCode 2.0.18' in installer('-Target','OpenCode','-OpenCodeBinary',home/'missing.exe',ok=False)
    t3_before=unified_settings.read_bytes()
    menu=installer('-OpenCodeBinary',version_cli,selection='1\n')
    assert all(label in menu for label in ('OpenCode only','T3 Code only','OpenCode and T3 Code'))
    assert 'multitool-local' in read(oc)['providers'] and unified_settings.read_bytes()==t3_before
    installer('-Uninstall','-Purge')
    t3_app=apps/'t3code'/'T3 Code (Beta).exe'
    t3_app.parent.mkdir(parents=True)
    t3_app.touch()
    open_before=oc.read_bytes()
    installer('-OpenCodeBinary',version_cli,selection='2\n')
    t3_only=read(unified_settings)['providerInstances']['multitool-opencode']
    private=root/'t3-opencode.json'
    t3_environment={item['name']:item['value'] for item in t3_only['environment']}
    assert t3_environment['OPENCODE_CONFIG']==str(private)
    assert json.loads(t3_environment['OPENCODE_CONFIG_CONTENT'])=={'plugins':['-opencode.browser']}
    assert 'multitool-local' in read(private)['providers'] and oc.read_bytes()==open_before
    assert '-T3 -Doctor' in installer('-Doctor',ok=False)
    private_doc=read(private)
    private_doc['providers']['multitool-local']['models']['deepseek-v4.1-flash']['limit']={'context':262144,'input':253952,'output':8192}
    write(private,private_doc)
    installer('-T3','-Uninstall')
    assert read(root/'model-limits.json')['deepseek-v4.1-flash']['context']==262144
    installer('-Target','T3','-OpenCodeBinary',version_cli)
    assert read(private)['providers']['multitool-local']['models']['deepseek-v4.1-flash']['limit']['context']==262144
    # Switching from T3-only to Both removes the stale private t3-opencode.json
    installer('-Target','Both','-OpenCodeBinary',version_cli)
    assert not private.exists() and 'multitool-local' in read(oc)['providers']
    installer('-Uninstall','-Purge')
    installer('-OpenCodeBinary',version_cli,selection='3\n')
    both=read(unified_settings)['providerInstances']['multitool-opencode']
    assert 'multitool-local' in read(oc)['providers'] and not private.exists()
    assert [item['name'] for item in both['environment']]==['OPENCODE_CONFIG_CONTENT']
    installer('-Uninstall','-Purge')
    cmd_res=subprocess.run(['cmd.exe','/c',str(src/'install.cmd'),'-Target','Both','-OpenCodeBinary',str(version_cli)],
                           env=env,capture_output=True,text=True,timeout=100)
    assert cmd_res.returncode==0,(cmd_res.returncode,cmd_res.stdout,cmd_res.stderr)
    assert 'multitool-local' in read(oc)['providers'] and not private.exists()
    print('PASS interactive menu, dependency checks and isolated configuration for all three install targets',flush=True)

    archive=home/'test-cli.zip'
    with ZipFile(archive,'w') as fixture:
        fixture.writestr('opencode.exe',b'test CLI')
    managed=home/'managed'/'opencode.exe'
    with patch.multiple(opencode_cli,ARCHIVE_URL=archive.as_uri(),ARCHIVE_SIZE=archive.stat().st_size,
                        ARCHIVE_SHA256=opencode_cli.sha256(archive),CLI_SHA256=opencode_cli.hashlib.sha256(b'test CLI').hexdigest(),
                        is_opencode_2=lambda path:True):
        opencode_cli.install_pinned_cli(managed)
        assert managed.read_bytes()==b'test CLI'
        with patch.object(opencode_cli,'ARCHIVE_SHA256','0'*64):
            try:
                opencode_cli.install_pinned_cli(managed)
            except SystemExit as error:
                assert 'SHA-256' in str(error)
            else:
                raise AssertionError('Invalid archive hash was accepted')
        assert managed.read_bytes()==b'test CLI'
    print('PASS pinned OpenCode archive is verified before replacing the CLI',flush=True)

    roaming=home/'roaming'
    old_cli=roaming/'ai.opencode.desktop'/'cli'/'2.3.0-x64'/'opencode-cli.exe'
    new_cli=roaming/'ai.opencode.desktop'/'cli'/'2.5.1-x64'/'opencode-cli.exe'
    for candidate in (old_cli,new_cli):
        candidate.parent.mkdir(parents=True)
        candidate.touch()
    with patch.dict(os.environ,{'APPDATA':str(roaming),'LOCALAPPDATA':str(home/'empty-local')}), \
            patch.object(opencode_cli.shutil,'which',return_value=None), \
            patch.object(opencode_cli,'is_opencode_2',side_effect=lambda p: p.is_file()):
        picked=opencode_cli.resolve_opencode_cli(home/'no-managed',allow_download=False)
        assert picked==new_cli.resolve(),picked
    print('PASS OpenCode Desktop AppData CLI fallback selects newest compatible version',flush=True)

