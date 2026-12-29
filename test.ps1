$ErrorActionPreference = 'Stop'
Push-Location -LiteralPath $PSScriptRoot
try {
    if (Test-Path -LiteralPath .venv\Scripts\python.exe) { & .\check-env.ps1 } else { & .\setup.ps1 }
    New-Item -ItemType Directory -Force -Path work | Out-Null
    foreach ($test in @('check_media','gui','home','providers','settings','library','original')) {
        Write-Host "Running tests\$test.py"
        & .\.venv\Scripts\python.exe -X utf8 "tests\$test.py"
        if ($LASTEXITCODE -ne 0) { throw "FAILED: $test" }
    }
    Write-Host 'PASS: all seven test suites'
} finally {
    Pop-Location
}
