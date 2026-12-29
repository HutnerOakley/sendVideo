$ErrorActionPreference = 'Stop'
Push-Location -LiteralPath $PSScriptRoot
try {
    if (Test-Path -LiteralPath .venv\Scripts\python.exe) { & .\check-env.ps1 } else { & .\setup.ps1 }
    $manual = Join-Path $PSScriptRoot '使用说明.txt'
    if (-not (Test-Path -LiteralPath $manual)) { throw 'Missing user manual.' }
    New-Item -ItemType Directory -Force -Path work | Out-Null
    & .\.venv\Scripts\python.exe -X utf8 -m PyInstaller --noconfirm --noupx --windowed --version-file "$PSScriptRoot\src\windows_version.rc" --onedir --name SendVideo --distpath work\bundle --workpath work\build --specpath work --hidden-import imageio_ffmpeg.binaries --collect-all imageio_ffmpeg --collect-binaries vosk --hidden-import _cffi_backend --exclude-module tkinter --exclude-module PySide6.QtNetwork --exclude-module PySide6.QtQml --exclude-module PySide6.QtQuick src\app.py
    if ($LASTEXITCODE) { throw "Build failed" }
    New-Item -ItemType Directory -Force dist\SendVideo | Out-Null
    Copy-Item -Path work\bundle\SendVideo\* -Destination dist\SendVideo -Recurse -Force
    New-Item -ItemType Directory -Force -Path dist\SendVideo\models,dist\SendVideo\examples | Out-Null
    Copy-Item -LiteralPath models\mosaic-9.onnx,models\vosk-model-small-cn-0.22 -Destination dist\SendVideo\models -Recurse -Force
    Copy-Item -LiteralPath 'examples\测试片.mp4','examples\测试片.srt' -Destination dist\SendVideo\examples -Force
    Copy-Item -LiteralPath docs -Destination dist\SendVideo -Recurse -Force
    New-Item -ItemType Directory -Force dist\SendVideo\workflows | Out-Null
    foreach ($file in Get-Item -LiteralPath workflows\image.json,workflows\video.json,workflows\text_image.json,workflows\text_video.json) {
        $target = Join-Path 'dist\SendVideo\workflows' $file.Name
        if (-not (Test-Path -LiteralPath $target)) {
            Copy-Item -LiteralPath $file.FullName -Destination $target
        }
    }
    Copy-Item -LiteralPath requirements.txt -Destination dist\SendVideo -Force
    Copy-Item -LiteralPath $manual -Destination dist\SendVideo -Force
    Write-Output "dist\SendVideo\SendVideo.exe"
} finally {
    Pop-Location
}
