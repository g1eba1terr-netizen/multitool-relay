"""Build with 64-bit Windows, Python 3.11+ and the Windows .NET Framework 4 compiler."""
from pathlib import Path, PurePosixPath
from zipfile import ZipFile, ZIP_DEFLATED
import base64, hashlib, json, os, re, subprocess, sys, tempfile
from io import BytesIO

BASE=Path(__file__).resolve().parent
REPO=BASE.parent
PYTHON_SHA='52b9775fe08eb7344068fb2ea161482cd78fdccbbe921603271cd60aaaec5964'
FILES=('setup_global.py','opencode_cli.py','bridge.py','worker.mjs','engine.mjs','legacy-engine.mjs',
       'widget.ps1','widget-icons.json','relay_sessions.py','relay_harness_overview.py','relay_t3_native.py','relay_antigravity.py','relay_antigravity_activity.py','relay_codex.py','relay_antigravity_quota.py','relay_opencode_quota.py','LICENSE','THIRD_PARTY_NOTICES.md','requirements-lock.txt')

def digest(data):
    return hashlib.sha256(data).hexdigest()

def main(archive,out):
    if sys.version_info < (3,11):
        raise SystemExit('This build requires Python 3.11+; no Python is needed to run Setup.')
    setup_source=(BASE/'Setup.cs').read_text(encoding='utf-8-sig')
    widget_source=(REPO/'widget.ps1').read_text(encoding='utf-8-sig')
    tags=re.findall(r'AssemblyInformationalVersion\("([^"]+)"\)',setup_source)
    widget_tags=re.findall(r'private const string WidgetVersion="([^"]+)";',widget_source)
    if len(tags)!=1 or tags!=widget_tags:
        raise SystemExit('Setup and widget release versions must match before packaging.')
    compiler=Path(os.environ['WINDIR'])/'Microsoft.NET'/'Framework64'/'v4.0.30319'/'csc.exe'
    dist=Path(out).resolve()
    dist.mkdir(parents=True,exist_ok=True)
    py=Path(archive).read_bytes()
    if len(py)!=12663205 or digest(py)!=PYTHON_SHA:
        raise SystemExit('CPython 3.14.11 x64 embeddable certificate mismatch: wrong archive size or SHA-256.')
    with tempfile.TemporaryDirectory(prefix='Relay-build-') as folder:
        tmp=Path(folder)
        zpath=tmp/'Payload.zip'
        hashes={}
        with ZipFile(zpath,'w',compression=ZIP_DEFLATED,compresslevel=6) as z:
            def append(name,data):
                name=name.replace('\\','/')
                if ':' in name or '..' in PurePosixPath(name).parts or name.startswith('/') or name.lower() in hashes:
                    raise ValueError('Unexpected package path: '+name)
                hashes[name.lower()]=digest(data)
                z.writestr(name,data)
            for name in FILES:
                append(name,(REPO/name).read_bytes())
            append('host.py',(BASE/'host.py').read_bytes())
            append('PYTHON-NOTICE.txt',('MultiTool Relay bundles the official unmodified CPython 3.14.11 Windows x64 embeddable distribution.\r\n'
                'Python license: python/LICENSE.txt. Third-party library notices are included in vendor-r74/*.dist-info/.\r\n'
                'Source: https://www.python.org/downloads/release/python-31411/\r\nSHA256: '+PYTHON_SHA+'\r\n').encode())
            with ZipFile(BytesIO(py)) as source:
                for name in source.namelist():
                    if not name.endswith('/'):
                        append('python/'+name,source.read(name))
            lock=(REPO/'requirements-lock.txt').read_text()
            hashes_allowed=set(re.findall(r'sha256:([0-9a-f]{64})',lock))
            wheels=[]
            for whl in sorted((REPO/'wheelhouse').glob('*.whl')):
                if not whl.name.endswith(('-py3-none-any.whl','-cp314-cp314-win_amd64.whl')):
                    continue
                data=whl.read_bytes()
                if digest(data) not in hashes_allowed:raise SystemExit('Unverified wheel: '+whl.name)
                wheels.append(whl.name)
                with ZipFile(BytesIO(data)) as source:
                    for name in source.namelist():
                        if not name.endswith('/'):append('vendor-r74/'+name,source.read(name))
            if len(wheels)!=7:raise SystemExit('Expected 7 verified wheels for CPython 3.14.')
            if 'python/license.txt' not in hashes:raise SystemExit('Missing PSF license.')
            guide=REPO/'docs'/'relay-windows-guide.html'
            if guide.exists():
                html=guide.read_text(encoding='utf-8-sig')
                def inline(match):
                    image=(REPO/match[1]).resolve()
                    if not image.is_relative_to((REPO/'assets').resolve()):raise ValueError('Untrusted guide resource.')
                    return 'src="data:image/png;base64,'+base64.b64encode(image.read_bytes()).decode('ascii')+'"'
                html=re.sub(r'src="\.\./(assets/[^"?]+\.png)"',inline,html)
                if 'src="../' in html:raise SystemExit('Offline help still refers to local assets.')
                append('relay-windows-guide.html',html.encode('utf-8'))
            z.writestr('payload-manifest.json',json.dumps(hashes,sort_keys=True))
        payload_sha=digest(zpath.read_bytes())
        (tmp/'BuildInfo.cs').write_text('internal static class BuildInfo { public const string Digest = "' + payload_sha + '"; }\n', encoding='ascii')
        exe=dist/'MultiTool-Relay-Setup.exe'
        tmp_exe=tmp/exe.name
        refs=['System.dll','System.Xml.dll','System.Core.dll','System.Xaml.dll','System.Web.Extensions.dll','System.IO.Compression.dll','System.IO.Compression.FileSystem.dll','Microsoft.CSharp.dll']
        refs += [str(compiler.parent/'WPF'/ref) for ref in ('WindowsBase.dll','PresentationCore.dll','PresentationFramework.dll')]
        flags=[str(compiler),'/nologo','/target:winexe','/platform:x64','/optimize+','/codepage:65001','/out:'+str(tmp_exe),
               '/win32manifest:'+str(BASE/'app.manifest'),'/resource:'+str(zpath)+',Payload.zip',
               '/resource:'+str(BASE/'update-public-key.xml')+',UpdatePublic.xml',
               '/resource:'+str(BASE/'Wizard.xaml')+',Wizard.xaml','/resource:'+str(REPO/'assets'/'relay-windows-hero.png')+',Hero.png',
               '/resource:'+str(REPO/'assets'/'relay-logo.png')+',RelayIcon.png',
               '/win32icon:'+str(REPO/'assets'/'relay-setup.ico')]
        subprocess.run(flags+['/reference:'+v for v in refs]+[str(tmp/'BuildInfo.cs'),str(BASE/'Setup.cs'),str(BASE/'Update.cs')],check=True)
        os.replace(tmp_exe,exe)
        result={'exe':exe.name,'bytes':exe.stat().st_size,'sha256':digest(exe.read_bytes()),'payload':payload_sha,'files':hashes,
                'python_sha256':PYTHON_SHA,'wheels':wheels,'signed':False}
        (dist/'manifest.json').write_text(json.dumps(result,indent=2,sort_keys=True)+'\n',encoding='utf-8')
        (dist/(exe.name+'.sha256')).write_text(result['sha256']+'  '+exe.name+'\n',encoding='ascii')
        print(exe,exe.stat().st_size,result['sha256'])

if __name__=='__main__':
    main(*sys.argv[1:])

