"""Render edited clips and source audio to a frame-accurate, subtitle-free timeline."""
import json
import re
import shutil
import tempfile
import time
import wave
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

import numpy as np
import cv2
import imageio_ffmpeg

from media import FPS,fit,render_filter,read_img,put_img,run,import_media
from engines import fingerprint
from finishing import (profile,size_for,preflight,available,file_id,media_info,verify_movie,
                       transcode,waveform)
from remake import inside,title

OUTPUTS={"full":"带原声成片","mute":"无声成片","shots":"独立分镜","audio":"原始与时间线 WAV","frames":"首帧 PNG",
         "assets":"人物 / 场景 / 道具","script":"剧本和分镜表","prompts":"提示词文件","cover":"成片封面"}
PRESETS={"直接发布":["full"],"剪映后期":["full","mute","shots","audio","frames","script"],
         "完整素材":list(OUTPUTS),"自定义":[]}


def workbook(path,rows,thumbs=None):
    ns="http://schemas.openxmlformats.org/"
    rel=ns+"officeDocument/2006/relationships"
    sheet=ns+"spreadsheetml/2006/main"
    mime="application/vnd.openxmlformats-officedocument.spreadsheetml."
    with zipfile.ZipFile(path,"w",zipfile.ZIP_DEFLATED) as z:
        types=f'<Types xmlns="{ns}package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Override PartName="/xl/workbook.xml" ContentType="{mime}sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="{mime}worksheet+xml"/></Types>'
        for name,target,kind in [("_rels/.rels","xl/workbook.xml","officeDocument"),("xl/_rels/workbook.xml.rels","worksheets/sheet1.xml","worksheet")]:
            z.writestr(name,f'<Relationships xmlns="{ns}package/2006/relationships"><Relationship Id="rId1" Type="{rel}/{kind}" Target="{target}"/></Relationships>')
        z.writestr("xl/workbook.xml",f'<workbook xmlns="{sheet}" xmlns:r="{rel}"><sheets><sheet name="分镜" sheetId="1" r:id="rId1"/></sheets></workbook>')
        xml=[]
        drawing=""
        if thumbs:
            types=types.replace("</Types>",'<Default Extension="jpeg" ContentType="image/jpeg"/><Override PartName="/xl/drawings/drawing1.xml" ContentType="application/vnd.openxmlformats-officedocument.drawing+xml"/></Types>')
            dr=ns+"drawingml/2006/"
            anchors=[]
            links=[]
            for i,pic in thumbs.items():
                z.writestr(f"xl/media/t{i}.jpeg",pic)
                links.append(f'<Relationship Id="rId{i}" Type="{rel}/image" Target="../media/t{i}.jpeg"/>')
                anchors.append(f"""<xdr:oneCellAnchor><xdr:from><xdr:col>{len(rows[0])}</xdr:col><xdr:colOff>0</xdr:colOff><xdr:row>{i}</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:from>
                <xdr:ext cx="1066800" cy="600075"/><xdr:pic><xdr:nvPicPr><xdr:cNvPr id="{i}" name="镜头{i}"/><xdr:cNvPicPr/></xdr:nvPicPr>
                <xdr:blipFill><a:blip r:embed="rId{i}"/><a:stretch><a:fillRect/></a:stretch></xdr:blipFill>
                <xdr:spPr><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></xdr:spPr></xdr:pic><xdr:clientData/></xdr:oneCellAnchor>""")
            z.writestr("xl/drawings/drawing1.xml",f'<xdr:wsDr xmlns:xdr="{dr}spreadsheetDrawing" xmlns:a="{dr}main" xmlns:r="{rel}">{"".join(anchors)}</xdr:wsDr>')
            z.writestr("xl/drawings/_rels/drawing1.xml.rels",f'<Relationships xmlns="{ns}package/2006/relationships">{"".join(links)}</Relationships>')
            z.writestr("xl/worksheets/_rels/sheet1.xml.rels",f'<Relationships xmlns="{ns}package/2006/relationships"><Relationship Id="rId1" Type="{rel}/drawing" Target="../drawings/drawing1.xml"/></Relationships>')
            drawing='<drawing r:id="rId1"/>'
            rows[0].append("分镜缩略图")
        z.writestr("[Content_Types].xml",types)
        for i,row in enumerate(rows,1):
            row=[re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]","",str(t)) for t in row]
            cells="".join(f'<c r="{chr(65+j)}{i}" t="inlineStr"><is><t>{escape(str(value)[:32767])}</t></is></c>' for j,value in enumerate(row))
            height=52 if thumbs and i>1 else 20
            xml.append(f'<row r="{i}" ht="{height}" customHeight="1">{cells}</row>')
        z.writestr("xl/worksheets/sheet1.xml",f'<worksheet xmlns="{sheet}" xmlns:r="{rel}"><cols><col min="1" max="20" width="19" customWidth="1"/></cols><sheetData>{"".join(xml)}</sheetData>{drawing}</worksheet>')

def normalize(source,target,length,size,crop=False,style=None,ranges=None,pad=False,pulse=None):
    cap=cv2.VideoCapture(str(source))
    total=int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    if total<=0:
        cap.release()
        raise ValueError("视频无法解码 "+source.name)
    ranges=ranges or [[0,total]]
    count=sum(b-a for a,b in ranges)
    writer=imageio_ffmpeg.write_frames(str(target),size,fps=FPS,codec="libx264",macro_block_size=1,
              quality=None,output_params=["-preset","veryfast","-crf","17"])
    writer.send(None)
    try:
        pos=-1
        for j in range(length):
            if pulse and j%24==0:
                pulse()
            index=int(j*count/length)
            for a,b in ranges:
                if index<b-a:
                    break
                index-=b-a
            want=a+index
            if want<pos or want>pos+18:
                cap.set(cv2.CAP_PROP_POS_FRAMES,want)
                pos=want-1
            while pos<want:
                ok,img=cap.read()
                if not ok:
                    raise ValueError("源画面不足，请检查分镜区间")
                pos+=1
            frame=render_filter(img,style) if style else img
            if pad:
                h,w=frame.shape[:2]
                ratio=min(size[0]/w,size[1]/h)
                ww,hh=max(1,round(w*ratio)),max(1,round(h*ratio))
                canvas=np.zeros((size[1],size[0],3),np.uint8)
                x,y=(size[0]-ww)//2,(size[1]-hh)//2
                canvas[y:y+hh,x:x+ww]=cv2.resize(frame,(ww,hh))
            else:
                canvas=fit(frame,*size,crop)
            writer.send(cv2.cvtColor(canvas,cv2.COLOR_BGR2RGB).tobytes())
    finally:
        writer.close()
        cap.release()
    test=cv2.VideoCapture(str(target))
    valid=int(test.get(cv2.CAP_PROP_FRAME_COUNT))==length and test.read()[0]
    test.release()
    if not valid:
        raise ValueError("编码帧数校验失败")

def join(paths,target):
    # Only generated local filenames are put into the concat manifest.
    if len(paths)==1:
        shutil.copyfile(paths[0],target)
        return
    manifest=target.with_suffix(".list")
    manifest.write_text("\n".join("file '"+p.name+"'" for p in paths),"utf8")
    run("-f","concat","-i",manifest,"-map","0:v","-c:v","copy","-an","-sn",target)
    manifest.unlink()

def soundtrack(src,shots,temp,report):
    raw=temp/"raw.wav"
    import_media(report,"提取原声",5,"-i",src,"-vn","-ar",48000,"-ac",2,"-c:a","pcm_s16le",raw)
    aligned=temp/"aligned.wav"
    with wave.open(str(raw)) as inp,wave.open(str(aligned),"wb") as out:
        out.setparams((2,2,48000,0,"NONE",""))
        for s in shots:
            report("对齐分镜音轨",8)
            wanted=s["length"]*2000
            if s.get("silent"):
                out.writeframes(b"\0"*(wanted*4))
                continue
            parts=[]
            for a,b in s["ranges"]:
                inp.setpos(min(inp.getnframes(),a*2000))
                parts.append(inp.readframes((b-a)*2000).ljust((b-a)*8000,b"\0"))
            data=b"".join(parts)
            if len(data)!=wanted*4:
                with wave.open(str(temp/"cut.wav"),"wb") as cut:
                    cut.setparams((2,2,48000,0,"NONE",""))
                    cut.writeframes(data)
                if not data:
                    out.writeframes(b"\0"*(wanted*4))
                    continue
                speed=len(data)/(wanted*4)
                filters=[]
                while speed<.5 or speed>2:
                    rate=.5 if speed<.5 else 2
                    filters.append("atempo="+str(rate))
                    speed/=rate
                run("-i",temp/"cut.wav","-af",",".join(filters+[f"atempo={speed}"]),temp/"rate.wav")
                with wave.open(str(temp/"rate.wav")) as r:
                    data=r.readframes(wanted).ljust(4*wanted,b"\0")
            out.writeframes(data)
    return raw,aligned


def normalized_clip(folder,p,s,cfg,offline,pulse):
    source=folder/"source.mp4" if offline else inside(folder,s["clip"])
    size=size_for(cfg)
    args=(p["style"],s["ranges"]) if offline else (None,None)
    cache=folder/"delivery_cache"
    cache.mkdir(exist_ok=True)
    key=fingerprint(file_id(source),s["length"],size,cfg["fit"],args)
    target=cache/(key+".mp4")
    if target.exists():
        try:
            verify_movie(target,s["length"],size,FPS)
            return target
        except ValueError:
            pass
    with tempfile.TemporaryDirectory(dir=cache) as tmp:
        scratch=Path(tmp)/"clip.mp4"
        normalize(source,scratch,s["length"],size,cfg["fit"]=="居中裁剪",*args,cfg["fit"]=="完整留边",pulse)
        scratch.replace(target)
    return target

def asset_files(p):
    names={"人物":"05_人物资产","场景":"06_场景资产","道具":"07_道具资产"}
    for i,(k,a) in enumerate(p["assets"].items(),1):
        name=re.sub(r'[\\/:*?"<>|\x00-\x1f]','_',title(a))[:42].rstrip(". ")
        base=f"{names[a['kind']]}/{i:03}_{name}/"
        files=[("人物三视图" if a["kind"]=="人物" else "定稿",a["file"]),("面部特写",a["face"]),("参考图",a["ref"])]
        files.extend((f"补充视图{j+1}",v) for j,v in enumerate(a["views"]))
        yield k,a,base,files

def deliver(folder,p,dest,options,report,offline=False,settings=None):
    cfg=profile(p,settings)
    options=set(options)
    errors,_=preflight(folder,p,dest,options,cfg,offline)
    if errors:
        raise ValueError("\n".join(errors))
    report("检查导出内容与目录",1)
    shots=p["shots"]
    complete=bool({"full","mute"}&options)
    total=sum(s["length"] for s in shots)
    ext=cfg["format"].lower()
    if ext not in ("mov","mp4"):
        raise ValueError("请选择 MP4 或 MOV")
    dest.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent,prefix="render_") as tmp:
        temp=Path(tmp)
        package=temp/"deliver"
        def file(name):
            path=package/name
            path.parent.mkdir(parents=True,exist_ok=True)
            return path
        aligned=None
        original=Path(p["original"])
        if "audio" in options or ("full" in options and not cfg["external"]):
            if media_info(original).get("audio_codec"):
                raw,aligned=soundtrack(original,shots,temp,report)
                if "audio" in options:
                    shutil.copyfile(raw,file("03_原始音频/原始音频.wav"))
            elif options=={"audio"}:
                raise ValueError("原片没有音轨")
        if cfg["external"] and "full" in options:
            aligned=temp/"external.wav"
            import_media(report,"匹配外部音频",9,"-i",cfg["external"],"-vn","-af","apad","-t",total/FPS,
                         "-ar",48000,"-ac",2,"-c:a","pcm_s16le",aligned)
        if aligned and "audio" in options:
            shutil.copyfile(aligned,file("03_原始音频/时间线音频.wav"))
        paths=[]
        thumbs={}
        links=[["镜号","类别","名称","版本","本镜设定","持有人"]]
        rows=[["镜号","起始秒","时长秒","帧数","资产","动作","对白","图片提示词","视频提示词","负面提示词",
               "源区间（秒）","文件路径","图片模型","视频模型","质检结果"]]
        n=0
        codec=""
        first=None
        for i,s in enumerate(shots):
            number=s.get("number",i+1)
            pct=10+int(54*i/len(shots))
            def pulse():
                report(f"处理分镜 {i+1}/{len(shots)} · 第 {number} 镜",pct)
            pulse()
            tag=f"{number:04}"
            length=s["length"]
            relative=""
            path=None
            if (complete or "shots" in options) and (offline or available(folder,s)):
                path=normalized_clip(folder,p,s,cfg,offline,pulse)
                paths.append(path)
                if "shots" in options:
                    relative=f"02_独立分镜/{tag}.{ext}"
                    if cfg["fps"]==24 and cfg["codec"]=="H.264" and not cfg["mbps"] and cfg["level"]=="高清" and ext=="mp4" and cfg["encoder"]=="自动":
                        shutil.copyfile(path,file(relative))
                    else:
                        codec=transcode(path,file(relative),length,cfg,report,pct)
            img=None
            if options&{"frames","script","cover"}:
                if not offline and available(folder,s,"frame"):
                    img=read_img(inside(folder,s["frame"]))
                elif path or available(folder,s):
                    cap=cv2.VideoCapture(str(path or inside(folder,s["clip"])))
                    img=cap.read()[1]
                    cap.release()
                if img is not None:
                    if first is None:
                        first=img
                    if "frames" in options:
                        put_img(file(f"04_分镜首帧/{tag}.png"),img)
                    if "script" in options:
                        thumbs[i+1]=cv2.imencode(".jpg",fit(img,160,90))[1].tobytes()
            for k in s["assets"]:
                a=p["assets"][k]
                links.append([tag,a["kind"],a["name"],a["version"],json.dumps(s.get("blocking",{}).get(k,{}),ensure_ascii=False),
                              s.get("holders",{}).get(k,a["owner"])])
            rows.append([tag,round(n/FPS,4),round(length/FPS,4),length," / ".join(title(p["assets"][k]) for k in s["assets"]),
                         s["action"],s["dialog"],s["still"],s["video"],s["negative"],
                         "静音过渡" if s.get("silent") else " / ".join(f"{a/FPS:.3f}–{b/FPS:.3f}" for a,b in s["ranges"]),
                         relative,s.get("frame_info",{}).get("model",""),s.get("clip_info",{}).get("model",""),s.get("qc","未检查")])
            n+=length
        if complete:
            report("合成时间线",65)
            master=temp/"master.mp4"
            # Concat reads only generated cache names.
            manifest=temp/"timeline.list"
            manifest.write_text("\n".join("file '"+path.as_posix().replace("'","'\\''")+"'" for path in paths),"utf8")
            import_media(report,"合成时间线",66,"-f","concat","-safe",0,"-i",manifest,"-an","-sn","-c:v","copy",master)
            verify_movie(master,total,size_for(cfg),FPS)
            encoded=temp/("output."+ext)
            if cfg["quality"]=="预览":
                encoded=master
                codec="libx264"
            else:
                report("编码完整成片",70)
                codec=transcode(master,encoded,total,cfg,report,70)
            if "mute" in options or not aligned:
                shutil.copyfile(encoded,file("01_完整成片/无声."+ext))
            if "full" in options and aligned:
                movie=file("01_完整成片/"+("外部音频" if cfg["external"] else "带原声")+"."+ext)
                import_media(report,"合并音画",81,"-i",encoded,"-i",aligned,"-map","0:v:0","-map","1:a:0","-sn","-c:v","copy",
                             "-af",f"volume={cfg['volume']/100}","-c:a","aac","-b:a",str(cfg["aac"])+"k","-movflags","+faststart",movie)
                verify_movie(movie,total,size_for(cfg),cfg["fps"],True)
        report("整理后期素材",85)
        if "script" in options:
            text="\n\n".join([p["summary"],p["relations"],p["script"]]+[f"{r[0]}  {r[5]}\n{r[6]}" for r in rows[1:]])
            file("08_剧本资料/完整剧本.txt").write_text(text,"utf-8-sig")
            workbook(file("08_剧本资料/分镜清单.xlsx"),rows,thumbs)
            workbook(file("08_剧本资料/资产关联表.xlsx"),links)
        if "prompts" in options:
            for j in (7,8,9):
                file("09_提示词/"+rows[0][j]+".txt").write_text("\n\n".join(r[0]+"  "+r[j] for r in rows[1:]),"utf-8-sig")
            file("09_提示词/资产提示词.txt").write_text("\n\n".join(title(a)+"  "+a["prompt"] for a in p["assets"].values()),"utf-8-sig")
        if "assets" in options:
            for k,a,base,files in asset_files(p):
                report("整理素材 · "+title(a),88)
                file(base+"设定.txt").write_text(title(a)+"\n"+(a["replace"] or a["desc"])+"\n"+a["prompt"],"utf8")
                for name,path in files:
                    if path:
                        put_img(file(base+name+".png"),read_img(inside(folder,path)))
        if "cover" in options:
            if cfg["cover"]:
                first=read_img(Path(cfg["cover"]))
            if first is None:
                raise ValueError("请选择封面图片或先生成首帧")
            put_img(file("10_封面/成片封面.png"),fit(first,*size_for(cfg),cfg["fit"]=="居中裁剪"))
        if not package.exists():
            raise ValueError("没有可导出的素材")
        report("验证导出文件",93)
        files={v.relative_to(package).as_posix():v.stat().st_size for v in package.rglob("*") if v.is_file()}
        if not all(files.values()):
            raise ValueError("检测到空文件，请重新导出")
        summary=dict(files=files,frames=total,seconds=total/FPS,codec=codec,size=size_for(cfg),fps=cfg["fps"],
                     waveform=waveform(aligned) if "full" in options else [],
                     shots=[dict(number=s.get("number",i+1),**{k:s.get(k) for k in ("id","ranges","length","silent","frame","source")}) for i,s in enumerate(shots)])
        file("素材清单.json").write_text(json.dumps(summary,ensure_ascii=False,indent=2),"utf8")
        file("导入说明.txt").write_text("剪映后期可导入无声成片或按镜号排序的独立分镜，再从起点放置时间线音频。带声成片单独使用，避免原声叠加。文件以素材清单为准。","utf-8-sig")
        if cfg["zip"]:
            archive=temp/"素材包.zip"
            with zipfile.ZipFile(archive,"w",zipfile.ZIP_DEFLATED,compresslevel=1) as z:
                for item in package.rglob("*"):
                    if item.is_file():
                        report("打包 · "+item.name,96)
                        z.write(item,item.relative_to(package))
            archive.replace(package/"素材包.zip")
        report("完成文件校验",99)
        for attempt in range(6):
            try:
                package.rename(dest)
                break
            except PermissionError as exc:
                if getattr(exc,"winerror",None) not in (5,32) or attempt==5 or dest.exists():
                    raise
                time.sleep(.08*2**attempt)
    return dest
