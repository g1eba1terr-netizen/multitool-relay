import json, os, subprocess, tempfile, sys
from pathlib import Path

src=Path(__file__).parent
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
        p=subprocess.run([sys.executable,str(src/'setup_global.py'),*args],env=env,capture_output=True,text=True,timeout=8)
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

