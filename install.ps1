[CmdletBinding(DefaultParameterSetName='Install')]
param(
  [Parameter(ParameterSetName='Uninstall')][switch]$Uninstall,
  [Parameter(ParameterSetName='Uninstall')][switch]$Purge,
  [Parameter(ParameterSetName='Rollback')][switch]$Rollback,
  [Parameter(ParameterSetName='Status')][switch]$Status,
  [Parameter(ParameterSetName='Monitor')][switch]$Monitor,
  [Parameter(ParameterSetName='Widget')][switch]$Widget,
  [Parameter(Mandatory,ParameterSetName='Doctor')][switch]$Doctor,
  [Parameter(ParameterSetName='Doctor')][switch]$Live,
  [Parameter(ParameterSetName='Install')]
  [Parameter(ParameterSetName='Uninstall')]
  [Parameter(ParameterSetName='Doctor')][switch]$T3,
  [Parameter(ParameterSetName='Install')][ValidateSet('OpenCode','T3','Both')][string]$Target,
  [Parameter(ParameterSetName='Install')][string]$OpenCodeBinary
)
$ErrorActionPreference='Stop'
if($Purge -and -not $Uninstall){throw '-Purge requires -Uninstall.'}
if($Target -and $T3){throw 'Choose either -Target or the legacy -T3 switch.'}
if(-not ($Uninstall -or $Rollback -or $Doctor -or $Status -or $Monitor -or $Widget -or $T3 -or $Target)){
  Write-Host '1. OpenCode only'
  Write-Host '2. T3 Code only'
  Write-Host '3. OpenCode and T3 Code'
  $choices=@{'1'='OpenCode';'2'='T3';'3'='Both'}
  Write-Host 'Choose 1, 2 or 3 (Enter to cancel): ' -NoNewline
  $choice=[Console]::ReadLine()
  if(-not $choice){exit 0}
  $Target=$choices[$choice.Trim()]
  if(-not $Target){throw 'Choose 1, 2 or 3, or pass -Target OpenCode, T3 or Both.'}
}

$python=(Get-Command python.exe -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1).Source
$pythonArguments=@()
$pythonCheck="import sys; sys.exit(not (sys.implementation.name == 'cpython' and (3, 11) <= sys.version_info[:2] <= (3, 14) and sys.maxsize > 2**32))"
function Test-RelayPython([string]$Executable, [string[]]$LauncherArguments){
  try{
    & $Executable @LauncherArguments -I -c $pythonCheck *> $null
    return $LASTEXITCODE -eq 0
  }catch{
    return $false
  }
}
if(-not $python -or $python -like '*\Microsoft\WindowsApps\*' -or -not (Test-RelayPython $python)){
  $python=$null
}
if(-not $python){
  $launcher=(Get-Command py.exe -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1).Source
  if($launcher){
    foreach($version in '-3.14','-3.13','-3.12','-3.11'){
      if(Test-RelayPython $launcher @($version)){
        $python=$launcher
        $pythonArguments=@($version)
        break
      }
    }
  }
}
if(-not $python){throw 'Install 64-bit CPython 3.11 to 3.14 with pip from https://www.python.org/downloads/windows/, then reopen PowerShell.'}

$flags=$pythonArguments+@('-B',(Join-Path $PSScriptRoot 'setup_global.py'))
if($Uninstall){$flags+='--uninstall'}
if($Purge){$flags+='--purge'}
if($Rollback){$flags+='--rollback'}
if($Status){$flags+='--status'}
if($Monitor){$flags+='--monitor'}
if($Widget){$flags+='--widget'}
if($Doctor){$flags+='--doctor'}
if($Live){$flags+='--live'}
if($T3){$flags+='--t3'}
if($Target){$flags+=@('--target',$Target.ToLowerInvariant())}
if($OpenCodeBinary){
  $flags+=@('--opencode-binary',$OpenCodeBinary)
}
& $python @flags
exit $LASTEXITCODE
