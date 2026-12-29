param([switch]$SelfTest)
$ErrorActionPreference = 'Stop'
$python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) { & "$PSScriptRoot\setup.ps1" }
$arguments = @('-X','utf8',"$PSScriptRoot\src\app.py")
if ($SelfTest) { $arguments += '--self-test' }
& $python @arguments
if ($LASTEXITCODE -ne 0) { throw 'SendVideo failed. For self-test details see selftest\result.txt.' }
if ($SelfTest) { Get-Content -LiteralPath "$PSScriptRoot\selftest\result.txt" -Encoding UTF8 }
