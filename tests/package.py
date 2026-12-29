"""Package only known distributable files. Verify a clean extraction in a Chinese path."""
from pathlib import Path
import zipfile, tempfile, subprocess
base=Path(__file__).resolve().parents[1]
source=base/"work/bundle/SendVideo"
package=base/"dist/SendVideo-0.5-win64.zip"
# Stage and verify before replacing a previously working release.
with tempfile.TemporaryDirectory(dir=base/"work",prefix="便携 验证") as tmp:
    candidate=Path(tmp)/package.name
    with zipfile.ZipFile(candidate,"w",compression=zipfile.ZIP_DEFLATED,compresslevel=2) as z:
        for root,names in [
            (source,["SendVideo.exe","_internal"]),
            (base,["使用说明.txt","requirements.txt","workflows/image.json","workflows/video.json",
                   "workflows/text_image.json","workflows/text_video.json",
                   "models/mosaic-9.onnx","models/vosk-model-small-cn-0.22","docs",
                   "examples/测试片.mp4","examples/测试片.srt"])]:
            for name in names:
                p=root/name
                assert p.exists(),name
                for f in sorted(p.rglob("*")) if p.is_dir() else [p]:
                    if f.is_file():
                        z.write(f,Path("SendVideo")/f.relative_to(root))
    with zipfile.ZipFile(candidate) as z:
        z.extractall(tmp)
    dest=Path(tmp)/"SendVideo"
    assert not any((dest/name).exists() for name in ("settings.json","projects","selftest"))
    ret=subprocess.run([dest/"SendVideo.exe","--self-test"],cwd=tmp,timeout=150,creationflags=subprocess.CREATE_NO_WINDOW)
    text=(dest/"selftest/result.txt").read_text("utf8")
    print(text)
    assert ret.returncode==0 and text.startswith("PASS  V0.5")
    candidate.replace(package)
print(package.stat().st_size)
