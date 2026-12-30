$ErrorActionPreference = 'Stop'
Push-Location -LiteralPath $PSScriptRoot
try {
    if (Test-Path -LiteralPath .venv\Scripts\python.exe) { & .\check-env.ps1 } else { & .\setup.ps1 }
    $manual = Join-Path $PSScriptRoot '使用说明.txt'
    if (-not (Test-Path -LiteralPath $manual)) { throw 'Missing user manual.' }
    New-Item -ItemType Directory -Force -Path work | Out-Null
    & .\.venv\Scripts\python.exe -X utf8 -m PyInstaller --noconfirm --noupx --windowed --version-file "$PSScriptRoot\src\windows_version.rc" --onedir --name SendVideo --distpath work\bundle --workpath work\build --specpath work --hidden-import imageio_ffmpeg.binaries --collect-all imageio_ffmpeg --collect-binaries vosk --add-data "$PSScriptRoot\.venv\Lib\site-packages\cv2\data\haarcascade_frontalface_default.xml;cv2/data" --hidden-import _cffi_backend --exclude-module tkinter --exclude-module PySide6.QtQml --exclude-module PySide6.QtQuick src\app.py
    if ($LASTEXITCODE) { throw "Build failed" }
    $release = 'dist\SendVideo'
    $exe = Join-Path $PSScriptRoot "$release\SendVideo.exe"
    if (Test-Path -LiteralPath $exe) {
        try {
            $handle = [IO.File]::Open($exe, 'Open', 'ReadWrite', 'None')
            $handle.Dispose()
        } catch [IO.IOException] {
            throw "Close SendVideo before updating $exe. The installed files have not been changed."
        }
    }
    New-Item -ItemType Directory -Force $release | Out-Null
    # Leave unchanged DLLs in place, even when a running process holds them open.
    $runtime = (Resolve-Path -LiteralPath 'work\bundle\SendVideo\_internal').Path
    foreach ($file in Get-ChildItem -LiteralPath $runtime -Recurse -File -Force) {
        $target = Join-Path "$release\_internal" $file.FullName.Substring($runtime.Length + 1)
        if ((Test-Path -LiteralPath $target -PathType Leaf) -and
            (Get-FileHash -LiteralPath $target).Hash -eq (Get-FileHash -LiteralPath $file.FullName).Hash) { continue }
        New-Item -ItemType Directory -Force -Path (Split-Path -Parent $target) | Out-Null
        Copy-Item -LiteralPath $file.FullName -Destination $target -Force
    }
    Copy-Item -LiteralPath 'work\bundle\SendVideo\SendVideo.exe' -Destination $release -Force
    New-Item -ItemType Directory -Force -Path $release\models,$release\examples | Out-Null
    Copy-Item -LiteralPath models\mosaic-9.onnx,models\vosk-model-small-cn-0.22 -Destination $release\models -Recurse -Force
    Copy-Item -LiteralPath 'examples\测试片.mp4','examples\测试片.srt' -Destination $release\examples -Force
    Copy-Item -LiteralPath docs -Destination $release -Recurse -Force
    New-Item -ItemType Directory -Force $release\workflows | Out-Null
    foreach ($file in Get-Item -LiteralPath workflows\image.json,workflows\video.json,workflows\text_image.json,workflows\text_video.json) {
        $target = Join-Path "$release\workflows" $file.Name
        if (-not (Test-Path -LiteralPath $target)) {
            Copy-Item -LiteralPath $file.FullName -Destination $target
        }
    }
    Copy-Item -LiteralPath requirements.txt -Destination $release -Force
    Copy-Item -LiteralPath $manual -Destination $release -Force
    Write-Output "$release\SendVideo.exe"
} finally {
    Pop-Location
}
