[CmdletBinding()]
param([switch]$Quotas)
$ErrorActionPreference = 'Stop'
$python = (Get-Command python.exe -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) { throw 'Windows Python executable unavailable' }
$widget = Join-Path $PSScriptRoot 'widget.ps1'
$isolated = Join-Path ([IO.Path]::GetTempPath()) ('Relay-Harness-Live-' + [Guid]::NewGuid().ToString('N'))
[void][IO.Directory]::CreateDirectory($isolated)
$runtime = @{ python = $python } | ConvertTo-Json -Compress
[IO.File]::WriteAllText((Join-Path $isolated 'runtime.json'), $runtime, [Text.UTF8Encoding]::new($false))
$view = if ($Quotas) { '-HarnessQuotas' } else { '-Harnesses' }
$hostExe = Join-Path $env:WINDIR 'System32\WindowsPowerShell\v1.0\powershell.exe'
$argsList = '-NoProfile -STA -ExecutionPolicy Bypass -WindowStyle Hidden -File "{0}" -Root "{1}" -Demo -HarnessLivePreview {2} -Expanded -Lang ru' -f $widget,$isolated,$view
Start-Process -FilePath $hostExe -ArgumentList $argsList -WorkingDirectory $PSScriptRoot -WindowStyle Hidden -PassThru
