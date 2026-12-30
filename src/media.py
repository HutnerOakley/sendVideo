"""Local media pipeline. All shot boundaries are integer frames on a 24 fps timeline."""
from functools import lru_cache
import json
import threading
import os
import re
import subprocess
import sys
import wave
from pathlib import Path

import cv2
import imageio_ffmpeg
import numpy as np

ROOT = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parents[1]
FPS = 24
STYLES = {
    "日漫 · 赛璐璐": "日式二维动画，清晰墨线，明快色块，两级赛璐璐阴影",
    "国风 · 水墨": "中国水墨工笔，细腻衣褶，青灰淡彩，宣纸留白",
    "韩漫 · 都市": "韩式都市条漫，纤细勾线，柔和高光，细腻渐变",
    "国漫 · 仙侠": "东方仙侠插画，青绿山水，飘逸织物，金色轮廓光",
    "美漫 · 网点": "美式漫画，粗黑线条，高对比色块，印刷网点",
    "复古 · 暖彩": "手绘复古插画，琥珀暖色，柔和颗粒，棕色阴影",
    "素描 · 黑白": "黑白铅笔素描，纸面纹理，排线明暗",
    "马赛克 · 神经绘画": "彩色几何镶嵌绘画，多彩碎片与粗线条",
    "电影 · 写实": "写实电影光影，真实材质，自然景深",
}
def import_media(report,stage,percent,*args):
    # Poll only this import's FFmpeg process so cancellation also works on long transcodes.
    with subprocess.Popen([imageio_ffmpeg.get_ffmpeg_exe(),"-nostdin","-loglevel","error","-y",*map(str,args)],
                          stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,creationflags=subprocess.CREATE_NO_WINDOW) as proc:
        try:
            while True:
                try:
                    _,err=proc.communicate(timeout=.3)
                    break
                except subprocess.TimeoutExpired:
                    report(stage,percent)
        except BaseException:
            proc.kill()
            proc.communicate()
            raise
        if proc.returncode:
            raise ValueError("无法读取视频，请检查格式、文件完整性或磁盘空间。\n"+err.decode("utf8","replace")[-500:])

def run(*args):
    result = subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-nostdin", "-hide_banner", "-loglevel", "error", "-y", *map(str, args)],
        capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
    if result.returncode:
        raise RuntimeError("FFmpeg 处理失败\n" + result.stderr.decode("utf8", "replace")[-800:])

def save_json(path, data):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2), "utf8")
    temp.replace(path)

def read_img(path):
    img = cv2.imdecode(np.fromfile(path, dtype=np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("图片无法读取 " + str(path))
    return img

def put_img(path, img):
    cv2.imencode(path.suffix, img)[1].tofile(path)

def fit(img, w, h, crop=False):
    ih, iw = img.shape[:2]
    k = (max if crop else min)(w / iw, h / ih)
    small = cv2.resize(img, (max(1, round(iw*k)), max(1, round(ih*k))), interpolation=cv2.INTER_AREA)
    y, x = (small.shape[0]-h)//2, (small.shape[1]-w)//2
    if crop:
        return small[y:y+h, x:x+w].copy()
    if (ih, iw) == (h, w) or small.shape[:2] == (h, w):
        return small
    bg = cv2.resize(cv2.GaussianBlur(cv2.resize(img, (48, 48)), (19, 19), 0), (w,h))
    bg[-y:-y+small.shape[0], -x:-x+small.shape[1]] = small
    return bg

def timecode(t):
    return "%02d:%02d:%02d,%03d" % (t//3600000, t//60000%60, t//1000%60, t%1000)

def captions(src, folder, report):
    srt = src.with_suffix(".srt")
    lines = []
    if srt.is_file():
        try:
            raw = srt.read_text("utf-8-sig")
        except UnicodeError:
            raw = srt.read_text("gb18030")
        for block in re.split(r"\n\s*\n", raw.strip()):
            t = re.search(r"(\d+):(\d\d):(\d\d)[,.](\d{3})\s*-->\s*(\d+):(\d\d):(\d\d)[,.](\d{3})[^\n]*\n(.+)", block, re.S)
            if t:
                def ms(i):
                    a,b,c,d = map(int,t.groups()[i:i+4])
                    return ((a*60+b)*60+c)*1000+d
                lines.append([ms(0), ms(4), t[9].strip()])
        if lines:
            return lines, "同名字幕"
    model = ROOT / "models/vosk-model-small-cn-0.22"
    if not model.exists():
        return [], "未安装中文语音包"
    # Read the original audio, including silence between speakers.
    wav = folder / "voice.wav"
    audio = imageio_ffmpeg.read_frames(str(src))
    try:
        has_audio = next(audio).get("audio_codec")
    finally:
        audio.close()
    if not has_audio:
        return [], "无音轨"
    report("本地识别普通话对白", 8)
    import_media(report,"提取原声",8,"-i",src,"-vn","-ac",1,"-ar",16000,"-c:a","pcm_s16le",wav)
    import vosk
    vosk.SetLogLevel(-1)
    # The Windows Kaldi loader handles ASCII relative paths reliably under a Unicode working directory.
    location = os.path.relpath(model,ROOT) if Path.cwd()==ROOT else str(model)
    rec = vosk.KaldiRecognizer(vosk.Model(location), 16000)
    rec.SetWords(True)
    def collect(raw):
        words = json.loads(raw).get("result", [])
        for i in range(0,len(words),10):
            part = words[i:i+10]
            lines.append([round(part[0]["start"]*1000), round(part[-1]["end"]*1000), "".join(w["word"] for w in part)])
    with wave.open(str(wav)) as audio:
        while chunk := audio.readframes(8000):
            if audio.tell()%64000==0:
                report("本地识别普通话对白",8+int(6*audio.tell()/max(1,audio.getnframes())))
            if rec.AcceptWaveform(chunk):
                collect(rec.Result())
    collect(rec.FinalResult())
    wav.unlink()
    return lines, "本地普通话识别"

def scan(src, folder, report, options=None):
    src = Path(src).resolve()
    folder.mkdir(parents=True,exist_ok=True)
    video = folder / "source.mp4"
    report("读取原视频信息",1)
    raw=cv2.VideoCapture(str(src))
    info=[raw.get(k) for k in (cv2.CAP_PROP_FRAME_WIDTH,cv2.CAP_PROP_FRAME_HEIGHT,cv2.CAP_PROP_FPS)]
    raw.release()
    report("正在建立 24 fps 时间线", 2)
    import_media(report,"正在建立 24 fps 时间线",2,"-i",src,"-map","0:v:0","-an","-vf","fps=24,scale='min(1920,iw)':'min(1920,ih)':force_original_aspect_ratio=decrease:force_divisible_by=2","-c:v","libx264","-preset","veryfast","-crf",16,video)
    report("读取对白与音轨",7)
    lines,source = captions(src, folder, report)
    report("检测转场和动作变化",15)
    cap = cv2.VideoCapture(str(video))
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    bounds, prev, motion, n = [0], None, [], 0
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        tiny = cv2.resize(frame,(64,36),interpolation=cv2.INTER_AREA)
        diff = 0 if prev is None else cv2.absdiff(tiny,prev).mean()
        if diff > 36 and n-bounds[-1] >= 10:
            bounds.append(n)
        motion.append(diff)
        prev = tiny
        n += 1
        if n % 48 == 0:
            report("检测转场和动作变化", 15 + int(65*n/max(1,total)))
    if not n:
        raise ValueError("未能解码视频画面")
    if len(bounds)>1 and n-bounds[-1]<6:
        bounds.pop()
    bounds.append(n)
    shots = []
    for i,(a,b) in enumerate(zip(bounds,bounds[1:])):
        report(f"提取第 {i+1} 镜关键帧", 80+int(18*i/len(bounds)))
        for j,f in enumerate([a, (a+b)//2, b-1]):
            cap.set(cv2.CAP_PROP_POS_FRAMES,f)
            ok, pic = cap.read()
            if not ok:
                raise ValueError("关键帧读取失败")
            put_img(folder/f"{i}_{j}.jpg", pic)
        action = "画面运动明显" if sum(motion[a+1:b])/max(1,b-a-1)>3 else "画面相对静止"
        text = " ".join(t for start,end,t in lines if start*FPS < b*1000 and end*FPS > a*1000)
        shots.append(dict(a=a,b=b,action=action,dialog=text,assets=[],note="",revision=0))
    cap.release()
    project = dict(original=str(src),frames=n,captions=lines,subtitle_source=source,shots=shots,assets={},style=next(iter(STYLES)),ratio="9:16",quality="720P",crop=False,extra="")
    project["source_info"]=info
    project["source_cuts"]=bounds[:-1]
    report("整理原片与分镜预览",99)
    if options:
        project.update(options)
    save_json(folder/"project.json",project)
    return project

style_lock=threading.Lock()

@lru_cache(maxsize=1)
def style_model():
    return cv2.dnn.readNetFromONNX(np.fromfile(ROOT/"models/mosaic-9.onnx",np.uint8))

def render_filter(frame, style):
    if style.startswith("马赛克"):
        net=style_model()
        h,w=frame.shape[:2]
        k=384/max(h,w)
        size=(max(32,round(w*k/4)*4),max(32,round(h*k/4)*4))
        with style_lock:
            net.setInput(cv2.dnn.blobFromImage(frame,size=size,swapRB=True))
            output=net.forward()[0].transpose(1,2,0)
        result=np.clip(output,0,255).astype(np.uint8)[:,:,::-1]
        return cv2.resize(result,(w,h))
    if style.startswith("电影"):
        return frame
    if style.startswith("素描"):
        gray = cv2.cvtColor(frame,cv2.COLOR_BGR2GRAY)
        return cv2.cvtColor(cv2.divide(gray,cv2.GaussianBlur(gray,(17,17),0),scale=245),cv2.COLOR_GRAY2BGR)
    small = cv2.resize(frame, (max(2,frame.shape[1]//2),max(2,frame.shape[0]//2)))
    smooth = cv2.bilateralFilter(small,5,40,25)
    gray = cv2.cvtColor(smooth, cv2.COLOR_BGR2GRAY)
    edges = cv2.Canny(gray,55,120)
    if style.startswith("美漫"):
        edges = cv2.dilate(edges,np.ones((2,2),np.uint8))
    colors = {"国风":(.48,1.05,1.03,.98), "韩漫":(1.08,1.02,.99,1.08), "国漫":(1.2,1.05,1.08,.97),
              "复古":(.7,.82,1,1.15),"美漫":(1.38,1,1,1)}
    sat,b,g,r = colors.get(style[:2],(1.18,1,1,1))
    q = 12 if style.startswith("韩漫") else 28
    rgb = (smooth//q*q).astype(np.float32) * sat + gray[:,:,None]*(1-sat) + q/2
    rgb *= np.array([b,g,r],dtype=np.float32)
    rgb[edges>0] *= .27
    return cv2.resize(np.clip(rgb,0,255).astype(np.uint8),frame.shape[1::-1])

def dimensions(p):
    w,h = (1280,720) if p["quality"]=="720P" else (1920,1080)
    return (h,w) if p["ratio"]=="9:16" else (w,h)

def export(folder,p,clips,report):
    w,h = dimensions(p)
    target = folder/("成片_"+p["ratio"].replace(":","x")+"_"+("AI" if clips else "滤镜")+".mp4")
    temp = folder/"assembly.mp4"
    writer = imageio_ffmpeg.write_frames(str(temp),(w,h),fps=FPS,codec="libx264",macro_block_size=1,quality=None,output_params=["-preset","veryfast","-crf","17"])
    writer.send(None)
    count=0
    try:
        for path,length in clips or [(folder/"source.mp4",p["frames"])]:
            cap = cv2.VideoCapture(str(path))
            try:
                total=int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
                pos = -1
                for i in range(length):
                    desired = min(total-1,int(i*total/length))
                    if desired<0:
                        raise ValueError("视频无法解码 "+str(path))
                    while pos < desired:
                        ok,raw = cap.read()
                        if not ok:
                            raise ValueError("视频帧不完整 "+str(path))
                        pos += 1
                    image = raw if clips else render_filter(raw,p["style"])
                    frame=fit(image,w,h,p["crop"])
                    writer.send(frame[:,:,::-1].tobytes())
                    count+=1
                    if count%12==0:
                        report(f"合成画面 {count}/{p['frames']}",int(95*count/p["frames"]))
            finally:
                cap.release()
    finally:
        writer.close()
    if count!=p["frames"]:
        raise ValueError("片段总长度与时间线不符")
    args=["-i",temp,"-i",p["original"]]
    maps=["-map","0:v:0","-map","1:a:0?","-c:v","copy","-c:a","aac","-b:a","192k"]
    if p.get("type")=="novel_original" and p["captions"]:
        srt = target.with_suffix(".srt")
        srt.write_text("\n\n".join(f"{i+1}\n{timecode(a)} --> {timecode(b)}\n{t}" for i,(a,b,t) in enumerate(p["captions"]))+"\n","utf-8")
        args+=["-i",srt]
        maps+=["-map","2:s:0","-c:s","mov_text","-metadata:s:s:0","language=zho"]
    report("封装成片",98)
    tmp=folder/"mux.mp4"
    run(*args,*maps,"-t",count/FPS,"-movflags","+faststart",tmp)
    tmp.replace(target)
    temp.unlink()
    return target
