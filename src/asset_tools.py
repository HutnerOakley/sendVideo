"""Remake-only asset selection, validation and resumable rendering."""
from copy import deepcopy
from difflib import SequenceMatcher
from functools import lru_cache
from pathlib import Path
import json

import cv2
import numpy as np

from media import read_img,fit
from remake import (title,inside,affected,uid,invalidate,rebind,remember,visual_description)
def needs(p,a):
    return a["kind"] in p["redesign"] and (a["important"] or p["policy"]=="全部资产" or a["replace"])

DETAILS={"人物":["身份","服装","年龄与发型"],"场景":["时间","天气","光线与布局"],"道具":["分类","材质","颜色与细节"]}
MAIN={"人物":"三视图","场景":"场景主图","道具":"道具设定图"}
VIEWS={"人物":["正面全身","侧面全身","背面全身","45° 面部","侧脸","发型细节","微笑","愤怒","悲伤","惊讶","恐惧","哭泣","痛苦"],
       "场景":["正向全景","反打视角","侧视图","俯视空间布局","局部细节"],
       "道具":["正视图","侧视图","背面","材质细节","手握姿势"]}
EXAMPLES={"人物":["将人物改为银发剑客，身穿月白长袍，保留五官。","发型不变，换深色战斗服。"],
          "场景":["保留门窗位置，改成雨夜，室内暖色烛光。","改成清晨薄雾，远处山林若隐若现。"],
          "道具":["改成青铜材质，保留原有轮廓和大小。","表面增加磨损细节，边缘带暗金纹路。"]}

def state(p,a):
    if a["kind"] not in p["redesign"]:
        return "沿用原片"
    if a.get("error"):
        return "生成失败"
    if a.get("candidates") and not a["file"]:
        return "待选方案"
    if a["file"]:
        return "已确认" if a["confirmed"] else "待确认"
    if not needs(p,a):
        return "仅描述"
    return "待更新" if a["history"] else "未生成"

def suggestions(p,k):
    a=p["assets"][k]
    text=" ".join(s.get("emotion","")+" "+s["action"]+" "+s.get("camera","") for s in p["shots"] if k in s["assets"])
    words={"微笑":"笑","愤怒":"怒","悲伤":"悲|伤心","惊讶":"惊","恐惧":"恐|害怕","哭泣":"哭|泪","痛苦":"痛|受伤",
           "侧脸":"侧","反打视角":"反打|对话","俯视空间布局":"俯","手握姿势":"握|持","材质细节":"特写"}
    return [v for v in VIEWS[a["kind"]] if any(t in text for t in words.get(v,v).split("|"))]

@lru_cache(maxsize=256)
def clarity(path,person):
    image=cv2.imdecode(np.fromfile(path,dtype=np.uint8),cv2.IMREAD_REDUCED_GRAYSCALE_4)
    if image is None:
        return -1,None
    score=min(image.mean(),255-image.mean())+min(60,cv2.Laplacian(image,cv2.CV_64F).var()**.5)
    rect=None
    if person:
        model=Path(cv2.data.haarcascades)/"haarcascade_frontalface_default.xml"
        if model.is_file():
            boxes=detector(str(model)).detectMultiScale(image,1.15,5,minSize=(22,22))
            if len(boxes)==1:
                x,y,w,h=boxes[0]
                score+=120
                rect=(x/image.shape[1],y/image.shape[0],w/image.shape[1],h/image.shape[0])
    return score,rect

@lru_cache(maxsize=1)
def detector(path):
    # OpenCV on Windows cannot open every Unicode installation path directly.
    storage=cv2.FileStorage(Path(path).read_text("utf8"),cv2.FILE_STORAGE_MEMORY|cv2.FILE_STORAGE_READ)
    try:
        model=cv2.CascadeClassifier()
        if not model.read(storage.getFirstTopLevelNode()):
            raise ValueError("人脸检测文件无法读取")
        return model
    finally:
        storage.release()

def references(folder,p,k):
    a=p["assets"][k]
    frames=list(dict.fromkeys([a["source"],*[s["source"] for s in p["shots"] if k in s["assets"]]]))
    names=[f"{i}_{j}.jpg" for i in frames for j in (1,0,2) if (folder/f"{i}_{j}.jpg").is_file()]
    # Only sample twelve frames while choosing the initial recommendation.
    pool=names[:12]
    if pool:
        best=max(pool,key=lambda path:clarity(str(folder/path),a["kind"]=="人物")[0])
        names.remove(best)
        names.insert(0,best)
    return names

def checks(folder,p):
    errors,notes=[],[]
    book=p["assets"]
    for k,a in book.items():
        name=title(a)
        if a.get("error") and not a["file"]:
            notes.append(name+" · "+a["error"])
        if a["locked"] and not a["file"]:
            errors.append(name+" 锁定的定稿丢失，请解锁或上传")
        for path in filter(None,[a["file"],a["face"],a["ref"],*a["views"]]):
            if not inside(folder,path).is_file():
                errors.append(name+" 图片缺失 "+path)
        if not affected(p,[k]):
            notes.append(name+" 尚未关联分镜")
        if needs(p,a):
            if not a["file"]:
                notes.append(name+" "+state(p,a))
            elif not a["confirmed"]:
                notes.append(name+" 等待确认")
            if a["kind"]=="人物" and a["file"] and not a["face"]:
                notes.append(name+" 无单独面部特写")
        for b in book.values():
            if b is a:
                break
            if a["identity"]==b["identity"]:
                if a["version"]==b["version"]:
                    notes.append(name+" 存在同名版本")
            elif a["kind"]==b["kind"] and (a["name"]==b["name"] or
                 (len(a["desc"])>=8 and SequenceMatcher(None,a["desc"],b["desc"]).ratio()>.88)):
                notes.append(f"疑似重复 · {title(b)} 与 {name}")
    for i,s in enumerate(p["shots"],1):
        label=f"第 {i} 镜 "
        if not (folder/f"{s['source']}_1.jpg").is_file():
            errors.append(label+"原片参考帧缺失")
        if set(s["assets"])-book.keys():
            errors.append(label+"引用了不存在的资产")
            continue
        items=[book[k] for k in s["assets"]]
        if len({a["identity"] for a in items})<len(items):
            notes.append(label+"同一身份存在多个版本")
        if not s.get("analyzed"):
            notes.append(label+"尚未解析")
        if i>1:
            from quality import prior_context
            prev=prior_context(p,i-1)
            for k in s["assets"]:
                a=book[k]
                last=prev.get(a["identity"],{})
                b=s.get("blocking",{}).get(k,{})
                if a["kind"]=="道具":
                    owner=s.get("holders",{}).get(k,a["owner"])
                    if last.get("持有人") and owner and owner!=last["持有人"]:
                        notes.append(label+title(a)+" 核对交接 · "+last["持有人"]+" → "+owner)
                    if last.get("镜末状态") and b.get("状态") and last["镜末状态"]!=b["状态"]:
                        notes.append(label+title(a)+" 核对状态 · "+last["镜末状态"]+" → "+b["状态"])
                if a["kind"]=="场景" and last.get("布局") and b.get("空间布局") and b["空间布局"]!=last["布局"]:
                    notes.append(label+title(a)+" 核对空间布局变化")
        if "场景" in p["redesign"] and not any(a["kind"]=="场景" for a in items):
            notes.append(label+"未关联场景")
        for key in s["assets"]:
            a=book[key]
            if a["kind"]=="道具":
                holder=s.get("holders",{}).get(key,a["owner"])
                for person in book.values():
                    if person["kind"]=="人物" and person["name"] in holder and not any(b["identity"]==person["identity"] for b in items):
                        notes.append(label+title(a)+" 持有人可能未出场 · "+holder)
    return list(dict.fromkeys(errors)),list(dict.fromkeys(notes))

def assign(p,k,indices,holder=None):
    """Explicitly associate one version, retaining unrelated links and locked shots."""
    book=p["assets"]
    for i in indices:
        s=p["shots"][i]
        if s["locked"]:
            continue
        for old in list(s["assets"]):
            if old!=k and book[old]["identity"]==book[k]["identity"]:
                rebind(p,old,k,[i])
        if k not in s["assets"]:
            s["assets"].append(k)
            invalidate(s)
        if holder is not None:
            s.setdefault("holders",{})[k]=holder
            invalidate(s)

def version_advice(p):
    result=[]
    for i,s in enumerate(p["shots"]):
        if s["locked"]:
            continue
        text=s["action"]+s["dialog"]+s["note"]
        for old in s["assets"]:
            a=p["assets"][old]
            found=[k for k,b in p["assets"].items() if b["identity"]==a["identity"] and b["version"] and b["version"] in text]
            if len(found)==1 and old!=found[0]:
                result.append((i,old,found[0]))
    return result

def review(run,indices):
    p=run.p
    issues=[]
    plans=[]
    for pos,i in enumerate(indices):
        s=p["shots"][i]
        run.report(f"视觉复核 · 第 {i+1} 镜",int(pos*95/len(indices)))
        family={p["assets"][k]["identity"] for k in s["assets"]}
        versions={k:title(a)+" "+visual_description(a) for k,a in p["assets"].items() if a["identity"] in family}
        pics=[fit(read_img(run.folder/f"{s['source']}_1.jpg"),640,384)]
        ids=[]
        for k in s["assets"]:
            a=p["assets"][k]
            if a["file"] and len(pics)<6:
                pics.append(fit(read_img(inside(run.folder,a["file"])),512,384))
                ids.append(k)
        from quality import prior_context
        from prompt_rules import rule
        payload=dict(上镜结束=prior_context(p,i),本镜设定=s.get("blocking",{}),原片动作=s["action"],剧情=p["summary"][:700],道具持握=s.get("holders",{}),
                     当前=s["assets"],可选版本=versions,原片之后的定稿顺序=ids)
        prompt=rule(run.opts,"资产复核",run.model("vision"),p)+'\n只返回 JSON {"issues":["问题"],"changes":[{"old":"当前ID","new":"推荐ID"}]}\n'+json.dumps(payload,ensure_ascii=False)
        answer=run.call("vision","text",s["id"],lambda engine:engine.describe(pics,prompt))
        issues.extend(f"第 {i+1} 镜 · {v}" for v in answer.get("issues",[]) if v)
        for change in answer.get("changes",[]):
            old,new=change.get("old"),change.get("new")
            if not s["locked"] and old in s["assets"] and new in versions and old!=new and p["assets"][old]["identity"]==p["assets"][new]["identity"]:
                plans.append((i,old,new))
    return issues,plans

def tasks(p,keys,count=1,main=True,face=True,views=(),skip=True,important=False):
    todo=[]
    for k in keys:
        a=p["assets"][k]
        if a["locked"] or a["kind"] not in p["redesign"] or (important and not a["important"]):
            continue
        base=bool(a["file"])
        draw=main and not (skip and base)
        portrait=face and a["kind"]=="人物"
        if draw:
            for j in range(count):
                token=uid() if base or count>1 else ""
                todo.append(dict(key=k,part="main",token=token))
                if portrait:
                    todo.append(dict(key=k,part="face",token=token))
        elif portrait and base and (not skip or not a["face"]):
            todo.append(dict(key=k,part="face",token=""))
        if base or (draw and count==1):
            for name in views:
                if name in VIEWS[a["kind"]] and (not skip or name not in a.get("view_names",{}).values()):
                    todo.append(dict(key=k,part="view",token="",view=name))
    return todo

def draw_tasks(run,jobs):
    p=run.p
    for j,job in enumerate(jobs):
        k,part,token=job["key"],job["part"],job["token"]
        a=p["assets"][k]
        run.report(f"{title(a)} · {job.get('view') or ('面部特写' if part=='face' else MAIN[a['kind']])}   {j+1}/{len(jobs)}",
                   int(98*j/len(jobs)),"art",k)
        if a["locked"] or a["kind"] not in p["redesign"]:
            raise ValueError("范围或锁定状态已变化，请重新选择资产")
        try:
            if token:
                candidate=next((c for c in a.setdefault("candidates",[]) if c["id"]==token),None)
                if candidate is None:
                    candidate=dict(id=token,file="",face="",prompt="")
                    a["candidates"].append(candidate)
                copy=deepcopy(a)
                copy.update(file=candidate["file"],face=candidate["face"],revision=token)
                run.design(k,force=True,part=part,candidate=copy)
                candidate.update(file=copy["file"],face=copy["face"],prompt=copy["prompt"])
            else:
                if part=="face" and a["face"]:
                    copy=deepcopy(a)
                    copy.update(face="",revision=uid())
                    run.design(k,force=True,part=part,candidate=copy)
                    remember(a)
                    a.update(face=copy["face"])
                else:
                    run.design(k,extra=job.get("view",""),force=True,part=part)
                a.update(confirmed=False)
                for i in affected(p,[k]):
                    if not p["shots"][i]["locked"]:
                        invalidate(p["shots"][i],True,False)
                p["output"]=""
            a["error"]=""
            p["art_queue"]=jobs[j+1:]
        except InterruptedError:
            raise
        except Exception:
            a["error"]="绘制失败，可继续任务"
            raise
        finally:
            run.save()

