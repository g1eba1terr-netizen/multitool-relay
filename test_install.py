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
    good_profile=oc.read_bytes()
    bad_ref=read(oc)
    bad_ref['providers']['multitool-local']['settings']['apiKey']='{file:missing.key}'
    write(oc,bad_ref)
    assert 'key reference' in run('--doctor',ok=False)
    oc.write_bytes(good_profile)
    print('PASS doctor rejects a broken key reference before contacting the live bridge',flush=True)
    assert a['providers']['fake']['name']=='Other'
    assert len(read(multi)['plugin'])==2
    assert (root/'enabled').is_file() and (root/'widget.ps1').is_file()
    for module in ('widget.ps1', 'widget-icons.json', 'relay_sessions.py', 'relay_harness_overview.py','relay_t3_native.py','relay_antigravity.py','relay_antigravity_activity.py','relay_codex.py','relay_antigravity_quota.py','relay_opencode_quota.py'):
        assert (root/module).read_bytes()==(src/module).read_bytes()
    assert a['providers']['multitool-local']['models']['deepseek-v4.1-flash']['limit']=={'context':512000,'output':8192}
    for model in ('deepseek-v4-flash','gigachat-4','gigachat-4-moa'):
        assert a['providers']['multitool-local']['models'][model]['limit']=={'context':65536,'output':8192}
    print('PASS clean installation',flush=True)
    if len(sys.argv)>1:
        check_opencode_cli(Path(sys.argv[1]).resolve(strict=True),home,root,env)
    journal=(root/'rollback-local.json').read_bytes()
    run()
    assert (root/'rollback-local.json').read_bytes()==journal
    assert len(read(multi)['plugin'])==2
    print('PASS repeat installation without duplicate or new backup',flush=True)
    model = 'deepseek-v4.1-flash'
    a = read(oc)
    a['providers']['multitool-local']['models'][model]['limit']={'context':65536,'output':8192}
    write(oc,a)
    run()
    assert read(oc)['providers']['multitool-local']['models'][model]['limit']=={'context':512000,'output':8192}
    a = read(oc)
    a['providers']['multitool-local']['models'][model]['limit']={'context':128000,'output':8192}
    write(oc,a)
    run()
    assert read(oc)['providers']['multitool-local']['models'][model]['limit']=={'context':128000,'output':8192}
    print('PASS stock profile migration changes only V4.1 and preserves explicit context overrides',flush=True)
    a = read(oc)
    a['providers']['multitool-local']['models']['deepseek-v4.1-flash']['limit']={'context':524288,'input':516096,'output':8192}
    a['providers']['multitool-local']['models']['gigachat-4']['limit']={'context':180000,'input':171808,'output':8192}
    write(oc,a)
    (root/'bridge.py').write_text('# sample old module',encoding='utf8')
    icons=root/'widget-icons.json'
    icons.unlink()  # Previous versions did not include the icon bundle.
    old=oc.read_bytes()
    run()
    for m,n in [('deepseek-v4.1-flash',524288),('gigachat-4',180000)]:
        assert read(oc)['providers']['multitool-local']['models'][m]['limit']['context']==n
    assert icons.read_bytes()==(src/'widget-icons.json').read_bytes()
    print('PASS upgrade keeps local context and other providers',flush=True)
    run('--rollback')
    assert oc.read_bytes()==old and (root/'bridge.py').read_text()=='# sample old module'
    assert not icons.exists()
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
        'displayName':'OpenCode', 'driver':'opencode', 'enabled':True,
        'config':{'binaryPath':str(native_cli.resolve())},
        'environment':[opencode_cli.T3_RELAY_CLIENT],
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
    for name, environment, server, accepted in (
        ('MultiTool Relay (OpenCode)', [], None, True),
        ('OpenCode', [opencode_cli.T3_RELAY_CLIENT], None, True),
        ('OpenCode', [], None, False),
        ('OpenCode', [opencode_cli.T3_RELAY_CLIENT, {'name':'OPENCODE_CLIENT','value':'other'}], None, False),
        ('OpenCode', [opencode_cli.T3_RELAY_CLIENT], 'https://example.org', False),
        ('Other', [opencode_cli.T3_RELAY_CLIENT], None, False),
    ):
        entry={**native['multitool-opencode'], 'displayName':name, 'environment':environment}
        if server:
            entry['config']={**entry['config'], 'serverUrl':server}
        write(settings,{'providerInstances':{'codex':other,'multitool-opencode':entry}})
        before=settings.read_bytes()
        install_script('setup_t3.py',*native_args,ok=accepted)
        assert settings.read_bytes()==before
        install_script('setup_t3.py',*native_args,'--unregister',ok=accepted)
        if accepted:
            assert read(settings)['providerInstances']=={'codex':other}
        else:
            assert settings.read_bytes()==before
    print('PASS T3 OpenCode registration, both labels, removal and collision handling',flush=True)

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
    assert read(unified_settings)['providerInstances']['multitool-opencode']['displayName']=='OpenCode'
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
    assert t3_environment['OPENCODE_CLIENT']=='relay-t3'
    assert 'multitool-local' in read(private)['providers'] and oc.read_bytes()==open_before
    assert '-T3 -Doctor' in installer('-Doctor',ok=False)
    private_doc=read(private)
    private_doc['providers']['multitool-local']['models']['deepseek-v4.1-flash']['limit']={'context':262144,'input':253952,'output':8192}
    write(private,private_doc)
    installer('-T3','-Uninstall')
    assert read(root/'model-limits.json')['deepseek-v4.1-flash']['context']==262144
    installer('-Target','T3','-OpenCodeBinary',version_cli)
    assert read(private)['providers']['multitool-local']['models']['deepseek-v4.1-flash']['limit']['context']==262144
    # The active profile can be newer than model-limits.json from a previous uninstall.
    model_id='deepseek-v4.1-flash'
    migrated={'context':393216,'input':385024,'output':8192}
    private_doc=read(private)
    private_doc['providers']['multitool-local']['models'][model_id]['limit']=migrated
    write(private,private_doc)
    private_before=private.read_bytes()
    installer('-Target','Both','-OpenCodeBinary',version_cli)
    assert not private.exists() and 'multitool-local' in read(oc)['providers']
    assert read(oc)['providers']['multitool-local']['models'][model_id]['limit']==migrated
    run('--rollback')
    assert private.read_bytes()==private_before and oc.read_bytes()==open_before
    installer('-Target','Both','-OpenCodeBinary',version_cli)
    active=read(oc)
    current_limit={'context':524288,'input':516096,'output':8192}
    active['providers']['multitool-local']['models'][model_id]['limit']=current_limit
    write(oc,active)
    global_before=oc.read_bytes()
    installer('-Target','T3','-OpenCodeBinary',version_cli)
    assert oc.read_bytes()==global_before
    assert read(private)['providers']['multitool-local']['models'][model_id]['limit']==current_limit
    write(private,private_doc)
    installer('-Target','Both','-OpenCodeBinary',version_cli)
    assert read(oc)['providers']['multitool-local']['models'][model_id]['limit']==current_limit
    print('PASS T3 and Both migrate active limits, preserve destination overrides and undo migration',flush=True)
    installer('-Uninstall','-Purge')
    installer('-OpenCodeBinary',version_cli,selection='3\n')
    both=read(unified_settings)['providerInstances']['multitool-opencode']
    assert 'multitool-local' in read(oc)['providers'] and not private.exists()
    env_both={item['name']:item['value'] for item in both['environment']}
    assert len(both['environment'])==2 and set(env_both)=={'OPENCODE_CONFIG_CONTENT','OPENCODE_CLIENT'}
    assert json.loads(env_both['OPENCODE_CONFIG_CONTENT'])=={'plugins':['-opencode.browser']}
    assert env_both['OPENCODE_CLIENT']=='relay-t3'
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



    # A compatible Desktop binary outranks a PATH shim. An explicit selection
    # and working prior configuration both take precedence on upgrades.
    managed_root=home/'private'
    managed_cli=managed_root/'tools'/('opencode-'+opencode_cli.VERSION)/'opencode.exe'
    managed_cli.parent.mkdir(parents=True)
    managed_cli.write_bytes(b'demo managed')
    path_cli=home/'opencode-fixture.exe'
    path_cli.touch()
    with patch.object(opencode_cli.shutil,'which',return_value=str(path_cli)), \
            patch.object(opencode_cli,'is_opencode_2',side_effect=lambda p: p.is_file()), \
            patch.object(opencode_cli,'CLI_SHA256',opencode_cli.sha256(managed_cli)), \
            patch.object(opencode_cli,'desktop_cli_candidates',return_value=[new_cli]) as candidates:
        resolve=opencode_cli.resolve_opencode_cli
        # Hosted Windows runners may expose TEMP through an alias; check
        # file identity without requiring its display path to be identical.
        assert resolve(managed_root,previous=old_cli,explicit=path_cli).samefile(path_cli)
        assert resolve(managed_root,previous=old_cli).samefile(old_cli)
        assert resolve(managed_root).samefile(new_cli)
        candidates.return_value=[]
        assert resolve(managed_root).samefile(managed_cli)
        assert resolve(managed_root,allow_download=False).samefile(path_cli)
        managed_cli.write_bytes(b'demo modified')
        assert resolve(managed_root).samefile(path_cli)
    print('PASS OpenCode priority: explicit, previous, Desktop, verified T3 runtime, PATH fallback',flush=True)
