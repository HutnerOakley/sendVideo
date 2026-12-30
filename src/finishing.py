"""Local checks, output profiles and encoding for the remake timeline."""
from functools import lru_cache
from pathlib import Path
import shutil

import cv2
import imageio_ffmpeg
import numpy as np

from media import FPS,run,import_media
from engines import fingerprint
from remake import inside

RESOLUTIONS={"720P":720,"1080P":1080,"2K":1440,"4K":2160,"预览":360}
DEVICES={"NVIDIA NVENC":"nvenc","Intel QSV":"qsv","AMD AMF":"amf"}
DEFAULT=dict(format="MP4",codec="H.264",fps=24,encoder="自动",level="高清",mbps=0,aac=192,
             volume=100,external="",cover="",zip=False)

def profile(p,values=None):
    cfg=dict(DEFAULT,ratio=p["ratio"],quality=p["quality"],fit="居中裁剪" if p["crop"] else "模糊背景")
    cfg.update(values or {})
    return cfg

def size_for(cfg):
    h=RESOLUTIONS[cfg["quality"]]
    a,b=map(int,cfg["ratio"].split(":"))
    return tuple(2*round(h*x/min(a,b)/2) for x in (a,b))

def file_id(path):
    try:
        stat=path.stat()
        return (str(path),stat.st_size,stat.st_mtime_ns)
    except OSError:
        return (str(path),0,0)

def timeline_id(folder,p):
    return fingerprint(p["ratio"],p["quality"],p["crop"],file_id(Path(p["original"])),
        [(s["id"],s["length"],s["ranges"],s.get("silent"),file_id(inside(folder,s["clip"])) if s.get("clip") else "")
         for s in p["shots"]])

def available(folder,s,key="clip"):
    return bool(s.get(key) and inside(folder,s[key]).is_file())

def estimate(p,cfg,options):
    seconds=sum(s["length"] for s in p["shots"])/FPS
    w,h=size_for(cfg)
    rate=cfg["mbps"] or max(2,w*h/200000*cfg["fps"]/24)
    video=seconds*rate*125000*len(set(options)&{"full","mute","shots"})
    audio=192000*(seconds+p["frames"]/FPS) if "audio" in options else 0
    pictures=(len(p["shots"]) if "frames" in options else 0)
    if "assets" in options:
        pictures+=sum(1+len(a["views"])+bool(a["face"]) for a in p["assets"].values())
    return int(video+audio+pictures*1500000+100000)

def preflight(folder,p,dest,options,cfg,offline=False):
    errors=[]
    warnings=[]
    if not options:
        errors.append("请选择至少一种导出内容")
    if dest.exists():
        errors.append("目录已经存在，请更换名称以保留原文件")
    if not p["shots"]:
        errors.append("范围内没有镜头")
    complete=bool({"full","mute"}&set(options))
    missing=[]
    if not offline:
        for i,s in enumerate(p["shots"]):
            n=s.get("number",i+1)
            if not available(folder,s):
                missing.append(str(n))
            if s.get("clip") and (not s.get("approved_clip") or s.get("qc") not in (None,"通过")):
                warnings.append(f"第 {n} 镜待确认或存在质检提示")
        if missing and complete:
            errors.append("请先生成或更新分镜 "+", ".join(missing[:30]))
        elif missing and set(options)&{"shots","frames"}:
            warnings.append("仅交付可用素材，缺视频镜号 "+", ".join(missing[:30]))
        if set(options)=={"shots"} and len(missing)==len(p["shots"]):
            errors.append("没有可导出的分镜视频")
    if set(options)&{"full","audio"}:
        if "full" in options and cfg["external"] and not Path(cfg["external"]).is_file():
            errors.append("请选择可读取的外部音频")
        if not Path(p["original"]).is_file() and ("audio" in options or not cfg["external"]):
            errors.append("原片缺失，请重新关联或取消原声音频导出")
    if RESOLUTIONS[cfg["quality"]]>RESOLUTIONS[p["quality"]]:
        warnings.append("输出分辨率高于项目，放大不会恢复缺失的细节")
    if cfg["fps"]>FPS:
        warnings.append("高帧率采用重复帧转换，不进行 AI 补帧")
    if "cover" in options and cfg["cover"] and not Path(cfg["cover"]).is_file():
        errors.append("封面图片不存在")
    parent=dest.parent
    while not parent.exists() and parent!=parent.parent:
        parent=parent.parent
    if not parent.is_dir():
        errors.append("无法访问导出目录")
    elif shutil.disk_usage(parent).free<estimate(p,cfg,options)*(2 if cfg["zip"] else 1):
        errors.append("导出盘可用空间可能不足，请更换目录")
    return errors,warnings

def inspect_shots(folder,p,report):
    result=[]
    for i,s in enumerate(p["shots"]):
        report(f"本地检查 · 第 {i+1}/{len(p['shots'])} 镜",int(i*98/len(p["shots"])))
        if not available(folder,s):
            result.append((i,"缺少分镜视频",True))
            continue
        cap=cv2.VideoCapture(str(inside(folder,s["clip"])))
        prev=None
        count=black=still=0
        flash=False
        try:
            rate=cap.get(cv2.CAP_PROP_FPS)
            width,height=[round(cap.get(k)) for k in (cv2.CAP_PROP_FRAME_WIDTH,cv2.CAP_PROP_FRAME_HEIGHT)]
            if (width,height)!=size_for(profile(p)):
                result.append((i,f"尺寸 {width} × {height} 将按导出设置适配",False))
            while True:
                ok,img=cap.read()
                if not ok:
                    break
                thumb=cv2.resize(img,(48,32),interpolation=cv2.INTER_AREA)
                black+=int(thumb.max()<15)
                if prev is not None:
                    diff=cv2.absdiff(prev,thumb).mean()
                    still+=int(diff<.7)
                    flash|=diff>75
                count+=1
                prev=thumb
                if count%48==0:
                    report(f"检查第 {i+1} 镜 · {count} 帧",int(i*98/len(p["shots"])))
        finally:
            cap.release()
        if not count or rate<=0:
            result.append((i,"视频无法解码",True))
        elif abs(count/rate-s["length"]/FPS)>.06 or abs(rate-FPS)>.1:
            result.append((i,f"时长或帧率不符 · {rate:.1f} FPS，导出会校正",False))
        if black:
            result.append((i,f"疑似黑帧 {black} 帧",False))
        if still>FPS and still>.85*count:
            result.append((i,"画面长时间静止",False))
        if flash:
            result.append((i,"画面突变，请检查闪烁或跳帧",False))
    return result

def media_info(path):
    reader=imageio_ffmpeg.read_frames(str(path))
    try:
        return next(reader)
    finally:
        reader.close()

def verify_movie(path,length,size,rate,audio=False):
    cap=cv2.VideoCapture(str(path))
    try:
        n=round(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        fps=cap.get(cv2.CAP_PROP_FPS)
        ok,frame=cap.read()
        if (not ok or frame.shape[1::-1]!=size or abs(fps-rate)>.05 or
                n!=max(1,round(length*rate/FPS))):
            raise ValueError(f"视频校验失败 · {path.name} · {n} 帧 / {fps:.2f} FPS")
        if n>1:
            cap.set(cv2.CAP_PROP_POS_FRAMES,n-1)
            if not cap.read()[0]:
                raise ValueError("视频尾帧无法读取 "+path.name)
    finally:
        cap.release()
    if audio:
        info=media_info(path)
        if not info.get("audio_codec") or abs(info.get("duration",0)-length/FPS)>.12:
            raise ValueError("成片音轨或时长校验失败")

@lru_cache(maxsize=12)
def supports(codec):
    try:
        run("-f","lavfi","-i","color=size=256x256","-frames:v",1,"-c:v",codec,"-f","null","-")
        return True
    except RuntimeError:
        return False

def encoder(cfg):
    prefix="h264" if cfg["codec"]=="H.264" else "hevc"
    selected=cfg["encoder"]
    for name,suffix in DEVICES.items():
        codec=prefix+"_"+suffix
        if selected in ("自动",name) and supports(codec):
            return codec
    return "libx264" if prefix=="h264" else "libx265"

def transcode(source,target,length,cfg,report,percent):
    rate=cfg["fps"]
    codec=encoder(cfg)
    cpu="libx264" if cfg["codec"]=="H.264" else "libx265"
    quality={"标准":23,"高清":19,"高质量":16}[cfg["level"]]
    target_frames=max(1,round(length*rate/FPS))
    def encode(name):
        args=["-vf",f"tpad=stop_mode=clone:stop_duration=1,fps={rate}","-frames:v",target_frames,
              "-c:v",name,"-pix_fmt","yuv420p","-an","-sn"]
        if name==cpu:
            args+=["-preset","veryfast"]
        if cfg["mbps"]:
            args+=["-b:v",str(cfg["mbps"])+"M"]
        elif name==cpu:
            args+=["-crf",quality]
        elif name.endswith("nvenc"):
            args+=["-cq",quality,"-b:v",0]
        else:
            args+=["-b:v",str({"标准":6,"高清":12,"高质量":24}[cfg["level"]])+"M"]
        if cfg["codec"]=="H.265":
            args+=["-tag:v","hvc1"]
        import_media(report,"编码 · "+name,percent,"-i",source,*args,"-movflags","+faststart",target)
        verify_movie(target,length,size_for(cfg),rate)
    try:
        encode(codec)
    except ValueError:
        if codec==cpu:
            raise
        report("硬件编码不可用，正在使用 CPU",percent)
        codec=cpu
        encode(codec)
    return codec

def waveform(wav):
    import wave
    if not wav:
        return []
    with wave.open(str(wav),"rb") as src:
        block=max(1,(src.getnframes()+999)//1000)
        data=[]
        while packet:=src.readframes(block):
            samples=np.frombuffer(packet,dtype="<i2")
            data.append(int(np.max(np.abs(samples.astype(np.int32)))))
    return data
