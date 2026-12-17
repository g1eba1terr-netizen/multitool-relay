"""Offline Windows integration tests for both real Setup.Main updater commands.
Builds isolated copies of Setup with a temporary, in-memory signing key. Only
external I/O (GitHub, application process discovery, profile paths) and injected
crashes are substituted. No production trust key, registry value or host is used.
"""
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
from contextlib import contextmanager
import base64
import hashlib
import json
import os
import re
import socket
import subprocess
import tempfile
import uuid

HERE = Path(__file__).resolve().parent
ASSET = "MultiTool-Relay-Setup.exe"
MODS = ("worker.mjs", "engine.mjs", "legacy-engine.mjs", "bridge.py",
        "widget.ps1", "widget-icons.json", "relay_sessions.py", "relay_harness_overview.py","relay_t3_native.py","relay_antigravity.py","relay_antigravity_activity.py","relay_codex.py","relay_antigravity_quota.py","relay_opencode_quota.py")
EXTRAS = ("LICENSE", "THIRD_PARTY_NOTICES.md", "PYTHON-NOTICE.txt", "relay-windows-guide.html")
OLD, NEW = "v0.1.0-beta.11", "v0.1.0-beta.12"


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


@contextmanager
def ephemeral_signer(folder):
    signer = folder / 'fixture-sign.ps1'
    signer.write_text(r"""
$ErrorActionPreference='Stop'
$csp=New-Object Security.Cryptography.CspParameters 24
$csp.Flags=[Security.Cryptography.CspProviderFlags]::CreateEphemeralKey
$k=New-Object Security.Cryptography.RSACryptoServiceProvider 3072,$csp
$k.PersistKeyInCsp=$false
try{
    [Console]::WriteLine($k.ToXmlString($false))
    while(($s=[Console]::ReadLine()) -ne $null){
        $raw=[Convert]::FromBase64String($s)
        $doc=[Text.Encoding]::UTF8.GetString($raw)|ConvertFrom-Json
        if($doc.psobject.Properties.Count -and !$doc.url){
            $data=[ordered]@{schema=$doc.schema;product=$doc.product;tag=$doc.tag;asset=$doc.asset;size=[long]$doc.size;sha256=$doc.sha256}
            $canonical=($data|ConvertTo-Json -Compress)+[char]10
            if([Text.Encoding]::UTF8.GetString($raw) -cne $canonical){throw "Signer format mismatch"}
            $raw=[Text.Encoding]::UTF8.GetBytes($canonical)
        }
        $sig=$k.SignData($raw,[Security.Cryptography.CryptoConfig]::MapNameToOID('SHA256'))
        [Console]::WriteLine([Convert]::ToBase64String($sig))
    }
}finally{$k.Dispose()}
""", encoding="ascii")
    ps = Path(os.environ['WINDIR']) / 'System32/WindowsPowerShell/v1.0/powershell.exe'
    with subprocess.Popen([str(ps), '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-File', str(signer)],
                          creationflags=subprocess.CREATE_NO_WINDOW, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
        try:
            key = proc.stdout.readline().strip()
            assert key.startswith(b"<RSAKeyValue>")
            (folder / 'pub.xml').write_bytes(key)

            def sign(data):
                proc.stdin.write(base64.b64encode(data) + b"\n")
                proc.stdin.flush()
                sig = base64.b64decode(proc.stdout.readline().strip(), validate=True)
                assert len(sig) == 384
                return sig
            yield sign
        finally:
            proc.stdin.close()
            proc.wait(timeout=10)


def fixture(folder, tag, dependencies=b"runtime", pin=None, payload_overrides=None, stock=None):
    compiler = Path(os.environ["WINDIR"]) / 'Microsoft.NET/Framework64/v4.0.30319/csc.exe'
    directory = folder / ('compile-' + uuid.uuid4().hex)
    directory.mkdir()
    source, update = stock or tuple((HERE/name).read_text(encoding="utf-8-sig") for name in ("Setup.cs","Update.cs"))
    # Child Setup.Main is real, and opens only for the incompatible path.
    # Replace the interactive body in the sandbox so unattended CI needs no clicks.
    entry='public static int Main(string[] args){'
    assert entry in source
    source=source.replace(entry,entry+r"""
        if(args.Length==1 && args[0]=="--consent-update"){
            File.WriteAllText(IOPath.Combine(Root,"consent-started"),App.Location);
            return 0; // fake safe cancellation, no files or processes changed
        }
        if(args.Length==0){
            // Publish a complete path before the parent observes the marker.
            string marker=IOPath.Combine(Root,"handoff-started");
            string ready=marker+"."+Guid.NewGuid().ToString("N");
            File.WriteAllText(ready,App.Location);
            if(File.Exists(marker)) File.Replace(ready,marker,null);
            else File.Move(ready,marker);
            for(int n=0;n<200 && !File.Exists(IOPath.Combine(Root,"handoff-close"));n++)
                Thread.Sleep(50);
            return 0;
        }""")
    ver=tag.split("-beta.")
    file_ver=ver[0][1:]+"."+(ver[1] if len(ver)==2 else "0")
    source=re.sub(r'AssemblyFileVersion\(".*?"\)', 'AssemblyFileVersion("'+file_ver+'")', source)
    uid = sha(os.fsencode(str(folder.resolve())))[:32]
    source = source.replace('Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData)',
                            '@"'+str(folder / "local")+'"')
    source = re.sub(r'const string UninstallKey=.*?;', 'const string UninstallKey="RelayTest'+uid+'";', source)
    source = re.sub(r'AssemblyInformationalVersion\(".*?"\)', 'AssemblyInformationalVersion("'+tag[1:]+'")', source)
    update = update.replace('@"Local\\MultiToolRelay.Setup"', '@"Local\\RelaySandbox'+uid+'"')
    update = update.replace('@"Local\\MultiToolRelay.ClickWizard"', '@"Local\\RelayClickSandbox'+uid+'"')
    update = update.replace('static bool ClientsClosed(){', r"""
    static bool ClientsClosed(){return !File.Exists(Path.Combine(Root,"client-running"));}
    static bool OriginalClientsClosed(){""")
    # Drive the exact WPF click handler's worker in a sandbox with the same
    # wizard mutex. The real package never recognizes these fixture verbs.
    source=source.replace(entry,entry+r"""
        if(args.Length==3 && args[0]=="--fixture-wizard-widget"){
            bool mine;
            using(var gate=new Mutex(true,@"Local\MultiToolRelay.Setup",out mine)){
                if(!mine)return 3;
                return TrySignedWizardWidgetUpdate(args[1],args[2]);
            }
        }
        if(args.Length==1 && args[0]=="--fixture-old-widget"){
            bool owned;
            using(var m=new Mutex(true,@"Local\MultiToolRelayWidget",out owned))
            using(var stop=new EventWaitHandle(false,EventResetMode.ManualReset,@"Local\MultiToolRelayWidget.Stop")){
                if(!owned)return 1;
                File.WriteAllText(IOPath.Combine(Root,"restart-order"),"old window\n");
                if(!stop.WaitOne(12000))return 2;
                File.AppendAllText(IOPath.Combine(Root,"restart-order"),"old stopped\n");
                m.ReleaseMutex();return 0;
            }
        }
        if(args.Length==1 && args[0]=="--fixture-restart-widget")return RestartOpenWidget()?4:5;
        if(args.Length==1 && args[0]=="--fixture-new-widget"){
            bool owned;
            using(var m=new Mutex(true,@"Local\MultiToolRelayWidget",out owned))
            using(var stop=new EventWaitHandle(false,EventResetMode.ManualReset,@"Local\MultiToolRelayWidget.Stop")){
                if(!owned)return 1;
                File.WriteAllText(IOPath.Combine(Root,"new-widget-pid"),Proc.GetCurrentProcess().Id.ToString());
                File.AppendAllText(IOPath.Combine(Root,"restart-order"),"new window\n");
                for(int n=0;n<200 && !File.Exists(IOPath.Combine(Root,"new-widget-finish"));n++)Thread.Sleep(25);
                m.ReleaseMutex();return 0;
            }
        }""")
    if "    static PrivateChild StartWidget(){" in source:
        source=source.replace('    static PrivateChild StartWidget(){',r"""
    static PrivateChild StartWidget(){
        return StartPrivateProcess(App.Location,"--fixture-new-widget",Root);
    }
    static PrivateChild OriginalStartWidget(){""")
        source=source.replace(entry,entry+r"""
        if(args.Length==1 && args[0]=="--fixture-spawn-private"){
            using(var child=StartPrivateProcess(App.Location,"--fixture-lingering-gui",Root)){
                for(int n=0;n<200 && !File.Exists(IOPath.Combine(Root,"pipe-child-pid"));n++)
                    Thread.Sleep(25);
                if(child.HasExited || !File.Exists(IOPath.Combine(Root,"pipe-child-pid")))return 1;
                byte[] handoff=Encoding.UTF8.GetBytes("{\"handoff\":\""+TagOf(App)+"\"}\n");
                using(var stdout=Console.OpenStandardOutput())stdout.Write(handoff,0,handoff.Length);
            }
            return 7;
        }
        if(args.Length==1 && args[0]=="--fixture-lingering-gui"){
            File.WriteAllText(IOPath.Combine(Root,"pipe-child-pid"),Proc.GetCurrentProcess().Id.ToString());
            for(int n=0;n<1200 && !File.Exists(IOPath.Combine(Root,"pipe-child-done"));n++)Thread.Sleep(25);
            return 0;
        }""")
    else:
        source=source.replace('    static Proc StartWidget(){',r"""
    static Proc StartWidget(){
        return Proc.Start(new ProcessStartInfo(App.Location,"--fixture-new-widget"){UseShellExecute=false});
    }
    static Proc OriginalStartWidget(){""")
    source=source.replace('catch(Exception){return 1;}',
        'catch(Exception error){File.WriteAllText(Path.Combine(Root,"last-error.txt"),error.ToString());return 1;}')
    source=source.replace("MultiToolRelayWidget","RelayWidgetSandbox"+uid)
    source=source.replace("MultiToolRelay.Setup","RelaySandbox"+uid)
    source=source.replace("static ClientWindow VerifiedIdleBridgeOwner(int port){",r"""
    static ClientWindow VerifiedIdleBridgeOwner(int port){
        if(!File.Exists(Path.Combine(Root,"proved-owner")) || RelayListenerPid(port)==0)return null;
        try{
            RequireIdleQueue(port,true);
            return new ClientWindow{Name="MultiTool",Executable="fake-verified",Started=100,Handle=new IntPtr(100),Id=100};
        }catch(Exception){return null;}
    }
    static ClientWindow OriginalVerifiedIdleBridgeOwner(int port){""")
    # Compile an offline transport in the temporary test assembly only. Never
    # expose a trust-pin or URL override in a production package.
    update = update.replace('static byte[] Download(string url,int limit){', r"""
    static byte[] Download(string url,int limit){
        Require(!Cdn(new Uri("http://release-assets.githubusercontent.com/")) &&
                !Cdn(new Uri("https://release-assets.githubusercontent.com.attacker.invalid/")) &&
                !Cdn(new Uri("https://invalid@objects.githubusercontent.com/")) &&
                Cdn(new Uri("https://release-assets.githubusercontent.com/file?signature=1")));
        var file=url=="https://api.github.com/repos/"+Repository+"/releases?per_page=20"
            ?"releases.json":Path.GetFileName(new Uri(url).AbsolutePath);
        if(file!="releases.json"){
            string path="https://github.com/"+Repository+"/releases/download/";
            Require(url.StartsWith(path,StringComparison.Ordinal));
            Require(ReleaseVersion(url.Substring(path.Length).Split('/')[0])!=null);
        }
        var data=Data(Path.Combine(Root,"fixture",file),limit);
        if(file==UpdateAsset && File.Exists(Path.Combine(Root,"just-disabled")))
            File.WriteAllText(Path.Combine(Root,"widget-prefs.json"),"{}");
        return data;
    }
    static byte[] OriginalDownload(string url,int limit){""")
    update = update.replace('File.Replace(Path.Combine(staging,name+".new"),target,Path.Combine(staging,name+".old"));',
                            r"""
                if(name=="widget-icons.json"){
                    if(File.Exists(Path.Combine(Root,"disk-fault")))throw new IOException("injected write error");
                    if(File.Exists(Path.Combine(Root,"power-cut")))Environment.Exit(89);
                    using(var peer=new Socket(AddressFamily.InterNetwork,SocketType.Stream,ProtocolType.Tcp)){
                        bool blocked=false;
                        try{peer.ExclusiveAddressUse=true;peer.Bind(new IPEndPoint(IPAddress.Loopback,reservedPort));}
                        catch(SocketException){blocked=true;}
                        Require(blocked);
                    }
                }
                File.Replace(Path.Combine(staging,name+".new"),target,Path.Combine(staging,name+".old"));""")
    update = update.replace("if(name==UpdateAsset)CheckApplyEligibility(explicitClick,reservedPort,explicitClick);",r"""
                if(name==UpdateAsset){
                    if(File.Exists(Path.Combine(Root,"late-client")))
                        File.WriteAllText(Path.Combine(Root,"client-running"),"");
                    CheckApplyEligibility(explicitClick,reservedPort,explicitClick);
                }""")
    update = update.replace("try{CleanTransaction();}catch(IOException){}catch(UnauthorizedAccessException){}",
        'if(!File.Exists(Path.Combine(Root,"keep-committed"))){try{CleanTransaction();}catch(IOException){}catch(UnauthorizedAccessException){}}')
    update = update.replace('}catch(Exception){return 1;}',
        '}catch(Exception error){File.WriteAllText(Path.Combine(Root,"last-error.txt"),error.ToString());return 1;}')
    assert 'OriginalDownload' in update and 'OriginalClientsClosed' in update and 'injected write error' in update
    assert str(folder / "local") in source and 'RelayTest' in source and 'RelaySandbox' in update
    (directory / "Setup.cs").write_text(source, encoding="utf-8")
    (directory / "Update.cs").write_text(update, encoding="utf-8")
    payload = {name: ((tag if name in EXTRAS or name in {"widget.ps1","widget-icons.json","relay_sessions.py"} else "unchanged") + ":" + name).encode() for name in MODS + EXTRAS}
    if dependencies==b"new bridge":
        payload["bridge.py"]=dependencies
        dependencies=b"runtime"
    payload['python/python.exe'] = dependencies
    payload.update(payload_overrides or {})
    payload['payload-manifest.json'] = json.dumps({k.lower(): sha(v) for k, v in payload.items()}).encode()
    with ZipFile(directory / 'payload.zip', 'w', ZIP_DEFLATED) as z:
        for n, data in payload.items():
            z.writestr(n, data)
    (directory / 'BuildInfo.cs').write_text('static class BuildInfo {public const string Digest="' +
        sha((directory / 'payload.zip').read_bytes()) + '";}', encoding="ascii")
    refs = ['System.dll', 'System.Core.dll', 'System.Xml.dll', 'System.Xaml.dll', 'System.Web.Extensions.dll',
            'System.IO.Compression.dll', 'System.IO.Compression.FileSystem.dll', 'Microsoft.CSharp.dll']
    refs += [str(compiler.parent / 'WPF' / f) for f in ('WindowsBase.dll', 'PresentationCore.dll', 'PresentationFramework.dll')]
    args = [str(compiler), '/nologo', '/target:winexe', '/platform:x64', '/optimize+', '/codepage:65001',
            '/out:' + ASSET, '/resource:payload.zip,Payload.zip', '/resource:' + str(pin or folder/'pub.xml')+',UpdatePublic.xml',
            '/win32manifest:' + str(HERE / 'app.manifest')]
    subprocess.run(args + ['/reference:'+item for item in refs] + ['BuildInfo.cs', 'Setup.cs', 'Update.cs'],
                   cwd=directory, check=True, timeout=45, creationflags=subprocess.CREATE_NO_WINDOW)
    return (directory / ASSET).read_bytes(), payload


def run(folder, sign):
    root = folder / 'local/MultiToolOpenCodeBridgeGlobal'
    wizard = root / 'Setup'
    wizard.mkdir(parents=True)
    remote = root / 'fixture'
    remote.mkdir()
    installed = wizard / ASSET
    old_binary, old = fixture(folder, OLD)
    new_binary, new = fixture(folder, NEW)
    installed.write_bytes(old_binary)
    for name, data in old.items():
        if name in MODS:
            (root / name).write_bytes(data)
        elif name in EXTRAS + ('payload-manifest.json',):
            (wizard / name).write_bytes(data)
    (root / 'rollback-local.json').write_bytes(b'{}')
    preferences = root / 'widget-prefs.json'
    consent = b'{"autoUpdate":true,"lang":"ru","seen":{"id":51}}'
    preferences.write_bytes(b'{"autoUpdate":false}')
    (root / 'enabled').write_bytes(b'')
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        port = s.getsockname()[1]
    preserved = {'runtime.json': json.dumps(dict(port=port, parallel_requests=1)).encode(),
                 'local.key': b'fixture-only', 'history.json': b'remember me', 'model-limits.json': b'{"kept":true}'}
    for name, data in preserved.items():
        (root / name).write_bytes(data)

    def publish(tag=NEW, binary=new_binary, **fields):
        records = [dict(tag_name=tag, prerelease='-beta.' in tag, draft=False),
                   dict(tag_name="v10.0.0", prerelease=False, draft=True)]
        (remote / 'releases.json').write_text(json.dumps(records), encoding='utf-8')
        doc = dict(schema=1, product='multitool-relay', tag=tag, asset=ASSET, size=len(binary), sha256=sha(binary))
        doc.update(fields)
        raw = json.dumps(doc, separators=(',', ':')).encode()+b"\n"
        (remote / 'relay-update.json').write_bytes(raw)
        (remote / 'relay-update.json.sig').write_bytes(sign(raw))
        (remote / ASSET).write_bytes(binary)
        return raw

    def invoke(expected, check_old=True, tag=None, dialog=True):
        args=["--auto-update"] if tag is None else ["--install-update",tag]+(["--allow-dialog"] if dialog else [])
        proc = subprocess.run([str(installed), *args], cwd=root, timeout=20,
                              creationflags=subprocess.CREATE_NO_WINDOW)
        error = root / 'last-error.txt'
        assert proc.returncode == expected, (proc.returncode, expected, error.read_text('utf-8-sig') if error.exists() else '')
        if error.exists():
            error.unlink()
        if check_old:
            assert installed.read_bytes() == old_binary
            assert all((root / n).read_bytes()==old[n] for n in MODS)
            assert (root / 'rollback-local.json').read_bytes() == b'{}'
        assert all((root / n).read_bytes()==v for n,v in preserved.items())

    def check(expected, current=OLD, latest=NEW, executable=installed):
        # Snapshot the entire isolated install, including the updater journal,
        # before/after every check: no writes, cleanup or implicit opt-in.
        def snapshot():
            return {item.relative_to(root):(sha(item.read_bytes()),item.stat().st_mtime_ns)
                    for item in root.rglob('*') if item.is_file()}
        before = snapshot()
        proc = subprocess.run([str(executable), "--check-update"], cwd=root, timeout=20,
                              capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
        assert proc.returncode == expected, (expected, proc.returncode, proc.stdout, proc.stderr)
        assert snapshot() == before, 'read-only check changed profile'
        assert not proc.stderr
        if expected==1:
            assert not proc.stdout
            return
        status={0:'current',5:'manual',6:'available'}[expected]
        message=dict(current=current,latest=(current if not expected else latest),applicability=status)
        assert len(proc.stdout)<=256
        assert proc.stdout==json.dumps(message,separators=(',',':')).encode('ascii')+b'\n',proc.stdout

    # Run checks with no installer asset in the feed, consent off, active clients
    # and an occupied bridge socket. All these must still allow notifications.
    check(1)
    (remote/'releases.json').write_bytes(b'[]')
    check(1)
    publish()
    (remote / ASSET).unlink()
    (root / 'client-running').touch()
    with socket.socket() as bound:
        bound.bind(('127.0.0.1',port))
        bound.listen()
        check(6)
    (root / 'client-running').unlink()
    misplaced=folder/'Standalone.exe'
    misplaced.write_bytes(old_binary)
    check(1,executable=misplaced)
    invoke(2)
    print("PASS --check-update: authenticated JSON, no EXE download, no writes, busy and disabled")
    preferences.write_bytes(consent)
    (root / "enabled").unlink()
    invoke(2)
    (root / "enabled").write_bytes(b"")
    with socket.socket() as bound:
        bound.bind(("127.0.0.1", port))
        bound.listen()
        publish()
        invoke(3)
    for tag in [OLD, "v0.1.0-beta.8", "v0.0.9", "v0.1.0-beta.011", "v0.1.0-beta.10/../other"]:
        publish(tag)
        invoke(0)
    print("PASS opt-in, disabled installation, bridge port lease, version/downgrade gates")
    publish(OLD)
    (remote / "relay-update.json.sig").unlink()
    check(0)
    raw = publish()
    (remote / "relay-update.json.sig").write_bytes(os.urandom(384))
    check(1)
    invoke(1)
    (remote / "relay-update.json.sig").write_bytes(sign(raw))
    (remote / "relay-update.json").write_bytes(raw+b" ")
    check(1)
    invoke(1)
    publish()
    (remote / ASSET).write_bytes(new_binary[:-1])
    invoke(1)
    (remote / ASSET).write_bytes(new_binary[:-1]+bytes([new_binary[-1]^1]))
    invoke(1)
    publish(url="https://invalid.example/")
    check(1)
    invoke(1)
    publish(asset="foreign.exe")
    check(1)
    invoke(1)
    publish(size=134217729)
    check(1)
    invoke(1)
    publish("v0.1.0-beta.13", new_binary)
    invoke(1)
    (folder / 'other-pin.xml').write_bytes(b"other key")
    wrong_pin, _ = fixture(folder, NEW, pin=folder / 'other-pin.xml')
    publish(binary=wrong_pin)
    invoke(1)
    print("PASS altered signatures, manifest, package, size, name, unexpected fields, PE tag and pin")
    incompatible, _ = fixture(folder, NEW, dependencies=b'new ABI')
    publish(binary=incompatible)
    check(6)  # a signed manifest is not a compatibility guarantee
    invoke(5)
    incompatible, _ = fixture(folder, NEW, dependencies=b"new bridge")
    publish(binary=incompatible)
    invoke(5)
    publish()
    (root / 'just-disabled').touch()
    invoke(2)
    (root / 'just-disabled').unlink()
    preferences.write_bytes(consent)
    (root / 'worker.mjs').write_text("locally modified", encoding='ascii')
    check(5)
    invoke(5, False)
    assert (root / 'worker.mjs').read_bytes()==b'locally modified'
    (root / 'worker.mjs').write_bytes(old['worker.mjs'])
    (root / 'disk-fault').touch()
    invoke(1)
    (root / 'disk-fault').unlink()
    (root / 'power-cut').touch()
    invoke(89, False)
    (root / 'power-cut').unlink()
    assert (wizard / "AutoUpdate.pending/intent.json").is_file()
    assert (root / "widget.ps1").read_bytes()==new['widget.ps1']
    check(5)  # partial replacement detected; query must not attempt recovery
    invoke(3)
    assert not (wizard / 'AutoUpdate.pending').exists()
    print("PASS changed dependencies, withdrawn consent, local edits, disk failure and crash recovery")
    # A helper/client present does not use these particular UI files. It must
    # not block a signed compatible update while the actual Relay port is free.
    (root/"client-running").touch()
    invoke(4, False)
    assert (root/"client-running").is_file()
    (root/"client-running").unlink()
    assert installed.read_bytes() == new_binary and preferences.read_bytes()==consent
    assert all((root / n).read_bytes()==new[n] for n in MODS)
    assert all((wizard / n).read_bytes()==new[n] for n in EXTRAS)
    journal = json.loads((root / 'rollback-local.json').read_bytes())
    for n, item in journal.items():
        assert n in MODS and item["after"]==sha(new[n]) and base64.b64decode(item['old'])==old[n]
        assert Path(item["path"])==root/n
    assert 'widget.ps1' in journal
    if (wizard / "AutoUpdate.pending").exists():
        invoke(3,False)
    invoke(0, False)
    stable, _ = fixture(folder,"v0.1.0")
    publish("v0.1.0",stable)
    check(6,NEW,'v0.1.0')
    invoke(4,False)
    assert installed.read_bytes()==stable
    if (wizard / "AutoUpdate.pending").exists():
        invoke(3,False)
    publish("v0.2.0-beta.1",new_binary)
    check(0,'v0.1.0')
    invoke(0, False)
    assert installed.read_bytes()==stable and preferences.read_bytes()==consent
    print("PASS compatible background updates; stable rejects later betas and preserves preferences/limits/history/key")

    # Fresh isolated .11 installation. Do not reset our installer path until
    # the previous process exits; a mapped executable may keep its backup busy.
    assert not (wizard / "AutoUpdate.pending").exists()
    installed.write_bytes(old_binary)
    for name in MODS:
        (root / name).write_bytes(old[name])
    for name in EXTRAS + ("payload-manifest.json",):
        (wizard / name).write_bytes(old[name])
    original_journal=b'{"t3":{"before":"keep this previous configuration backup"}}'
    (root / "rollback-local.json").write_bytes(original_journal)
    off=b'{"autoUpdate":false, "history":"keep exact bytes"}\n'
    preferences.write_bytes(off)
    publish()
    invoke(2,False)
    invoke(0,False,tag=OLD)
    invoke(1,False,tag="v0.1.0-beta.10")
    invoke(1,False,tag="v0.1.0-beta.012")
    (root / "enabled").unlink()
    invoke(2,False,tag=NEW)
    (root / "enabled").touch()
    with socket.socket() as bound:
        bound.bind(("127.0.0.1",port))
        bound.listen()
        invoke(3,False,tag=NEW)
    raw=publish()
    (remote / "relay-update.json.sig").write_bytes(os.urandom(384))
    invoke(1,False,tag=NEW)
    (remote / "relay-update.json.sig").write_bytes(sign(raw))
    (remote / ASSET).write_bytes(new_binary[:-1])
    invoke(1,False,tag=NEW)
    publish("v0.1.0-beta.13",new_binary)
    invoke(1,False,tag="v0.1.0-beta.13")  # Win32 tag must match requested signed tag
    publish()
    (remote/'releases.json').write_text(json.dumps([
        dict(tag_name="v0.1.0-beta.99",prerelease=True,draft=False),
        dict(tag_name=NEW,prerelease=True,draft=False)]),encoding='utf-8')
    (root / "power-cut").touch()
    invoke(89,False,tag=NEW)
    (root / "power-cut").unlink()
    assert installed.read_bytes()==old_binary
    assert (wizard/"AutoUpdate.pending/intent.json").is_file()
    def finish(code):
        command=subprocess.run([str(installed),"--finish-update"],cwd=root,timeout=15,
                               capture_output=True,creationflags=subprocess.CREATE_NO_WINDOW)
        assert (command.returncode,command.stdout,command.stderr)==(code,b"",b""), command
        assert preferences.read_bytes()==off
    finish(3)
    assert (wizard/"AutoUpdate.pending/intent.json").is_file()
    invoke(3,False,tag=NEW)
    assert (root/"widget.ps1").read_bytes()==old["widget.ps1"]
    assert not (wizard/"AutoUpdate.pending").exists()
    assert (root/"rollback-local.json").read_bytes()==original_journal
    print("PASS explicit exact tag with auto off; watchdog, invalid tag, disabled, busy, tampering and durable recovery")

    # An incompatible package must not execute unless given an explicit exact
    # click. While its real child is running, the staged EXE cannot be edited.
    incompatible,_=fixture(folder,NEW,dependencies=b"new bridge")
    publish(binary=incompatible)
    invoke(2,False)
    assert not (root/"handoff-started").exists()
    preferences.write_bytes(consent)
    invoke(5,False)
    assert not (root/"handoff-started").exists()
    preferences.write_bytes(off)
    (root/"client-running").touch()
    invoke(3,False,tag=NEW)
    assert not (root/"handoff-started").exists()
    assert installed.read_bytes()==old_binary
    (root/"client-running").unlink()
    with subprocess.Popen([str(installed),"--install-update",NEW,"--allow-dialog"],cwd=root,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                          creationflags=subprocess.CREATE_NO_WINDOW) as call:
        import time
        for _ in range(200):
            if (root/"handoff-started").exists() or call.poll() is not None:
                break
            time.sleep(.05)
        try:
            marker=root/"handoff-started"
            assert marker.exists(),(call.poll(), (root/"last-error.txt").read_text("utf-8-sig") if (root/"last-error.txt").exists() else "")
            staged=Path(marker.read_text(encoding="utf-8-sig"))
            # Assembly.Location may expand the runner's 8.3 TEMP alias.
            assert staged.is_absolute() and staged.name==ASSET, staged
            assert staged.parent.name.startswith("RelayUpdate-"), staged
            assert staged.parent.parent.samefile(wizard), (staged,wizard)
            assert staged.read_bytes()==incompatible
            try:
                with staged.open("r+b"):
                    raise AssertionError("The staged executable opened for writing while in use")
            except PermissionError:
                pass
            assert installed.read_bytes()==old_binary
        finally:
            (root/"handoff-close").touch()
        stdout,stderr=call.communicate(timeout=15)
        assert (call.returncode,stdout,stderr)==(7,json.dumps({"handoff":NEW},separators=(",",":")).encode()+b"\n",b""), (call.returncode,stdout,stderr)
    assert not list(wizard.glob("RelayUpdate-*")),list(wizard.glob("RelayUpdate-*"))
    assert preferences.read_bytes()==off
    assert (root/"rollback-local.json").read_bytes()==original_journal
    print("PASS signed incompatible package opens only on explicit click; locks and cleans staged file")
    publish()
    (root/"keep-committed").touch()
    (root/"late-client").touch()
    with socket.socket() as detached:
        # Exercise a localhost service separate from the protected Relay port.
        with socket.socket() as reserve:
            reserve.bind(("127.0.0.1",port))
            detached.bind(("127.0.0.1",0))
        detached.listen()
        invoke(4,False,tag=NEW)
        assert detached.getsockname()[1]!=port
    assert (root/"client-running").is_file()
    (root/"client-running").unlink()
    (root/"late-client").unlink()
    (root/"keep-committed").unlink()
    assert installed.read_bytes()==new_binary and preferences.read_bytes()==off
    after=json.loads((root/"rollback-local.json").read_bytes())
    assert set(after)=={"widget.ps1","widget-icons.json","relay_sessions.py"}
    assert base64.b64decode(after["widget.ps1"]["old"])==old["widget.ps1"]
    assert all((root/n).read_bytes()==new[n] for n in MODS)
    assert (root/"handoff-started").exists()
    pending=wizard/"AutoUpdate.pending"
    assert pending.exists()
    extra=pending/"do-not-delete.txt"
    extra.write_bytes(b"unowned")
    finish(1)
    assert extra.read_bytes()==b"unowned"
    extra.unlink()
    error=root/"last-error.txt"
    if error.exists():error.unlink()
    (remote/"releases.json").unlink()
    finish(0)
    assert not pending.exists()
    assert after==json.loads((root/"rollback-local.json").read_bytes())
    finish(0)
    invoke(0,False,tag=NEW)
    print("PASS committed cleanup with opt-in off, no network, no deletion on incomplete or unknown files")
    print("PASS signed widget-only update with background client, both early and late, while Relay lease remains enforced")

    # Standalone candidate is the newly downloaded wizard, old Setup is the
    # already installed build. Keep a client marked running throughout and do
    # not put a downloadable EXE in the fixture, only a signed manifest.
    installed.write_bytes(old_binary)
    for name in MODS:
        (root/name).write_bytes(old[name])
    for name in EXTRAS+("payload-manifest.json",):
        (wizard/name).write_bytes(old[name])
    standalone=folder/"Downloaded-Signed-Setup.exe"
    standalone.write_bytes(new_binary)
    (root/"client-running").touch()
    def run_standalone(expected,*args):
        result=subprocess.run([str(standalone),*args],cwd=root,timeout=20,
                              creationflags=subprocess.CREATE_NO_WINDOW)
        error=root/"last-error.txt"
        details=error.read_text(encoding="utf-8-sig") if error.exists() else ""
        if error.exists():error.unlink()
        assert result.returncode==expected,(args,result.returncode,expected,details)
    verb="--fixture-wizard-widget"
    publish()
    (remote/ASSET).unlink()
    run_standalone(5,verb,"both","t3")  # Changing profile must use the ordinary wizard.
    with socket.socket() as bound:
        bound.bind(("127.0.0.1",port))
        bound.listen()
        run_standalone(3,verb,"t3","t3")
    (remote/"relay-update.json.sig").write_bytes(os.urandom(384))
    run_standalone(1,verb,"t3","t3")
    publish(binary=new_binary[:-1])
    (remote/ASSET).unlink()
    run_standalone(1,verb,"t3","t3")
    assert installed.read_bytes()==old_binary
    publish(); (remote/ASSET).unlink()
    run_standalone(4,verb,"t3","t3")
    assert installed.read_bytes()==new_binary and preferences.read_bytes()==off
    assert (root/"client-running").is_file() and (root/"worker.mjs").read_bytes()==old["worker.mjs"]
    for name,value in preserved.items():
        assert (root/name).read_bytes()==value
    finish(0)
    print("PASS downloaded signed wizard upgrades widget with background client, no profile change, no second EXE download")
    run_standalone(5,"--fixture-restart-widget")  # Never starts an app that was not running.
    witness=root/"restart-order"
    assert not witness.exists()
    with subprocess.Popen([str(standalone),"--fixture-old-widget"],cwd=root,
                          creationflags=subprocess.CREATE_NO_WINDOW) as prior:
        import time
        for _ in range(200):
            if witness.exists():break
            time.sleep(.025)
        assert witness.read_bytes()==b"old window\n"
        run_standalone(4,"--fixture-restart-widget")
        assert prior.wait(timeout=5)==0
        for _ in range(200):
            if b"new window" in witness.read_bytes():break
            time.sleep(.025)
        assert witness.read_bytes()==b"old window\nold stopped\nnew window\n"
    import ctypes
    win=ctypes.WinDLL("kernel32",use_last_error=True)
    win.OpenProcess.argtypes=(ctypes.c_ulong,ctypes.c_int,ctypes.c_ulong)
    win.OpenProcess.restype=ctypes.c_void_p
    win.WaitForSingleObject.argtypes=(ctypes.c_void_p,ctypes.c_ulong)
    win.WaitForSingleObject.restype=ctypes.c_ulong
    win.CloseHandle.argtypes=(ctypes.c_void_p,)
    child_handle=win.OpenProcess(0x00100000,0,int((root/"new-widget-pid").read_text(encoding="utf-8")))
    try:
        assert child_handle,ctypes.get_last_error()
        (root/"new-widget-finish").touch()
        assert win.WaitForSingleObject(child_handle,5000)==0
    finally:
        if child_handle:win.CloseHandle(child_handle)
    print("PASS soft stop and verified relaunch of only the already-running widget, in order")

    # Exercise the same Windows spawn primitive used to restore verified GUI
    # clients. The client outlives its redirected updater; both pipes must see
    # EOF before the client is allowed to exit.
    with subprocess.Popen([str(standalone),"--fixture-spawn-private"],cwd=root,
                          stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                          creationflags=subprocess.CREATE_NO_WINDOW) as parent:
        child_handle=None
        try:
            assert parent.wait(10)==7
            pid_file=root/"pipe-child-pid"
            assert pid_file.exists()
            child_handle=win.OpenProcess(0x00100000,0,int(pid_file.read_text(encoding="utf-8")))
            assert child_handle and win.WaitForSingleObject(child_handle,0)==258
            stdout,stderr=parent.communicate(timeout=3)
            assert json.loads(stdout)=={"handoff":NEW} and stderr==b""
            assert win.WaitForSingleObject(child_handle,0)==258
        finally:
            (root/"pipe-child-done").touch()
            if child_handle:
                try: assert win.WaitForSingleObject(child_handle,5000)==0
                finally: win.CloseHandle(child_handle)
    print("PASS updater stdout and stderr both reach EOF while privately launched GUI remains alive")

    # Occupied-loopback regressions. The fixture replaces only the Windows
    # parent-process authority with a marker; TCP ownership, strict JSON,
    # signature validation, launcher and CLI are real.
    installed.write_bytes(old_binary)
    for name in MODS:
        (root/name).write_bytes(old[name])
    for name in EXTRAS+("payload-manifest.json",):
        (wizard/name).write_bytes(old[name])
    publish()
    from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
    from threading import Thread
    class Gate(BaseHTTPRequestHandler):
        status=0
        break_after=None
        count=0
        def do_GET(self):
            assert self.path=="/status-data"
            assert "Authorization" not in self.headers and "x-api-key" not in self.headers
            Gate.count+=1
            active=Gate.status or (Gate.break_after is not None and Gate.count>Gate.break_after)
            job={"id":"test-only"} if active else None
            doc={"status":"ok","queue":{"running":int(active),"queued":0},"active":job,
                 "active_jobs":[job] if active else []}
            payload=json.dumps(doc).encode()
            self.send_response(200)
            self.send_header("Content-Length",str(len(payload)))
            self.end_headers(); self.wfile.write(payload)
        def log_message(self,*args): pass
    with ThreadingHTTPServer(("127.0.0.1",port),Gate) as server:
        thread=Thread(target=server.serve_forever,daemon=True);thread.start()
        try:
            invoke(3,False,tag=NEW)  # Idle-looking data is not precedence over unproved owner.
            assert Gate.count==0
            (root/"proved-owner").touch()
            preferences.write_bytes(consent)
            invoke(3,False)  # automatic check never opens a dialog
            preferences.write_bytes(off)
            invoke(3,False,tag=NEW,dialog=False)  # deferred exact click retry is silent
            assert Gate.count==0
            Gate.status=1
            invoke(3,False,tag=NEW)
            assert Gate.count==1 and not (root/"consent-started").exists()
            Gate.status=0; Gate.break_after=Gate.count+1
            invoke(3,False,tag=NEW)  # became busy between click verification and staged launch
            assert not (root/"consent-started").exists()
            Gate.break_after=None
            run=subprocess.run([str(installed),"--install-update",NEW,"--allow-dialog"],cwd=root,
                               capture_output=True,timeout=20,creationflags=subprocess.CREATE_NO_WINDOW)
            assert run.returncode==7 and json.loads(run.stdout)=={"handoff":NEW},(run.returncode,run.stdout,run.stderr)
            assert (root/"consent-started").is_file()
            # The child cancelled: not one installed byte or preference changed.
            assert installed.read_bytes()==old_binary and preferences.read_bytes()==off
            assert all((root/n).read_bytes()==old[n] for n in MODS)
            assert not list(wizard.glob("RelayUpdate-*"))
        finally:
            server.shutdown();thread.join(5)
    print("PASS fresh exact click only: known idle listener opens consent; auto, retry, unknown, active and raced listeners do not; cancel untouched")


if __name__=="__main__":
    if os.name!='nt':
        print("SKIP: requires Windows .NET Framework")
    else:
        with tempfile.TemporaryDirectory(prefix="Relay Update QA ") as tmp:
            with ephemeral_signer(Path(tmp)) as sign:
                run(Path(tmp),sign)

