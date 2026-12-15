"""Offline Windows integration: signed release -> visible banner -> UIA Install.

The test uses a private, never-activated Windows desktop, a temporary profile
and the existing fixture signer/transport. Only the profile/desktop and test
probe are substituted in the widget; its updater, controls, and event handlers
are not. Never use the real installation or a production signing key.
"""

import ctypes
from ctypes import wintypes as win
import argparse
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import tempfile
import time
import uuid
from contextlib import contextmanager


HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
OLD, NEW = "v0.1.0-beta.11", "v0.1.0-beta.12"
ASSET = "MultiTool-Relay-Setup.exe"


class Startup(ctypes.Structure):
    _fields_ = [
        ("cb", win.DWORD), ("reserved", win.LPWSTR), ("desktop", win.LPWSTR),
        ("title", win.LPWSTR),
        *[(name, win.DWORD) for name in
          ("x", "y", "xsize", "ysize", "xchars", "ychars", "fill", "flags")],
        ("show", win.WORD), ("reserved2", win.WORD), ("ptr", ctypes.c_void_p),
        ("stdin", win.HANDLE), ("stdout", win.HANDLE), ("stderr", win.HANDLE),
    ]


class ProcessInfo(ctypes.Structure):
    _fields_ = [
        ("process", win.HANDLE), ("thread", win.HANDLE),
        ("pid", win.DWORD), ("tid", win.DWORD),
    ]


class JobBasic(ctypes.Structure):
    _fields_ = [
        ("process_time", ctypes.c_int64), ("job_time", ctypes.c_int64),
        ("flags", win.DWORD),
        ("min_working_set", ctypes.c_size_t), ("max_working_set", ctypes.c_size_t),
        ("active", win.DWORD), ("affinity", ctypes.c_size_t),
        ("priority", win.DWORD), ("scheduling", win.DWORD),
    ]


class JobExtended(ctypes.Structure):
    _fields_ = [
        ("basic", JobBasic), ("counters", ctypes.c_uint64 * 6),
        ("process_memory", ctypes.c_size_t), ("job_memory", ctypes.c_size_t),
        ("peak_process_memory", ctypes.c_size_t), ("peak_job_memory", ctypes.c_size_t),
    ]


class JobAccounting(ctypes.Structure):
    _fields_ = [
        ("times", ctypes.c_int64 * 4), ("page_faults", win.DWORD),
        ("total", win.DWORD), ("active", win.DWORD), ("terminated", win.DWORD),
    ]


class DebugCreateProcess(ctypes.Structure):
    _fields_ = [
        ("file", win.HANDLE), ("process", win.HANDLE), ("thread", win.HANDLE),
        ("image", ctypes.c_void_p), ("offset", win.DWORD), ("size", win.DWORD),
        ("tls", ctypes.c_void_p), ("start", ctypes.c_void_p), ("name", ctypes.c_void_p),
        ("unicode", win.WORD),
    ]


class DebugPayload(ctypes.Union):
    _fields_ = [
        ("created", DebugCreateProcess), ("dll", win.HANDLE), ("exception", win.DWORD),
        ("reserved", ctypes.c_uint64 * 24),
    ]


class DebugEvent(ctypes.Structure):
    _fields_ = [("event", win.DWORD), ("pid", win.DWORD), ("tid", win.DWORD), ("data", DebugPayload)]


def fixture_processes(k, pid, timeout):
    # Debug only the newly created QA process and its children. Do not attach
    # to existing processes or read their memory. This resolves even very
    # short-lived compiler/setup child images before they can exit.
    wait_end = time.monotonic() + timeout
    images = []
    while time.monotonic() < wait_end:
        event = DebugEvent()
        if not k.WaitForDebugEvent(ctypes.byref(event), 500):
            err = ctypes.get_last_error()
            if err not in (121, 258):
                raise ctypes.WinError(err)
            continue
        disposition = 0x00010002  # DBG_CONTINUE
        try:
            if event.event == 3:  # CREATE_PROCESS_DEBUG_EVENT
                try:
                    name = ctypes.create_unicode_buffer(32768)
                    size = win.DWORD(len(name))
                    if not k.QueryFullProcessImageNameW(event.data.created.process, 0, name, ctypes.byref(size)):
                        raise ctypes.WinError(ctypes.get_last_error())
                    images.append(Path(name.value))
                finally:
                    if event.data.created.file:
                        k.CloseHandle(event.data.created.file)
            elif event.event == 6 and event.data.dll:  # LOAD_DLL_DEBUG_EVENT
                k.CloseHandle(event.data.dll)
            elif event.event == 1 and event.data.exception not in (0x80000003, 0x80000004):
                disposition = 0x80010001  # DBG_EXCEPTION_NOT_HANDLED
        finally:
            if not k.ContinueDebugEvent(event.pid, event.tid, disposition):
                raise ctypes.WinError(ctypes.get_last_error())
        if event.pid == pid and event.event == 5:  # EXIT_PROCESS_DEBUG_EVENT
            return images
    raise TimeoutError("The debug job did not observe fixture completion")


@contextmanager
def private_desktop():
    """Do not read, focus, or send input to the active desktop by default."""
    user = ctypes.WinDLL("user32", use_last_error=True)
    user.CreateDesktopW.argtypes = [
        win.LPCWSTR, win.LPCWSTR, ctypes.c_void_p, win.DWORD, win.DWORD, ctypes.c_void_p,
    ]
    user.CreateDesktopW.restype = win.HANDLE
    user.CloseDesktop.argtypes = [win.HANDLE]
    name = "RelayFixture-" + uuid.uuid4().hex
    handle = user.CreateDesktopW(name, None, None, 0, 0x10000000, None)
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        yield name
    finally:
        user.CloseDesktop(handle)


def manual_desktop():
    # Eligibility: the normal desktop only, never the sign-in/secure desktop.
    # We don't switch desktops, click, or enumerate any other app.
    user = ctypes.WinDLL("user32", use_last_error=True)
    user.OpenInputDesktop.argtypes = [win.DWORD, win.BOOL, win.DWORD]
    user.OpenInputDesktop.restype = win.HANDLE
    user.GetUserObjectInformationW.argtypes = [
        win.HANDLE, ctypes.c_int, ctypes.c_void_p, win.DWORD, ctypes.POINTER(win.DWORD),
    ]
    user.GetUserObjectInformationW.restype = win.BOOL
    user.CloseDesktop.argtypes = [win.HANDLE]
    handle = user.OpenInputDesktop(0, False, 1)
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        name = ctypes.create_unicode_buffer(128)
        needed = win.DWORD()
        if not user.GetUserObjectInformationW(handle, 2, name, ctypes.sizeof(name), ctypes.byref(needed)):
            raise ctypes.WinError(ctypes.get_last_error())
        if name.value != "Default":
            raise RuntimeError("The normal Windows desktop is not active; use the automated fixture instead.")
        return r"WinSta0\Default"
    finally:
        user.CloseDesktop(handle)


def run_desktop(exe, args, desktop, root, env, timeout=50, *, trace=True):
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    for func, args_t, result in (
        ("CreateJobObjectW", [ctypes.c_void_p, win.LPCWSTR], win.HANDLE),
        ("SetInformationJobObject", [win.HANDLE, ctypes.c_int, ctypes.c_void_p, win.DWORD], win.BOOL),
        ("CreateProcessW", [win.LPCWSTR, win.LPWSTR, ctypes.c_void_p, ctypes.c_void_p,
                           win.BOOL, win.DWORD, ctypes.c_void_p, win.LPCWSTR,
                           ctypes.POINTER(Startup), ctypes.POINTER(ProcessInfo)], win.BOOL),
        ("AssignProcessToJobObject", [win.HANDLE, win.HANDLE], win.BOOL),
        ("QueryInformationJobObject", [win.HANDLE, ctypes.c_int, ctypes.c_void_p, win.DWORD, ctypes.c_void_p], win.BOOL),
        ("WaitForDebugEvent", [ctypes.POINTER(DebugEvent), win.DWORD], win.BOOL),
        ("ContinueDebugEvent", [win.DWORD, win.DWORD, win.DWORD], win.BOOL),
        ("QueryFullProcessImageNameW", [win.HANDLE, win.DWORD, win.LPWSTR, ctypes.POINTER(win.DWORD)], win.BOOL),
        ("ResumeThread", [win.HANDLE], win.DWORD),
        ("WaitForSingleObject", [win.HANDLE, win.DWORD], win.DWORD),
        ("GetExitCodeProcess", [win.HANDLE, ctypes.POINTER(win.DWORD)], win.BOOL),
        ("TerminateProcess", [win.HANDLE, win.UINT], win.BOOL),
        ("CloseHandle", [win.HANDLE], win.BOOL),
    ):
        f = getattr(k, func)
        f.argtypes, f.restype = args_t, result

    info, pi = Startup(), ProcessInfo()
    info.cb, info.desktop = ctypes.sizeof(info), desktop
    if trace:
        info.flags, info.show = 1, 0  # Private desktop supports a hidden shell.
    command = ctypes.create_unicode_buffer(subprocess.list2cmdline([str(exe), *args]))
    environment = ctypes.create_unicode_buffer("\0".join(f"{k}={v}" for k, v in
                                                           sorted(env.items(), key=lambda row: row[0].upper())) + "\0\0")
    job = k.CreateJobObjectW(None, None)
    if not job:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        limits = JobExtended()
        limits.basic.flags = 0x2000  # KILL_ON_JOB_CLOSE (including test child Setup)
        if not k.SetInformationJobObject(job, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
            raise ctypes.WinError(ctypes.get_last_error())
        flags = 0x08000000 | 0x00000400 | 0x00000004  # no console, Unicode env, suspended
        if trace:
            flags |= 1  # DEBUG_PROCESS; only this new disposable subtree
        if not k.CreateProcessW(str(exe), command, None, None, False, flags,
                                environment, str(root), ctypes.byref(info), ctypes.byref(pi)):
            raise ctypes.WinError(ctypes.get_last_error())
        if not k.AssignProcessToJobObject(job, pi.process):
            error = ctypes.get_last_error()
            k.TerminateProcess(pi.process, 1)
            raise ctypes.WinError(error)
        if k.ResumeThread(pi.thread) == 0xFFFFFFFF:
            raise ctypes.WinError(ctypes.get_last_error())
        images = fixture_processes(k, pi.pid, timeout) if trace else []
        result = k.WaitForSingleObject(pi.process, 5000 if trace else timeout * 1000)
        if result == 258:
            raise TimeoutError("Relay fixture did not exit")
        if result:
            raise ctypes.WinError(ctypes.get_last_error())
        code = win.DWORD()
        if not k.GetExitCodeProcess(pi.process, ctypes.byref(code)):
            raise ctypes.WinError(ctypes.get_last_error())
        account = JobAccounting()
        if not k.QueryInformationJobObject(job, 1, ctypes.byref(account), ctypes.sizeof(account), None):
            raise ctypes.WinError(ctypes.get_last_error())
        return code.value, images, account.total
    finally:
        k.CloseHandle(job)
        for handle in (pi.thread, pi.process):
            if handle:
                k.CloseHandle(handle)


def exactly(source, old, new):
    if source.count(old) != 1:
        raise AssertionError("Review changed widget test seam: " + old)
    return source.replace(old, new)


def csharp_literal(path):
    return '@"' + str(path).replace('"', '""') + '"'


PROBE = r"""
            // QA: locate a real rendered button via UI Automation, not the handler.
            // The private desktop is never switched to by the test runner.
            string qaWitness=__WITNESS__,qaExpected="__TAG__";
            bool qaSaw=false,qaHadClick=false;
            bool qaManual=__MANUAL__,qaAfter=__AFTER__;
            _win.Title=qaAfter?"Relay QA - installed "+qaExpected:"Relay QA - available "+qaExpected;
            var qaTimer=new DispatcherTimer{Interval=TimeSpan.FromMilliseconds(60)};
            var qaDeadline=Stopwatch.StartNew();
            qaTimer.Tick+=delegate {
                try {
                    if(qaAfter){
                        if(!_win.IsVisible || new WindowInteropHelper(_win).Handle==IntPtr.Zero)return;
                        if(!qaSaw){
                            if(!supportsUpdates || installedTag!=qaExpected || autoUpdate)
                                throw new Exception("Relaunch did not open the exact installed version");
                            qaSaw=true;
                            File.AppendAllText(qaWitness,"reopened "+installedTag+" auto=false\n");
                        }
                        if(qaDeadline.Elapsed.TotalSeconds>(qaManual?40:1))CloseWidget();
                        return;
                    }
                    if(qaDeadline.Elapsed.TotalSeconds>(qaManual?120:30))
                        throw new Exception("No interactive release result: installed="+installedTag+" available="+availableTag+" check="+updateResult);
                    Button install=null;
                    foreach(PresentationSource ps in PresentationSource.CurrentSources){
                        var nodes=new Queue<DependencyObject>();
                        if(ps.RootVisual!=null)nodes.Enqueue(ps.RootVisual);
                        while(nodes.Count>0){
                            var node=nodes.Dequeue();
                            var b=node as Button;
                            if(b!=null && AutomationProperties.GetAutomationId(b)=="relay-update-install"){
                                install=b;break;
                            }
                            for(int i=0;i<VisualTreeHelper.GetChildrenCount(node);i++)
                                nodes.Enqueue(VisualTreeHelper.GetChild(node,i));
                        }
                        if(install!=null)break;
                    }
                    if(install==null || !install.IsVisible || install.ActualWidth<1 || install.ActualHeight<1)return;
                    if(!qaSaw){
                        if(!supportsUpdates || autoUpdate || availableTag!=qaExpected ||
                           !install.IsEnabled || !install.IsHitTestVisible ||
                           install.InputHitTest(new Point(install.ActualWidth/2,install.ActualHeight/2))==null ||
                           new WindowInteropHelper(_win).Handle==IntPtr.Zero)
                            throw new Exception("Release was not an actionable visible signed notice");
                        var peer=new System.Windows.Automation.Peers.ButtonAutomationPeer(install);
                        var invoke=(System.Windows.Automation.Provider.IInvokeProvider)
                            peer.GetPattern(System.Windows.Automation.Peers.PatternInterface.Invoke);
                        if(invoke==null)throw new Exception("Missing accessible Install button action");
                        File.AppendAllText(qaWitness,"notice "+availableTag+" auto=false\n");
                        qaSaw=true;
                        if(!qaManual){
                            qaHadClick=true;
                            invoke.Invoke();
                            File.AppendAllText(qaWitness,"invoked UIA\n");
                        }
                    }
                } catch(Exception ex) {
                    File.AppendAllText(qaWitness,"failure "+ex.Message+"\n");CloseWidget();
                }
            };
            _win.Closed+=delegate {
                qaTimer.Stop();
                if(!qaAfter)
                    File.AppendAllText(qaWitness,qaHadClick || qaManual && qaSaw && !String.IsNullOrEmpty(ResumeView)?
                                       "closed after click; resume="+ResumeView+"\n":"closed before update\n");
            };
            qaTimer.Start();
"""


def widget_fixture(source, sandbox_root, witness, expected, *, manual=False, after=False):
    root = csharp_literal(sandbox_root)
    version_lines=re.findall(r'private const string WidgetVersion="[^"]+";',source)
    assert len(version_lines)==1, "Expected exactly one widget version"
    source = exactly(source,
                     version_lines[0],
                     'private const string WidgetVersion="'+(NEW if after else OLD)[1:]+'";\n'
                     '        private bool QaRoot {get{return String.Equals(_rootDir,'+root+
                     ',StringComparison.Ordinal) && _demoMode;}}')
    source = exactly(source,
                     'private bool LiveUpdates {get{return !_demoMode &&',
                     'private bool LiveUpdates {get{return (!_demoMode || QaRoot) &&')
    source = exactly(source,
                     'if (!_demoMode) LoadPrefs();', 'if (!_demoMode || QaRoot) LoadPrefs();')
    source = exactly(source,
                     'if (_demoMode || !string.IsNullOrEmpty(_capturePath)) return false;',
                     'if ((_demoMode && !QaRoot) || !string.IsNullOrEmpty(_capturePath)) return false;')
    source = exactly(source,
                     'System.IO.Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"MultiToolOpenCodeBridgeGlobal")',
                     root)
    # Fail closed rather than contacting GitHub if the canonical-root seam breaks.
    source = exactly(source, 'private static string LatestPublicTag(string current)',
                     'private static string LatestPublicTag(string current) {throw new IOException("Offline fixture");}\n'
                     '        private static string UnusedPublicTag(string current)')
    # Trace the exact child process invocations, still dispatching to the real
    # installed sandbox executable. Compare with the OS-level Job accounting
    # so an unplanned child cannot silently appear in the regression.
    child = 'using(var child=Process.Start(start)){'
    if source.count(child) != 3:
        raise AssertionError("Review the widget Setup process launch points")
    source = source.replace(child, 'using(var child=QaSetupProcess(start)){')
    source = exactly(source, '        private static int SetupCommand(',
                     '\n        private static readonly object QaLogGate=new object();\n'
                     '        private static Process QaSetupProcess(ProcessStartInfo start){\n'
                     '            if(start.UseShellExecute || !String.Equals(System.IO.Path.GetFullPath(start.FileName),'
                     + csharp_literal(sandbox_root / "Setup" / ASSET) + ',StringComparison.OrdinalIgnoreCase)\n'
                     '                    || (start.Arguments!="--check-update" && start.Arguments!="--finish-update"'
                     ' && start.Arguments!="--install-update ' + expected + ' --allow-dialog"))\n'
                     '                throw new InvalidOperationException("Outside the isolated Setup commands");\n'
                     '            var proc=Process.Start(start);\n'
                     '            lock(QaLogGate)File.AppendAllText(' + csharp_literal(witness.with_name('qa-children.txt')) + ','
                     '"Setup "+start.Arguments+"\\n");\n'
                     '            return proc;\n        }\n        private static int SetupCommand(')
    source = exactly(source, '            LoadLogos();',
                     '            LoadLogos();\n'
                     '            if(!QaRoot)throw new InvalidOperationException("Not a disposable demo profile.");\n'
                     '            supportsUpdates=InstalledUpdater(out installedTag)!=null && installedTag=="v"+WidgetVersion;')
    if manual:
        # A titled normal window is enumerable by manual accessibility tools.
        # It remains inside the explicit QA profile; the production style and
        # private-desktop regression are unchanged.
        source = exactly(source,
                         '            _win.Show(); PositionWindow();QueuePositionCheck();',
                         '            _win.Title="Relay QA - '+("installed " if after else "available ")+expected+'";\n'
                         '            _win.AllowsTransparency=false;\n'
                         '            _win.WindowStyle=WindowStyle.SingleBorderWindow;\n'
                         '            _win.ShowInTaskbar=true;_win.ShowActivated=true;\n'
                         '            _win.Show(); PositionWindow();QueuePositionCheck();_win.Activate();')
    source = exactly(source, '            app.Run(_win);',
                     PROBE.replace('__WITNESS__', csharp_literal(witness)).replace('__TAG__', expected)
                     .replace('__MANUAL__', str(manual).lower()).replace('__AFTER__', str(after).lower())
                     + '            app.Run(_win);')
    return source.encode('utf-8-sig')


def manual_host(folder, script, root, witness, port, after):
    # Some Windows accessibility clients deliberately omit shell-hosted windows.
    # Compile the very same instrumented C# (not an imitation of the UI) into a
    # uniquely named fixture-only application, still STA and still in demo mode.
    build = folder / ("manual-after" if after else "manual-before")
    build.mkdir()
    source = script.decode("utf-8-sig").split("$csharp = @'", 1)[1].split("\n'@", 1)[0]
    exe = build / "RelayClickQA.exe"
    driver = """
internal static class RelayClickFixtureMain {
    [STAThread]
    public static int Main() {
        try {
            var window=new MultiToolRelayWidget.WidgetApp(__ROOT__,__PORT__,true,true,__AFTER__,false,"ru",null);
            window.AdapterPath=System.IO.Path.Combine(__ROOT__,"relay_sessions.py");
            window.Run();
            return 0;
        } catch(Exception ex) {
            File.AppendAllText(__WITNESS__,"host failed "+ex+"\\n");
            return 1;
        }
    }
}
"""
    (build/"RelayClickQA.cs").write_text(source + driver
                                        .replace("__PORT__", str(port))
                                        .replace("__ROOT__", csharp_literal(root))
                                        .replace("__AFTER__", str(after).lower())
                                        .replace("__WITNESS__", csharp_literal(witness)), encoding="utf-8-sig")
    csc = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    refs = ["System.dll", "System.Core.dll", "System.Xaml.dll",
            "System.Web.Extensions.dll", "System.Drawing.dll", "System.Windows.Forms.dll"]
    refs += [str(csc.parent/"WPF"/(item + ".dll")) for item in (
        "WindowsBase", "PresentationCore", "PresentationFramework", "UIAutomationProvider",
        "UIAutomationClient", "UIAutomationTypes",
    )]
    subprocess.run([str(csc), "/nologo", "/target:winexe", "/platform:x64", "/codepage:65001",
                    "/out:" + str(exe), *("/reference:" + ref for ref in refs), "RelayClickQA.cs"],
                   cwd=build, check=True, timeout=35, creationflags=subprocess.CREATE_NO_WINDOW)
    return exe


def run(folder, manual=False):
    if folder.parent.resolve() != Path(tempfile.gettempdir()).resolve() or not folder.name.startswith("RelayClickQA-"):
        raise RuntimeError("Refusing a non-temporary fixture path")
    helpers = runpy.run_path(str(HERE / 'test-update.py'))
    fixture, sha = helpers['fixture'], helpers['sha']
    mods, extras = helpers['MODS'], helpers['EXTRAS']
    profile = folder / "local"
    root = profile / "MultiToolOpenCodeBridgeGlobal"
    setup_dir = root / "Setup"
    feed = root / "fixture"
    setup_dir.mkdir(parents=True)
    feed.mkdir()
    witness = folder / "qa-witness.txt"
    production = (ROOT / 'widget.ps1').read_text(encoding='utf-8-sig')
    script = widget_fixture(production, root, witness, NEW, manual=manual)
    with helpers['ephemeral_signer'](folder) as sign:
        old_binary, old = fixture(folder, OLD, payload_overrides={'widget.ps1': script})
        new_binary, new = fixture(folder, NEW, payload_overrides={
            'widget.ps1': widget_fixture(production, root, witness, NEW, manual=manual, after=True),
        })
        raw = json.dumps(dict(schema=1, product="multitool-relay", tag=NEW, asset=ASSET,
                              size=len(new_binary), sha256=sha(new_binary)), separators=(',', ':')).encode() + b'\n'
        (feed / 'relay-update.json').write_bytes(raw)
        (feed / 'relay-update.json.sig').write_bytes(sign(raw))
    (feed / ASSET).write_bytes(new_binary)
    (feed / 'releases.json').write_text(json.dumps([dict(tag_name=NEW, draft=False, prerelease=True)]), encoding='ascii')
    installed = setup_dir / ASSET
    installed.write_bytes(old_binary)
    for name, data in old.items():
        if name in mods:
            (root / name).write_bytes(data)
        elif name in extras + ('payload-manifest.json',):
            (setup_dir / name).write_bytes(data)
    # No sockets/processes of the real harnesses are used. Acquire a throwaway
    # port, then let the real updater acquire its exclusive lease.
    import socket
    with socket.socket() as listener:
        listener.bind(('127.0.0.1', 0))
        port = listener.getsockname()[1]
    prefs = {"autoUpdate": False, "notifyUpdates": True, "seen": {"T3/canary": 51}}
    (root / "widget-prefs.json").write_text(json.dumps(prefs), encoding='ascii')
    (root / "enabled").write_bytes(b'')
    (root / "rollback-local.json").write_bytes(b'{}')
    canaries = {"runtime.json": json.dumps({"port": port}).encode(),
                "local.key": b'fixture-only\n', "history.json": b'private fixture\n',
                "model-limits.json": b'{"kept":true}\n'}
    for name, value in canaries.items():
        (root / name).write_bytes(value)
    external = {
        profile / ".config/opencode/opencode.json": b'{"fixture":"OpenCode"}',
        profile / ".config/gigatool/opencode.json": b'{"fixture":"MultiTool"}',
        profile / ".t3/userdata/statev2.sqlite": b'T3 canary contents (must not be read or written)',
        folder / "roaming/ai.opencode.desktop/auth.json": b'{"fixture":"no sign-in"}',
    }
    for file, value in external.items():
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(value)
    env = dict(os.environ)
    for var, value in dict(USERPROFILE=profile, HOME=profile, APPDATA=folder/'roaming',
                           LOCALAPPDATA=profile, TEMP=folder/'temp', TMP=folder/'temp',
                           T3CODE_HOME=profile/'.t3', XDG_CONFIG_HOME=profile/'.config').items():
        value.mkdir(exist_ok=True)
        env[var] = str(value)
    ps = Path(os.environ["WINDIR"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    args = ["-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-STA"]
    if not manual:
        args += ["-WindowStyle", "Hidden"]
    args += ["-File", str(root/'widget.ps1'), "-Demo", "-Expanded", "-Lang", "ru",
             "-Root", str(root), "-Port", str(port)]
    process_log = witness.with_name("qa-children.txt")

    def children():
        return process_log.read_text(encoding='utf-8').splitlines() if process_log.is_file() else []

    def start(desktop, after=False):
        flags = args + (["-Settings"] if after else [])
        try:
            exe = ps
            if manual:
                exe = manual_host(folder, (root/"widget.ps1").read_bytes(), root, witness, port, after)
                flags = []
                expected = f"Relay QA - {'installed' if after else 'available'} {NEW}"
                print(f"Fixture window: {expected}", flush=True)
                if not after:
                    print("Click Установить only in the fixture. It uses a temporary profile.", flush=True)
            return run_desktop(exe, flags, desktop, root, env, timeout=135 if manual else 50, trace=not manual)
        except Exception as exc:
            raise RuntimeError(witness.read_text(encoding='utf-8') if witness.is_file() else "No widget witness") from exc

    def verify_children(images, jobs, calls):
        assert jobs >= len(calls) + 1, (jobs, calls)
        if manual:
            return
        win_root = Path(os.environ["WINDIR"])
        framework = win_root / "Microsoft.NET/Framework64/v4.0.30319"
        expected_bins = {ps, installed, framework/'csc.exe', framework/'cvtres.exe',
                         win_root/"System32/conhost.exe"}
        assert set(images) <= expected_bins, [str(image) for image in images]
        assert images.count(ps) == 1 and images.count(installed) == len(calls), (images, calls)

    def stage(desktop):
        code, images, jobs = start(desktop)
        observed = witness.read_text(encoding='utf-8') if witness.is_file() else ""
        assert code == 0 and "failure " not in observed, (code, observed)
        assert "notice "+NEW+" auto=false" in observed and (manual or "invoked UIA" in observed), observed
        assert "closed after click; resume=" in observed, observed
        assert installed.read_bytes() == new_binary, observed
        before = children()
        assert before[:2] == ["Setup --check-update", "Setup --install-update "+NEW+" --allow-dialog"], before
        assert len(before) <= 4 and all(x == "Setup --finish-update" for x in before[2:]), before
        verify_children(images, jobs, before)
        code, images, jobs = start(desktop, after=True)
        assert code == 0
        after = children()[len(before):]
        assert after == ["Setup --check-update"], (jobs, after)
        verify_children(images, jobs, after)
        observed = witness.read_text(encoding='utf-8')
        assert "failure " not in observed and "reopened "+NEW+" auto=false" in observed, observed
        return observed
    if manual:
        observed = stage(manual_desktop())
    else:
        with private_desktop() as desktop:
            observed = stage(desktop)
    manifest = json.loads((setup_dir/'payload-manifest.json').read_bytes())
    assert manifest == json.loads(new['payload-manifest.json'])
    assert all((root/n).read_bytes()==new[n] for n in mods)
    assert all((setup_dir/n).read_bytes()==new[n] for n in extras)
    for name, value in canaries.items():
        assert (root/name).read_bytes() == value, name
    assert all(file.read_bytes()==value for file,value in external.items())
    for outside in (profile/".config", profile/".t3", folder/"roaming"):
        assert {file for file in outside.rglob("*") if file.is_file()} == {
            file for file in external if file.is_relative_to(outside)
        }, outside
    assert not (root/"handoff-started").exists() and not list(setup_dir.glob("RelayUpdate-*"))
    stored = json.loads((root/'widget-prefs.json').read_bytes())
    assert stored["autoUpdate"] is False and stored["seen"] == prefs["seen"]
    pending = setup_dir/'AutoUpdate.pending'
    assert not pending.exists(), "A committed fixture transaction still needs to be cleared: " + observed
    print("PASS signed "+OLD+" -> "+NEW+", visible notice, "+("manual click" if manual else "UIA Install")+
          ", exact package, reopened new version, consent off, unchanged profiles, no unexpected children or pending data")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manual", action="store_true",
                        help="Show isolated windows in the active Windows session and wait for an actual click")
    args = parser.parse_args()
    if os.name != 'nt':
        print("SKIP: requires Windows WPF and a private desktop")
    else:
        with tempfile.TemporaryDirectory(prefix="RelayClickQA-") as tmp:
            run(Path(tmp).resolve(), args.manual)
