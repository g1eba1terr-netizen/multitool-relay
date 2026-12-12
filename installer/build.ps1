[CmdletBinding()]
param([string]$PythonArchive, [string]$OutputDirectory)
$ErrorActionPreference = 'Stop'
if (-not $OutputDirectory) { $OutputDirectory = Join-Path $PSScriptRoot 'dist' }
if (-not $PythonArchive) {
  $cache = Join-Path $PSScriptRoot '.cache'
  [IO.Directory]::CreateDirectory($cache) | Out-Null
  $PythonArchive = Join-Path $cache 'python-3.14.11-embed-amd64.zip'
  if (-not (Test-Path -LiteralPath $PythonArchive)) {
    $ProgressPreference = 'SilentlyContinue'
    Invoke-WebRequest -UseBasicParsing -Uri 'https://www.python.org/ftp/python/3.14.11/python-3.14.11-embed-amd64.zip' -OutFile $PythonArchive -TimeoutSec 120
  }
}
$python=(Get-Command python.exe -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source
& $python -I -B (Join-Path $PSScriptRoot 'package.py') $PythonArchive $OutputDirectory
if ($LASTEXITCODE -ne 0) { throw 'Building MultiTool Relay Setup failed.' }

