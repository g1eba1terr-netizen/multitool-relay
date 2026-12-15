# Build with installer/build.ps1 first. Run this test under Windows PowerShell 5.1 -STA.
# Never performs a live install, activates a model, or modifies the registry.
[CmdletBinding()]
param([string]$Executable)
if (!$Executable) {$Executable=Join-Path $PSScriptRoot 'dist\MultiTool-Relay-Setup.exe'}
if ($PSVersionTable.PSEdition -ne 'Desktop' -or [Threading.Thread]::CurrentThread.ApartmentState -ne 'STA') {
    throw 'Run: powershell.exe -NoProfile -STA -File .\installer\test-package.ps1'
}
$ErrorActionPreference='Stop'
[Console]::OutputEncoding=[System.Text.Encoding]::UTF8
Add-Type -AssemblyName PresentationCore,PresentationFramework,WindowsBase,System.Xaml,System.Web.Extensions
$exe=(Resolve-Path -LiteralPath $Executable).Path
$manifest=Get-Content -Raw -LiteralPath (Join-Path (Split-Path -Parent $exe) 'manifest.json') | ConvertFrom-Json
if ((Get-FileHash -LiteralPath $exe).Hash -ne $manifest.sha256) {throw 'Setup checksum mismatch'}
$dir=[IO.Path]::GetFullPath([IO.Path]::GetTempPath()).TrimEnd('\')
$homeDir=Join-Path $dir ("relay-wizard-test-"+[guid]::NewGuid().ToString('N'))
$menu=Join-Path $homeDir 'Menu'
if ([IO.Path]::GetDirectoryName($homeDir) -ne $dir -or (Test-Path -LiteralPath $homeDir)) {throw 'Expected a fresh temp child'}
New-Item -ItemType Directory -Path $menu | Out-Null
try {
    $report=Join-Path $homeDir 'qa.json'
    $test=Start-Process -FilePath $exe -ArgumentList @('--self-test',('"'+$report+'"')) -WindowStyle Hidden -Wait -PassThru
    if ($test.ExitCode -ne 0) {throw ('Self-test failed: '+ (Get-Content -Raw -LiteralPath $report))}
    $result=Get-Content -Raw -LiteralPath $report | ConvertFrom-Json
    foreach ($flag in 'ok','repair','rollback','disable','purge','bridgeImports','health','sideBySideABI','contextMigration') {
        if ($result.$flag -ne $true) {throw "Failed test: $flag"}
    }
    'PASS: package install/repair, migration, bridge /health, rollback and purge'
    $a=[Reflection.Assembly]::LoadFrom($exe)
    $t=$a.GetType('Setup')
    $sf=[Reflection.BindingFlags]'Static,NonPublic'
    $iflags=[Reflection.BindingFlags]'Instance,NonPublic'
    $guide=Join-Path $homeDir 'relay-windows-guide.html'
    Set-Content -LiteralPath $guide -Value '<!doctype html><title>Test</title>' -Encoding ASCII
    $fields=@{'Root'=$homeDir;'Installed'=$exe;'Menu'=$menu;'Guide'=$guide;'Stage'=(Join-Path $homeDir 'stage')}
    foreach($k in $fields.Keys){$t.GetField($k,$sf).SetValue($null,$fields[$k])}
    foreach($k in $fields.Keys){if($t.GetField($k,$sf).GetValue($null) -ne $fields[$k]){throw "Unchanged $k"}}
    $t.GetMethod('Prepare',$sf).Invoke($null,@())
    $widget=$t.GetMethod('WidgetArgs',$sf).Invoke($null,@())
    $ps=$t.GetMethod('PowerShell',$sf).Invoke($null,@())
    $ws=New-Object -ComObject WScript.Shell
    $labels=@('MultiTool Relay','MultiTool Relay Setup','Руководство')
    $paths=@($ps,$exe,$guide)
    $argsx=@($widget,"--maintenance","")
    for($i=0;$i -lt 3;$i++){
       $t.GetMethod('Link',$sf).Invoke($null,@($labels[$i].ToString(),$paths[$i].ToString(),$argsx[$i].ToString()))
       $link=$ws.CreateShortcut((Join-Path $menu ($labels[$i]+'.lnk')))
       if($link.TargetPath -ne $paths[$i] -or $link.Arguments -ne $argsx[$i]){throw ('shortcut mismatch: '+$labels[$i])}
    }
    $t.GetMethod('CleanWidgetLink',$sf).Invoke($null,@())
    if((Get-ChildItem -LiteralPath $menu).Count -ne 2){throw 'Invalid cleanup'}
    'PASS: sandbox Start menu widget, maintenance and offline guide; widget-only cleanup'
    $w=[Activator]::CreateInstance($t,$true)
    $t.GetMethod('Init',$iflags).Invoke($w,@())
    $wnd=$t.GetField('w',$iflags).GetValue($w)
    foreach($mask in 0..7){
        $data=New-Object 'System.Collections.Generic.Dictionary[string,object]'
        $data['multi']=[bool]($mask -band 4)
        $data['t3']=[bool]($mask -band 2)
        $data['cli']=[bool]($mask -band 1)
        $data['desktop']=$data['cli']
        $data['exists']=$true;$data['backup']=$true;$data['installed']=$false
        $t.GetMethod('ShowSelection',$iflags).Invoke($w,@($data.PSObject.BaseObject))
        $available=$data['multi'] -and ($data['cli'] -or $data['t3'])
        if($wnd.FindName('Next').IsEnabled -ne $available){throw "install enabled mismatch $mask"}
        $expected=@('','opencode','t3','both')[($mask -band 3)]
        if($t.GetField('target',$iflags).GetValue($w) -ne $expected){throw "target mismatch: $mask"}
    }
    $data['installed']=$true
    foreach($target in 't3','opencode','both','unknown'){
        $data['target']=$target
        $t.GetMethod('ShowSelection',$iflags).Invoke($w,@($data.PSObject.BaseObject))
        $expected=if($target -eq 'unknown'){''}else{$target}
        if($t.GetField('target',$iflags).GetValue($w) -ne $expected){throw "upgrade target mismatch: $target"}
    }
    $data['target']='both';$data['t3']=$false
    $t.GetMethod('ShowSelection',$iflags).Invoke($w,@($data.PSObject.BaseObject))
    if($wnd.FindName('Next').IsEnabled){throw 'A partially detected upgrade must not preselect another mode'}
    'PASS: setup retains recognized targets and does not guess an unknown upgrade mode'
    $t.GetMethod('Maintenance',$iflags).Invoke($w,@())
    if(!$wnd.FindName('Undo').IsEnabled -or !$wnd.FindName('Disable').IsEnabled -or !$wnd.FindName('Erase').IsEnabled){throw 'maintenance'}
    'PASS: 8 WPF states, T3/OpenCode targets, missing MultiTool gates and maintenance options'
    # The only close target in this test is an invisible dummy with a unique name.
    $name='RlyQA'+[Guid]::NewGuid().ToString("N").Substring(0,8)
    $names=$t.GetField('ClientNames',$sf)
    $names.SetValue($null,[string[]]@($name))
    if(($names.GetValue($null) -join ',') -cne $name){throw 'client isolation failed'}
    $bases=$t.GetField("DesktopBases",$sf)
    $bases.SetValue($null,[string[]]@($dir,$homeDir))
    $folders=$t.GetField("DesktopFolders",$sf).GetValue($null)
    $folders.Add($name,[IO.Path]::GetFileName($homeDir))
    $testExe=Join-Path $homeDir ($name+'.exe')
    $dummy=@"
using System;
using System.Windows.Forms;
using System.IO;
using System.Drawing;
[assembly:System.Reflection.AssemblyProduct("$name")]
class NoFocusForm:Form {
    // WS_EX_TOOLWINDOW hides the taskbar button without creating a hidden owner,
    // which would disqualify it from Process.MainWindowHandle.
    protected override CreateParams CreateParams {
        get{var p=base.CreateParams;p.ExStyle=(p.ExStyle&~0x40000)|0x80;return p;}
    }
    protected override bool ShowWithoutActivation {get{return true;}}
    [STAThread] public static void Main(){
        Environment.CurrentDirectory=AppDomain.CurrentDomain.BaseDirectory;
        var form=new NoFocusForm{Opacity=0,StartPosition=FormStartPosition.Manual,Location=new Point(-25000,-25000)};
        form.FormClosing+=delegate(object o,FormClosingEventArgs e){
            File.AppendAllText("request","x");
            if(File.Exists("refuse"))e.Cancel=true;
            else Application.ExitThread();
        };
        DateTime end=DateTime.UtcNow.AddSeconds(40);
        var timer=new Timer{Interval=50};
        timer.Tick+=delegate {
            if(File.Exists("finish") || DateTime.UtcNow>end){Application.ExitThread();return;}
            if(File.Exists("show") && !form.Visible){form.Text="QA";form.Show();form.Hide();form.Show();}
        };
        timer.Start();File.AppendAllText("launch-args",Environment.GetCommandLineArgs().Length+"\n");
        File.WriteAllText("ready","");Application.Run();form.Dispose();
    }
}
"@
    Add-Type -TypeDefinition $dummy -ReferencedAssemblies System.Windows.Forms,System.Drawing -OutputAssembly $testExe -OutputType WindowsApplication
    Add-Type -TypeDefinition @"
using System;
using System.Net;
using System.Net.Sockets;
using System.Text;
using System.Threading;
public static class RelayTestListener {
    public static int Start(string json) {
        var listener=new TcpListener(IPAddress.Loopback,0);
        listener.ExclusiveAddressUse=true;listener.Start();
        int port=((IPEndPoint)listener.LocalEndpoint).Port;
        ThreadPool.QueueUserWorkItem(delegate {
            try{
                var start=DateTime.UtcNow;
                while(!listener.Pending()){
                    if((DateTime.UtcNow-start).TotalSeconds>6)return;
                    Thread.Sleep(10);
                }
                using(var c=listener.AcceptTcpClient())
                using(var stream=c.GetStream()){
                    stream.ReadTimeout=2000;var bytes=new byte[8192];
                    string request=Encoding.ASCII.GetString(bytes,0,stream.Read(bytes,0,bytes.Length));
                    if(!request.StartsWith("GET /status-data ") || request.ToLowerInvariant().Contains("authorization:"))return;
                    byte[] response=Encoding.ASCII.GetBytes("HTTP/1.0 200 OK\r\nContent-Length: "+json.Length+"\r\n\r\n"+json);
                    stream.Write(response,0,response.Length);
                }
            }catch(Exception){}finally{listener.Stop();}
        });
        return port;
    }
}
"@
    $runtime=Join-Path $homeDir 'runtime.json'
    function Set-TestPort([int]$port){[IO.File]::WriteAllText($runtime,'{"port":'+$port+'}')}
    function Set-FreePort {
        $probe=[Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback,0)
        $probe.Start()
        try{Set-TestPort $probe.LocalEndpoint.Port}finally{$probe.Stop()}
    }
    function Wait-For([scriptblock]$condition,[string]$description){
        $deadline=[DateTime]::UtcNow.AddSeconds(6)
        while(!(& $condition)){
            if([DateTime]::UtcNow -gt $deadline){throw "Timeout: $description"}
            Start-Sleep -Milliseconds 50
        }
    }
    $restartClient=$t.GetNestedType('RestartClient',[Reflection.BindingFlags]::NonPublic)
    $listType=[Collections.Generic.List[object]].GetGenericTypeDefinition().MakeGenericType([type[]]@($restartClient))
    $restartList=[Activator]::CreateInstance($listType)
    function Ask-Close($snapshot,[bool]$allowed,[int]$wait=500){
        $parameters=New-Object object[] 4
        $parameters[0]=$snapshot;$parameters[1]=$allowed;$parameters[2]=$wait;$parameters[3]=$restartList
        return ,$t.GetMethod('CloseApproved',$sf).Invoke($null,$parameters)
    }
    function Restore-ClosedApps {
        $arguments=New-Object object[] 1
        $arguments[0]=$restartList
        $message=$t.GetMethod('RestoreClosedClients',$sf).Invoke($null,$arguments)
        if($message -ne "" -or $restartList.Count -ne 0){throw "restore failed: $message"}
    }
    $scan=$t.GetMethod('RunningClients',$sf)
    $closeRequest=Join-Path $homeDir 'request'
    $refuse=Join-Path $homeDir 'refuse'
    [IO.File]::WriteAllText((Join-Path $homeDir 'enabled'),'1')
    Set-FreePort
    if($scan.Invoke($null,@()).Length){throw 'dummy name collision'}
    $proc=Start-Process -FilePath $testExe -WorkingDirectory $homeDir -WindowStyle Hidden -PassThru
    try{
        Wait-For {Test-Path -LiteralPath (Join-Path $homeDir 'ready')} 'dummy startup'
        $list=$scan.Invoke($null,@())
        if($list.Length -ne 1 -or $list[0].Id -ne $proc.Id -or $list[0].Handle -ne [IntPtr]::Zero){throw 'hidden process must be manual'}
        $left=Ask-Close $list $true 100
        if(!$left.Length -or $proc.HasExited -or (Test-Path $closeRequest)){throw 'closed tray process'}
        [IO.File]::WriteAllText((Join-Path $homeDir 'show'),'')
        Wait-For {$scan.Invoke($null,@())[0].Handle -ne [IntPtr]::Zero} 'window discovery'
        $list=$scan.Invoke($null,@())
        $dlg=$t.GetMethod('CloseDialog',$iflags).Invoke($w,(,$list))
        $actions=$dlg.Content.Children[$dlg.Content.Children.Count-1]
        if($dlg.Content.Children[1].Text -ne $name -or !$actions.Children[0].IsCancel -or !$actions.Children[0].IsDefault -or $actions.Children[1].IsDefault){throw 'dialog not explicit'}
        $dlg.Close()
        $left=Ask-Close $list $false
        if(!$left.Length -or $proc.HasExited -or (Test-Path $closeRequest)){throw 'request sent after refusal'}
        $list[0].Started++
        $left=Ask-Close $list $true 100
        if(!$left.Length -or $proc.HasExited -or (Test-Path $closeRequest)){throw 'stale process accepted'}
        $list=$scan.Invoke($null,@())
        foreach($sample in '{"status":"ok","queue":{"running":1,"queued":0},"active":{}}','{"status":"ok","queue":{"running":0,"queued":1},"active":null}','{}'){
            Set-TestPort ([RelayTestListener]::Start($sample))
            $blocked=$false
            try{$left=Ask-Close $list $true 100}catch{$blocked=$true}
            if(!$blocked -or $proc.HasExited -or (Test-Path $closeRequest)){throw 'busy or invalid probe accepted'}
        }
        Set-TestPort ([RelayTestListener]::Start('{"status":"ok","queue":{"running":0,"queued":0},"active":null}'))
        $t.GetMethod('CheckIdle',$sf).Invoke($null,@())
        Set-FreePort
        [IO.File]::WriteAllText($refuse,'')
        $left=Ask-Close $list $true
        if(!$left.Length -or $proc.HasExited -or [IO.File]::ReadAllText($closeRequest) -ne 'x'){throw 'refusal ignored'}
        Restore-ClosedApps
        if(@(Get-Process -Name $name).Count -ne 1){throw 'refusing app was restarted'}
        [IO.File]::Delete($refuse)
        $left=Ask-Close $list $true 4000
        if($left.Length -or !$proc.WaitForExit(1500) -or [IO.File]::ReadAllText($closeRequest) -ne 'xx'){throw 'normal close failed'}
        'PASS: consented windows only; tray, no, PID reuse, busy, queued, malformed, idle, refusal and graceful close'
        Restore-ClosedApps
        $argsLog=Join-Path $homeDir 'launch-args'
        Wait-For {@([IO.File]::ReadAllLines($argsLog)).Count -eq 2} 'verified restart'
        if(([IO.File]::ReadAllLines($argsLog) -join ',') -ne '1,1'){throw 'wizard replayed arguments'}
        $revived=Get-Process -Name $name
        if($revived.Id -eq $proc.Id){throw 'app was not rebuilt as a new process'}
        'PASS: only the consented stopped process is relaunched, without arguments'

        # Two distinct products. If one vetoes exit, installation is cancelled
        # and only the other successfully stopped process is restored.
        $otherName='RlyQA'+[Guid]::NewGuid().ToString("N").Substring(0,8)
        $otherFolder=Join-Path $homeDir 'other'
        [IO.Directory]::CreateDirectory($otherFolder)|Out-Null
        $otherPath=Join-Path $otherFolder ($otherName+'.exe')
        $folders.Add($otherName,'other')
        Add-Type -TypeDefinition $dummy.Replace($name,$otherName).Replace('NoFocusForm','SecondNoFocusForm') -ReferencedAssemblies System.Windows.Forms,System.Drawing -OutputAssembly $otherPath -OutputType WindowsApplication
        $names.SetValue($null,[string[]]@($name,$otherName))
        [IO.File]::WriteAllText((Join-Path $otherFolder 'show'),'')
        [IO.File]::WriteAllText((Join-Path $otherFolder 'refuse'),'')
        $other=Start-Process -FilePath $otherPath -WorkingDirectory $otherFolder -WindowStyle Hidden -PassThru
        try{
            Wait-For {$snapshot=$scan.Invoke($null,@()); $snapshot.Length -eq 2 -and @($snapshot|Where-Object Handle -NE ([IntPtr]::Zero)).Count -eq 2} 'two visible dummy apps'
            $left=Ask-Close ($scan.Invoke($null,@())) $true 2000
            if(@($left).Count -ne 1 -or $left[0].Id -ne $other.Id -or !$revived.WaitForExit(1000)){throw 'unexpected partial close result'}
            Restore-ClosedApps
            Wait-For {@([IO.File]::ReadAllLines($argsLog)).Count -eq 3} 'restoration after cancelled update'
            if($other.HasExited -or @(Get-Process -Name $otherName).Count -ne 1){throw 'refusing second app was restarted'}
            'PASS: a partial close restores only the closed app when the other app vetoes'
        }finally{
            [IO.File]::WriteAllText((Join-Path $otherFolder 'finish'),'')
            if(!$other.WaitForExit(5000)){throw 'second dummy failed to exit'}
            $other.Dispose()
        }
    }finally{
        [IO.File]::WriteAllText((Join-Path $homeDir 'finish'),'')
        if(!$proc.WaitForExit(6000)){throw 'dummy did not exit normally'}
        $proc.Dispose()
        if($revived){$revived.Dispose()}
        foreach($remaining in @(Get-Process -Name $name -ErrorAction SilentlyContinue)){
            try{if(!$remaining.WaitForExit(6000)){throw 'restored dummy still running'}}finally{$remaining.Dispose()}
        }
    }
} finally {
    if ([IO.Path]::GetDirectoryName($homeDir) -eq $dir -and [IO.Path]::GetFileName($homeDir) -match '^relay-wizard-test-[a-f0-9]{32}$' -and
        ((Get-Item -LiteralPath $homeDir).Attributes -band [IO.FileAttributes]::ReparsePoint) -eq 0) {
        Remove-Item -LiteralPath $homeDir -Recurse -Force
    }
}
