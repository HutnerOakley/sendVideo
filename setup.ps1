param([string]$WheelDir)
$ErrorActionPreference = 'Stop'
if ($WheelDir) { $WheelDir = (Resolve-Path -LiteralPath $WheelDir).Path }
Push-Location -LiteralPath $PSScriptRoot
try {
    $python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
    $probe = "import sys,struct; sys.exit(0 if sys.platform=='win32' and sys.version_info[:2]==(3,12) and struct.calcsize('P')==8 else 1)"
    if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
        $launchers = Get-Command -Name python.exe,py.exe -CommandType Application -All -ErrorAction SilentlyContinue
        foreach ($launcher in $launchers) {
            $arguments = @()
            if ($launcher.Name -eq 'py.exe') { $arguments = @('-3.12') }
            & $launcher.Source @arguments -c $probe
            if ($LASTEXITCODE -ne 0) { continue }
            & $launcher.Source @arguments -m venv .venv
            if ($LASTEXITCODE -ne 0) { throw 'Could not create .venv.' }
            break
        }
        if (-not (Test-Path -LiteralPath $python)) {
            throw 'Install Windows Python 3.12 x64 and enable python.exe or py -3.12.'
        }
    }
    & $python -c $probe
    if ($LASTEXITCODE -ne 0) { throw 'Existing .venv needs Python 3.12 x64. Move it aside and run setup.ps1 again.' }
    $pipArgs = @('install','--disable-pip-version-check','-r','requirements.txt')
    if ($WheelDir) { $pipArgs += @('--no-index','--find-links',$WheelDir) }
    & $python -X utf8 -m pip @pipArgs
    if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed. Check the package index or offline wheel directory.' }
    New-Item -ItemType Directory -Force -Path work,projects | Out-Null
    & "$PSScriptRoot\check-env.ps1"
} finally {
    Pop-Location
}
