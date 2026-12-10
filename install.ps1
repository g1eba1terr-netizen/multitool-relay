[CmdletBinding(DefaultParameterSetName='Install')]
param(
  [Parameter(ParameterSetName='Uninstall')][switch]$Uninstall,
  [Parameter(ParameterSetName='Rollback')][switch]$Rollback,
  [Parameter(Mandatory,ParameterSetName='Doctor')][switch]$Doctor,
  [Parameter(ParameterSetName='Doctor')][switch]$Live
)
$ErrorActionPreference='Stop'
$python=(Get-Command python.exe -ErrorAction Stop).Source
$flags=@()
if($Uninstall){$flags+='--uninstall'}
if($Rollback){$flags+='--rollback'}
if($Doctor){$flags+='--doctor'}
if($Live){$flags+='--live'}
& $python (Join-Path $PSScriptRoot 'setup_global.py') @flags
exit $LASTEXITCODE
