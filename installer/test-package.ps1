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
    foreach ($flag in 'ok','repair','rollback','disable','purge','bridgeImports','health','sideBySideABI') {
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
        $data['exists']=$true;$data['backup']=$true;$data['installed']=$true
        $t.GetMethod('ShowSelection',$iflags).Invoke($w,@($data.PSObject.BaseObject))
        $available=$data['multi'] -and ($data['cli'] -or $data['t3'])
        if($wnd.FindName('Next').IsEnabled -ne $available){throw "install enabled mismatch $mask"}
        $expected=@('','opencode','t3','both')[($mask -band 3)]
        if($t.GetField('target',$iflags).GetValue($w) -ne $expected){throw "target mismatch: $mask"}
    }
    $t.GetMethod('Maintenance',$iflags).Invoke($w,@())
    if(!$wnd.FindName('Undo').IsEnabled -or !$wnd.FindName('Disable').IsEnabled -or !$wnd.FindName('Erase').IsEnabled){throw 'maintenance'}
    'PASS: 8 WPF states, T3/OpenCode targets, missing MultiTool gates and maintenance options'
} finally {
    if ([IO.Path]::GetDirectoryName($homeDir) -eq $dir -and [IO.Path]::GetFileName($homeDir) -match '^relay-wizard-test-[a-f0-9]{32}$' -and
        ((Get-Item -LiteralPath $homeDir).Attributes -band [IO.FileAttributes]::ReparsePoint) -eq 0) {
        Remove-Item -LiteralPath $homeDir -Recurse -Force
    }
}
