import hmac, json, os, subprocess, tempfile, sys, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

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

    def install_script(script,*args):
        result=subprocess.run([sys.executable,str(src/script),*map(str,args)],env=env,capture_output=True,text=True,timeout=20)
        assert result.returncode==0,(script,result.stdout,result.stderr)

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

