"""Local sampling and shot continuity helpers used by the remake pipeline."""
import re

import cv2
from media import FPS,read_img
from remake import clean,title,source_pos,asset,uid,DIRECTOR
from asset_tools import DETAILS

SAMPLING={"节省":3,"均衡":9,"精细":15}
LOCAL={"人物":["位置","起始姿态","朝向","表情","视线","动作","互动","状态","结束状态"],
       "场景":["时间","天气","视角","光线","空间布局","状态","结束状态"],
       "道具":["持有人","手部与位置","状态","视觉重点","互动","结束持有人","结束状态"]}

def sample_count(s,opts):
    ceiling=SAMPLING.get(opts.get("sampling"),9)
    duration=sum(b-a for a,b in s["ranges"])/FPS
    return min(ceiling,3 if duration<=3 else 5 if duration<=5 else 9 if duration<=10 else 13 if duration<=15 else 15)

def sample(folder,s,p,opts):
    count=sample_count(s,opts)
    total=sum(b-a for a,b in s["ranges"])
    def prepare(img):
        img=clean(img,p["mask"])
        scale=min(1,(768 if count<=5 else 576)/max(img.shape[:2]))
        return cv2.resize(img,None,fx=scale,fy=scale,interpolation=cv2.INTER_AREA)
    if count==3 and len(s["ranges"])==1 and s["ranges"][0]==[s.get("a"),s.get("b")]:
        return [prepare(read_img(folder/f"{s['source']}_{j}.jpg")) for j in range(3)],[0,.5,1]
    # Keep coverage anchors. For longer shots, use peaks of visual change in each time window.
    cap=cv2.VideoCapture(str(folder/"source.mp4"))
    peaks={}
    prev=None
    pos=-1
    try:
        stride=max(1,total//(count*7))
        for j in sorted({0,total//2,total-1,*range(0,total,stride)}):
            want=source_pos(s,j)
            # Repeated seeking decodes the same GOP for each candidate. Stream nearby frames once.
            if want<=pos or want-pos>2*FPS:
                cap.set(cv2.CAP_PROP_POS_FRAMES,want)
            else:
                for _ in range(want-pos-1):
                    if not cap.grab():
                        raise ValueError("跳过采样间隔时解码失败，请检查原片代理")
            ok,img=cap.read()
            pos=want
            if not ok:
                raise ValueError("分析采样失败，请检查原片代理和镜头范围")
            tiny=cv2.resize(img,(80,48),interpolation=cv2.INTER_AREA)
            diff=cv2.absdiff(tiny,prev).mean() if prev is not None else 0
            prev=tiny
            bucket=round(j*(count-1)/max(total-1,1))
            score=1000 if j in (0,total//2,total-1) else diff
            if bucket not in peaks or score>peaks[bucket][0]:
                peaks[bucket]=(score,j,prepare(img))
    finally:
        cap.release()
    rows=sorted(peaks.values(),key=lambda x:x[1])
    return [x[2] for x in rows],[round(x[1]/max(1,total-1),4) for x in rows]

def prior_context(p,i):
    if not i:
        return {}
    prev=p["shots"][i-1]
    context={}
    for k in prev["assets"]:
        a=p["assets"][k]
        block=prev.get("blocking",{}).get(k,{})
        row=dict(名称=title(a),镜末状态=block.get("结束状态") or block.get("状态",""))
        if a["kind"]=="道具":
            row["持有人"]=block.get("结束持有人") or prev.get("holders",{}).get(k,a["owner"])
        if a["kind"]=="场景":
            row["布局"]=block.get("空间布局") or a.get("details",{}).get("光线与布局","")
        context[a["identity"]]=row
    return context

def analysis_data(p,i,times):
    s=p["shots"][i]
    catalog=list(p["assets"].values())
    recent=prior_context(p,i)
    catalog.sort(key=lambda a:a["identity"] in recent)
    known=[dict(id=a["identity"],类型=a["kind"],名称=title(a),特征=a["desc"][:72]) for a in catalog[-55:]]
    return dict(已有=known,上镜结束=recent,前文=[t["action"] for t in p["shots"][max(0,i-3):i]],
                对白=s["dialog"],采样秒=[round(t*s["length"]/FPS,2) for t in times])

SCHEMA="""
返回单个 JSON，不写代码块。时间均为本镜相对时间。新身份留空，复用身份必须填已有id。
{"action":"动作与事件","start":"动作前可见的静态姿态","end":"动作结束状态","emotion":"情绪","camera":"景别运镜",
"director":{"景别":"","机位":"","运镜":"","情绪":"","光线":"","构图":"","节奏":"","动作强度":""},
"note":"镜头建议","assets":[{"kind":"人物/场景/道具","identity":"","name":"名称","version":"基础","desc":"稳定外观",
"important":true,"owner":"起始持有人或无","details":{},"blocking":{}}]}
details只写稳定特征。blocking只写本镜变化，起始和结束分开，不确定写待确认。字段按类型选择。
"""

def apply_analysis(p,i,data,times):
    s=p["shots"][i]
    if not isinstance(data.get("action"),str) or not data["action"].strip() or not isinstance(data.get("assets"),list):
        raise ValueError("视觉模型缺少动作或素材列表")
    book=p["assets"]
    prior=prior_context(p,i)
    links=[]
    holders={}
    blocking={}
    for row in data["assets"]:
        if not isinstance(row,dict):
            continue
        kind=row.get("kind")
        name=str(row.get("name") or "").strip()
        if kind not in DETAILS or not name:
            continue
        version=str(row.get("version") or "基础").strip()
        pool=[k for k,b in book.items() if b["kind"]==kind]
        same=[k for k in pool if row.get("identity") and book[k]["identity"]==row["identity"]]
        if not same and "待确认" not in name:
            byname=[k for k in pool if name in (book[k]["name"],book[k]["original"])]
            if len({book[k]["identity"] for k in byname})==1:
                same=byname
        key=next((k for k in same if book[k]["version"]==version),None)
        if not key:
            key=uid()
            first=book[same[0]] if same else None
            a=asset(kind,first["name"] if first else name,str(row.get("desc") or "待确认"),s["source"],version)
            if first:
                a.update(identity=first["identity"],original=first["original"])
            a.update(important=bool(row.get("important",True)),owner=str(row.get("owner") or ""))
            details=row.get("details")
            if isinstance(details,dict):
                a["details"]={k:str(details[k]) for k in DETAILS[kind] if details.get(k)}
            book[key]=a
        a=book[key]
        prev=prior.get(a["identity"],{})
        raw=row.get("blocking")
        local={k:str(raw[k]) for k in LOCAL[kind] if isinstance(raw,dict) and raw.get(k)}
        if kind=="道具":
            holder=local.pop("持有人","") or str(row.get("owner") or prev.get("持有人") or a["owner"])
            if holder:
                holders[key]=holder
            if prev.get("镜末状态") and "状态" not in local:
                local["状态"]=prev["镜末状态"]
        if kind=="场景" and prev.get("布局"):
            local.setdefault("空间布局",prev["布局"])
        if local:
            blocking[key]=local
        links.append(key)
    director=data.get("director")
    if isinstance(director,dict):
        for k,choices in DIRECTOR.items():
            if director.get(k) in choices and not s["director"].get(k):
                s["director"][k]=director[k]
    s.update(analyzed=True,action=data["action"],camera=str(data.get("camera","")),emotion=str(data.get("emotion","")),
             suggestion=str(data.get("note","")),assets=list(dict.fromkeys(links)),holders=holders,blocking=blocking,
             opening=str(data.get("start") or ""),ending=str(data.get("end") or ""),observed=data["action"],
             samples=times)

def classify(issues):
    result=[]
    for issue in issues:
        row=issue if isinstance(issue,dict) else {"evidence":str(issue)}
        evidence=str(row.get("evidence") or row.get("issue") or "").strip()
        if not evidence:
            continue
        kind=str(row.get("category",""))
        if kind not in ("身份","服装","场景","道具","构图","动作","运镜","闪烁","技术","文字"):
            kind=next((name for name,pattern in [("身份","人脸|变脸|身份|五官"),("服装","衣|服装"),("道具","握|道具"),
                ("场景","场景|空间"),("文字","字幕|文字|乱码"),("闪烁","闪烁|跳帧"),("技术","解码|时间线|编码")] if re.search(pattern,evidence)),"动作")
        result.append(dict(category=kind,evidence=evidence,fix=str(row.get("fix") or ""),
                      time=row.get("time") if isinstance(row.get("time"),(int,float)) else None))
    return result

def repair_plan(s,sizes):
    issues=s.get("qc_details") or classify([s.get("qc","")])
    visual=any(x["category"] in ("身份","服装","场景","道具","构图","文字") for x in issues)
    technical=bool(issues) and all(x["category"]=="技术" for x in issues)
    times=[x["time"] for x in issues if x.get("time") is not None]
    first=0
    if not visual and times and len(times)==len(issues):
        while first+1<len(sizes) and sum(sizes[:first+1])<=min(times)*FPS:
            first+=1
    return visual,technical,first


def analysis_prompt(opts,model,p,i,times):
    import json
    from prompt_rules import rule,GROUPS
    prompts=[rule(opts,k,model,p,对白=p["shots"][i]["dialog"]) for k in GROUPS["01  原片解析"]]
    return "\n".join(prompts)+SCHEMA+json.dumps(dict(稳定特征=DETAILS,本镜字段=LOCAL,导演可选值=DIRECTOR,
                        **analysis_data(p,i,times)),ensure_ascii=False)


def conflicts(p,s):
    """Only flag explicit conflicts; do not silently rewrite manual instructions."""
    notes=[]
    text=" ".join((s["note"],s["still"],s["video"]))
    camera=s["director"].get("运镜")
    if (camera=="固定" and re.search("推进|拉远|跟拍|环绕",text)) or (
            camera and camera!="固定" and re.search("固定机位|固定镜头",text)):
        notes.append("运镜设定与文字指令可能冲突")
    if "空镜" in s["still"] and any(p["assets"][k]["kind"]=="人物" for k in s["assets"]):
        notes.append("首帧要求空镜，但本镜关联了人物")
    for k in s["assets"]:
        a=p["assets"][k]
        if a["kind"] in p["redesign"] and a["replace"] and a["desc"] and a["desc"] in text and a["desc"] not in a["replace"]:
            notes.append(title(a)+" 新设定和旧描述同时存在")
        if a["original"]!=a["name"] and a["original"] and a["original"] in s["dialog"]:
            notes.append("原对白仍提及 "+a["original"]+"，请核对新名称 "+a["name"])
    return notes

