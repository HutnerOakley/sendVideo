$ErrorActionPreference = 'Stop'
& "$PSScriptRoot\build.ps1"
& "$PSScriptRoot\.venv\Scripts\python.exe" -X utf8 "$PSScriptRoot\tests\package.py"
if ($LASTEXITCODE -ne 0) { throw 'Portable package verification failed.' }
Write-Host "Verified release: $PSScriptRoot\dist\SendVideo-1.3-win64.zip"
