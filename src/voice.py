"""原创配音和混音。时间线以帧计，音频统一为 24 kHz 单声道。"""
import base64
import math
import os
import subprocess
import wave

import numpy as np
from pathlib import Path

from engines import fingerprint, request
from media import FPS, run
from routing import api_base, address

RATE=24000
SAMPLES=RATE//FPS
SPEECH=r"""
$ErrorActionPreference='Stop'
[Console]::OutputEncoding=[Text.Encoding]::UTF8
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$type=[Windows.Media.SpeechSynthesis.SpeechSynthesizer,Windows.Media.SpeechSynthesis,ContentType=WindowsRuntime]
$voices=$type::AllVoices
if (!$env:SV_DEST) {
    $voices | ForEach-Object { $_.DisplayName }
    exit
}
$v=$voices | Where-Object DisplayName -eq $env:SV_VOICE | Select-Object -First 1
if (!$v) {throw 'Voice unavailable'}
$s=New-Object Windows.Media.SpeechSynthesis.SpeechSynthesizer
$s.Voice=$v
$method=[System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.IsGenericMethod -and $_.GetGenericArguments().Count -eq 1
} | Select-Object -First 1
$op=$s.SynthesizeTextToStreamAsync([Text.Encoding]::UTF8.GetString([Convert]::FromBase64String([Console]::In.ReadToEnd())))
$stream=$method.MakeGenericMethod([Windows.Media.SpeechSynthesis.SpeechSynthesisStream]).Invoke($null,@($op)).Result
$f=[IO.File]::Create($env:SV_DEST)
try { [IO.WindowsRuntimeStreamExtensions]::AsStreamForRead($stream).CopyTo($f) }
finally { $f.Dispose(); $stream.Dispose(); $s.Dispose() }
"""

def windows_voice(text="",name="",dest=""):
    exe=Path(os.environ["SystemRoot"])/"System32/WindowsPowerShell/v1.0/powershell.exe"
    out=subprocess.run([exe,"-NoProfile","-NonInteractive","-Command",SPEECH],
        input=base64.b64encode(text.encode()),capture_output=True,timeout=90,
        env=dict(os.environ,SV_VOICE=name,SV_DEST=str(dest)),creationflags=subprocess.CREATE_NO_WINDOW)
    if out.returncode:
        raise ValueError("Windows 配音不可用，请检查语音包或更换音色 "+name)
    return out.stdout.decode("utf-8-sig").splitlines()

def duration(path):
    with wave.open(str(path),"rb") as w:
        return math.ceil(w.getnframes()/SAMPLES)

def speak(folder,cfg,keys,route,name,line):
    key,model=route
    base=api_base(address(cfg,key)) if key!="local" else ""
    target=folder/("voice_"+fingerprint(route,base,name,line)+".wav")
    if not target.exists():
        src=folder/"speech.tmp"
        if key=="local":
            windows_voice(line,name,src)
        else:
            headers={}
            if keys.get(key):
                headers["Authorization"]="Bearer "+keys[key]
            src.write_bytes(request("POST",base+"/audio/speech",headers=headers,
                json={"model":model,"input":line,"voice":name,"response_format":"wav"}).content)
        tmp=folder/"normalized.wav"
        run("-i",src,"-vn","-ar",RATE,"-ac",1,"-c:a","pcm_s16le",tmp)
        src.unlink()
        if not duration(tmp):
            raise ValueError("配音未产生音频")
        tmp.replace(target)
    return target

def mix(folder,p,report):
    """Assemble lines at exact frame boundaries, then mix the optional music bed."""
    dry=folder/"dialogue.wav"
    offset=0
    captions=[]
    with wave.open(str(dry),"wb") as writer:
        writer.setparams((1,2,RATE,0,"NONE",""))
        for i,shot in enumerate(p["shots"]):
            report(f"混音 · 第 {i+1} 镜",int(i*100/len(p["shots"])))
            total=shot["frames"]
            used=0
            pieces=[]
            for file,frames,line in shot["lines"]:
                if file:
                    with wave.open(str(folder/file),"rb") as audio:
                        raw=audio.readframes(audio.getnframes())
                    pieces.append(raw.ljust(2*SAMPLES*frames,b"\0"))
                captions.append((round((offset+used)*1000/FPS),round((offset+used+frames)*1000/FPS),line))
                used+=frames
            data=b"".join(pieces).ljust(2*SAMPLES*total,b"\0")
            if shot.get("fx"):
                fx=folder/"effect.wav"
                run("-i",folder/shot["fx"],"-t",total/FPS,"-ar",RATE,"-ac",1,"-c:a","pcm_s16le",fx)
                with wave.open(str(fx),"rb") as f:
                    sound=f.readframes(total*SAMPLES).ljust(len(data),b"\0")
                combined=np.frombuffer(data,np.int16)+np.frombuffer(sound,np.int16)*(p["fx_volume"]/100)
                data=np.clip(combined,-32768,32767).astype(np.int16).tobytes()
            writer.writeframes(data)
            offset+=total
    if p.get("music"):
        mixed=folder/"mix.wav"
        run("-i",dry,"-stream_loop",-1,"-i",folder/p["music"],"-filter_complex",
            f"[1:a]volume={p['music_volume']/100}[bg];[0:a][bg]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95:latency=1",
            "-ar",RATE,"-ac",1,mixed)
        dry=mixed
    return dict(p,original=str(dry),frames=offset,captions=captions if p["subtitles"] else [],crop=True)
