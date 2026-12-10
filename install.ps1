[CmdletBinding(DefaultParameterSetName='Install')]
param(
  [Parameter(ParameterSetName='Uninstall')][switch]$Uninstall,
  [Parameter(ParameterSetName='Rollback')][switch]$Rollback,
  [Parameter(Mandatory,ParameterSetName='Doctor')][switch]$Doctor,
  [Parameter(ParameterSetName='Doctor')][switch]$Live,
  [Parameter(ParameterSetName='Install')]
  [Parameter(ParameterSetName='Uninstall')]
  [Parameter(ParameterSetName='Doctor')][switch]$T3,
  [Parameter(ParameterSetName='Install')][string]$OpenCodeBinary
)
$ErrorActionPreference='Stop'
$python=(Get-Command python.exe -ErrorAction Stop).Source
$flags=@('-B',(Join-Path $PSScriptRoot 'setup_global.py'))
if($Uninstall){$flags+='--uninstall'}
if($Rollback){$flags+='--rollback'}
if($Doctor){$flags+='--doctor'}
if($Live){$flags+='--live'}
if($T3){$flags+='--t3'}
if($OpenCodeBinary){
  if(-not $T3){throw '-OpenCodeBinary requires -T3.'}
  $flags+=@('--opencode-binary',$OpenCodeBinary)
}
& $python @flags
exit $LASTEXITCODE
