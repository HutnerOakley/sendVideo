$ErrorActionPreference = 'Stop'
Push-Location -LiteralPath $PSScriptRoot
try {
    $python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
    if (-not (Test-Path -LiteralPath $python)) { throw 'Run .\setup.ps1 first.' }
    $check = @'
import importlib.metadata as meta
from pathlib import Path
import struct, sys, subprocess
if sys.platform != 'win32' or sys.version_info[:2] != (3, 12) or struct.calcsize('P') != 8:
    sys.exit('Expected Windows Python 3.12 x64.')
print('Python', sys.version.split()[0], sys.executable)
for line in Path('requirements.txt').read_text('utf8').splitlines():
    if not line.strip() or line.lstrip().startswith('#'):
        continue
    name, version = line.split('==')
    if meta.version(name) != version:
        sys.exit('Version mismatch: ' + line)
import cv2, imageio_ffmpeg, vosk, PyInstaller
from PySide6.QtWidgets import QApplication
from PySide6.QtMultimedia import QMediaPlayer
sys.path.insert(0, 'src')
from routing import DEFAULT, workflow
for stage in ('image', 'video'):
    workflow(DEFAULT, stage)
    workflow(DEFAULT, 'text_'+stage, 'text_'+stage+'.json')
for name in ('src/windows_version.rc','examples/\u6d4b\u8bd5\u7247.mp4','examples/\u6d4b\u8bd5\u7247.srt',
             'models/mosaic-9.onnx','models/vosk-model-small-cn-0.22/am/final.mdl',
             'models/vosk-model-small-cn-0.22/graph/HCLr.fst','models/vosk-model-small-cn-0.22/graph/Gr.fst'):
    if not Path(name).is_file() or Path(name).stat().st_size < 1024 and name.endswith(('.onnx','.fst','.mdl')):
        sys.exit('Missing resource or model placeholder: ' + name)
subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), '-version'], stdout=subprocess.DEVNULL, check=True)
print('PASS: dependencies, imports, FFmpeg, model files, examples and workflow templates')
'@
    & $python -X utf8 -c $check
    if ($LASTEXITCODE -ne 0) { throw 'Environment check failed. Check the reported files or run .\setup.ps1.' }
    & $python -X utf8 -m pip check
    if ($LASTEXITCODE -ne 0) { throw 'Dependency conflict. Run .\setup.ps1.' }
} finally {
    Pop-Location
}
