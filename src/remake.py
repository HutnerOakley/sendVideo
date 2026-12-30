"""翻拍时间线和资产。源区间不随排序和变速改变，版本共享身份编号。"""
from copy import deepcopy
import json
import re
import shutil
import uuid
from pathlib import Path

import cv2
import numpy as np

from media import FPS, STYLES, read_img, save_json
from engines import fingerprint

KINDS=["人物","场景","道具"]
MODES={"仅换画风":[],"角色翻拍":["人物"],"全面翻拍":KINDS,"自由翻拍":KINDS}
DEFAULTS=dict(custom_style="",mode="全面翻拍", redesign=KINDS, policy="重要资产", mask=[0,0,0,0], follow=False,
              script="", relations="", summary="", history=[], ledger=[], budget=0, faults=[], output="")
from prompt_rules import TEMPLATES,FIELDS,expand,template,style_values,rule
ILLUSTRATIONS=dict(人物="人物三视图",场景="场景设定图",道具="道具设定图")
DIRECTOR={"景别":["远景","全景","中景","近景","特写","大特写"],"运镜":["固定","推进","拉远","横移","跟拍","环绕","升降"],
          "机位":["平视","俯视","仰拍","侧拍","背拍","第一人称"],"情绪":["开心","悲伤","愤怒","惊讶","恐惧","绝望","平静"],
          "光线":["自然光","逆光","月光","烛光","柔光","冷光"],"动作强度":["轻微","自然","剧烈"],"构图":["沿用原构图","居中","三分法","对称"],"节奏":["缓慢","正常","快速","慢动作"]}

def uid():
    return uuid.uuid4().hex[:12]

def inside(folder,name):
    path=(folder/name).resolve()
    if not path.is_relative_to(folder.resolve()):
        raise ValueError("项目引用的素材不在项目目录内")
    return path

def asset(kind,name,desc,source,version="基础"):
    return dict(kind=kind,name=name,desc=desc,original=name,identity=uid(),version=version,source=source,
                ref="",file="",face="",locked=False,important=True,revision=0,replace="",owner="",prompt="",
                history=[],views=[],confirmed=False,tags="")

def visual_description(a):
    base=a["replace"] or a["desc"]
    details=[]
    for field,value in a.get("details",{}).items():
        if not value or value in base:
            continue
        if a["replace"] and any(part in base for part in field.split("与")):
            continue
        if a["replace"] and field in ("服装","颜色与细节") and re.search("[红黄绿蓝紫白黑灰青金银]色",base):
            continue
        details.append(value)
    return "，".join(dict.fromkeys(x for x in [base,*details] if x))

def asset_prompt(p,a,opts,model=""):
    return rule(opts,ILLUSTRATIONS[a["kind"]],model,p,名称=title(a),描述=visual_description(a))

def variant(a,title):
    b=deepcopy(a)
    b.update(version=title,locked=False,confirmed=False,history=[],views=[],ref=a["file"] or a["ref"],
             file="",face="",revision=0,prompt="",candidates=[],view_names={},error="",favorite=False)
    return b

def upgrade(folder,p):
    if p.get("type")=="novel_original" or not p.get("shots"):
        raise ValueError("需要翻拍项目")
    if p.get("schema")!=6:
        if p.get("schema")!=0 and (folder/"project.json").exists() and not (folder/"project-v05.json").exists():
            shutil.copyfile(folder/"project.json",folder/"project-v05.json")
        mapping={}
        assets={}
        for name,old in p["assets"].items():
            k=mapping[name]=uid()
            kind={"角色":"人物","背景":"场景"}.get(old["kind"],old["kind"])
            a=asset(kind,name,old["desc"],old["shot"])
            a.update(old)
            a["kind"]=kind if kind in KINDS else "道具"
            if a["ref"]:
                a.update(locked=True,file=a["ref"])
            assets[k]=a
        p["assets"]=assets
        for i,s in enumerate(p["shots"]):
            s.update(id=uid(),source=i,ranges=[[s["a"],s["b"]]],length=s["b"]-s["a"],
                     assets=[mapping[k] for k in s["assets"]],history=[],director={},parts=[],locked=False,
                     frozen=False,still="",video="",negative="",motion=s.get("motion",False),revision=s.get("revision",0))
        p.update(type="video_remake",schema=6)
    for k,v in DEFAULTS.items():
        p.setdefault(k,deepcopy(v))
    for s in p["shots"]:
        if (not isinstance(s["source"],int) or s["length"]<1 or set(s["assets"])-p["assets"].keys()
            or not s["ranges"] or any(not 0<=x<y<=p["frames"] for x,y in s["ranges"])):
            raise ValueError("项目分镜或素材关联损坏")
        for field in ("frame","clip","end"):
            if s.get(field) and not inside(folder,s[field]).is_file():
                s.pop(field)
        if s.get("clip"):
            s.setdefault("approved_frame",True)
        if not s.get("frame"):
            s.update(frame_lock=False,approved_frame=False)
        if s.get("reference") and not inside(folder,s["reference"]).is_file():
            s.pop("reference")
    for a in p["assets"].values():
        a.setdefault("tags","")
        a["candidates"]=[v for v in a.get("candidates",[]) if not v["file"] or inside(folder,v["file"]).is_file()]
        if a["file"] and not inside(folder,a["file"]).is_file():
            a.update(confirmed=False,error="定稿文件缺失")
        a["views"]=[v for v in a["views"] if inside(folder,v).is_file()]
        for field in ("ref","file","face"):
            if a[field] and not inside(folder,a[field]).is_file():
                a[field]=""
    return p

def load(folder):
    p=json.loads((folder/"project.json").read_text("utf-8-sig"))
    if not (folder/"source.mp4").is_file():
        raise ValueError("项目缺少 source.mp4")
    return upgrade(folder,p)

SHOT_FIELDS="""ranges source silent frame clip parts still video negative note length action dialog director motion end holders blocking positions
assets reference continuity linked_clip sent_image sent_video refs frame_info clip_info qc revision
approved_frame approved_clip part_text part_rev part_sizes sent_parts opening ending observed samples plan plan_sizes plan_video plan_style qc_details manual_video keep_video correction repair_frame""".split()
MOTION={"运镜","节奏","动作强度"}

def snapshot(s):
    return {k:deepcopy(s[k]) for k in SHOT_FIELDS if k in s}

def remember(obj):
    if "ranges" in obj:
        snap=snapshot(obj)
    else:
        snap={k:deepcopy(obj.get(k,{} if k in ("view_names","details") else "")) for k in
              ("file","face","ref","desc","replace","prompt","views","details","view_names","owner","version","name")}
    if any(snap.get(k) for k in ("file","frame","clip","ref")) and (not obj["history"] or obj["history"][-1]!=snap):
        obj["history"].append(snap)

def pinned(s,key):
    return s["frozen"] or key in s.get("pins",[])

def invalidate(s,picture=True,words=True):
    if s.get("clip") or not s.get("frame_lock") and picture:
        remember(s)
    if picture and not s.get("frame_lock"):
        for key in ("frame","frame_info","refs","sent_image","linked_clip","approved_frame"):
            s.pop(key,None)
    if words:
        if picture and not pinned(s,"still"):
            s["still"]=""
        if not pinned(s,"video"):
            s["video"]=""
            s.pop("manual_video",None)
            s.pop("keep_video",None)
            s.pop("plan",None)
    for key in ("clip","qc","qc_details","correction","repair_frame","clip_info","approved_clip","sent_video","sent_parts","failure"):
        s.pop(key,None)
    s["parts"]=[]

def sync_links(p):
    previous=""
    stale=[]
    for i,s in enumerate(p["shots"]):
        if s.get("linked_clip") and s["linked_clip"]!=previous and not (s["locked"] or s.get("frame_lock")):
            invalidate(s,True,False)
            stale.append(i)
            p["output"]=""
        previous=s.get("clip","")
    return stale

def shot_state(s):
    if s.get("failure"):
        return "失败"
    if s.get("qc") not in (None,"通过"):
        return "质检异常"
    if s.get("clip"):
        return "已完成" if s.get("approved_clip") else "待确认视频"
    if s.get("frame"):
        return "待生成视频" if s.get("approved_frame") else "待确认首帧"
    return "待更新" if s["history"] else "未生成"

def source_pos(s,index):
    count=sum(b-a for a,b in s["ranges"])
    pos=min(count-1,max(0,index))
    for a,b in s["ranges"]:
        if pos<b-a:
            return a+pos
        pos-=b-a

def affected(p,keys):
    return [i for i,s in enumerate(p["shots"]) if set(keys).intersection(s["assets"])]

def rebind(p,old,new,indices):
    for i in indices:
        s=p["shots"][i]
        if s["locked"] or old not in s["assets"]:
            continue
        invalidate(s)
        for mapping in ("holders","blocking","positions"):
            bindings=s.get(mapping,{})
            if old in bindings:
                text=bindings.pop(old)
                if new:
                    bindings[new]=text
        s["assets"]=list(dict.fromkeys(new if k==old else k for k in s["assets"] if k!=old or new))

def timeline(p,i,op,split=None):
    shots=p["shots"]
    s=shots[i]
    if s["locked"]:
        raise ValueError("请先解除分镜锁定")
    if op=="删除":
        if len(shots)==1:
            raise ValueError("请至少保留一镜")
        shots.pop(i)
    if op=="合并":
        if i+1>=len(shots) or shots[i+1]["locked"]:
            raise ValueError("下一镜不存在或已锁定")
        if bool(s.get("silent"))!=bool(shots[i+1].get("silent")):
            raise ValueError("原声镜头和静音过渡镜头请分开保留，以免对白错位")
        b=shots.pop(i+1)
        invalidate(s)
        for field in ("holders","positions","blocking"):
            s.setdefault(field,{}).update(b.get(field,{}))
        s["ranges"]+=b["ranges"]
        s["length"]+=b["length"]
        s["assets"]=list(dict.fromkeys(s["assets"]+b["assets"]))
        for key in ("dialog","action","note"):
            s[key]=" ".join([s[key],b[key]]).strip()
    if op=="复制":
        b=deepcopy(s)
        b.update(id=uid(),history=[],locked=False)
        shots.insert(i+1,b)
        return i+1
    if op in ("新增","拆分"):
        b=deepcopy(s)
        b.update(id=uid(),history=[],parts=[],frozen=False,pins=[],frame_lock=False,continuity=0,reference="",end="",part_text={},part_rev={})
        b.pop("clip",None)
        b.pop("frame",None)
        invalidate(b)
        if op=="新增":
            b.update(action="过渡空镜",dialog="",note="",silent=True,length=2*FPS,motion=False,assets=[k for k in s["assets"] if p["assets"][k]["kind"]=="场景"])
        else:
            total=sum(y-x for x,y in s["ranges"])
            if min(total,s["length"])<2:
                raise ValueError("当前分镜太短")
            n=split or s["length"]//2
            if not 0<n<s["length"]:
                raise ValueError("请选择镜头内的拆分点")
            left=max(1,min(total-1,round(n*total/s["length"])))
            first,second=[],[]
            for x,y in s["ranges"]:
                cut=min(y,x+left)
                if x<cut:
                    first.append([x,cut])
                if cut<y:
                    second.append([cut,y])
                left-=cut-x
            invalidate(s)
            s["ranges"],b["ranges"]=first,second
            s["length"],b["length"]=n,s["length"]-n
            for item in (s,b):
                item["dialog"]=" ".join(t for a,z,t in p["captions"] if any(a*FPS<y*1000 and z*FPS>x*1000 for x,y in item["ranges"]))
        shots.insert(i+1,b)
        i+=1
    if op in ("合并","拆分"):
        for item in ([s,b] if op=="拆分" else [s]):
            item.update(part_text={},part_rev={})
            for key in ("plan","opening","ending","observed","samples"):
                item.pop(key,None)
    return min(i,len(shots)-1)

def chunks(s,seconds):
    n=s["length"]
    count=(n+seconds*FPS-1)//(seconds*FPS)
    return [round((j+1)*n/count)-round(j*n/count) for j in range(count)]

def title(a):
    return a["name"]+" · "+a["version"]

def boundaries(s):
    action=s["action"]
    current=s.get("observed")==action
    steps=[x.strip() for x in re.split(r"[，。；,;]|然后|随后|接着|再将",action) if x.strip()]
    start=s.get("opening") if current else ""
    end=s.get("ending") if current else ""
    if action in ("画面相对静止","画面运动明显"):
        return "遵循构图参考的起始姿态",end or "动作自然收束"
    return start or ("动作前一瞬，准备"+steps[0] if steps else "自然起始姿态"),end or "动作自然收束"

def shot_values(p,s,still=False):
    start,end=boundaries(s)
    action=s["action"]
    controls=[f"{k} {v}" for k,v in s["director"].items() if v and (not still or k not in MOTION)]
    names=[]
    for k in s["assets"]:
        a=p["assets"][k]
        redesign=a["kind"] in p["redesign"]
        def update(text):
            if a["original"]:
                text=text.replace(a["original"],a["name"])
            if redesign and a["replace"] and a["desc"]:
                text=text.replace(a["desc"],a["replace"])
            return text
        action,start,end=map(update,(action,start,end))
        holder=s.get("holders",{}).get(k,a["owner"])
        desc=visual_description(a) if redesign else a["desc"]
        names.append(title(a)+" "+desc+(" 持有人"+holder if holder and a["kind"]=="道具" else ""))
        local=s.get("blocking",{}).get(k,{})
        block="，".join(name+str(v) for name,v in local.items() if v and
            (not still or name not in ("动作","互动","结束状态","结束持有人")))
        if block:
            controls.append(title(a)+" "+block)
    return dict(动作=action,起始=start,结束=end,资产="；".join(names),时长=round(s["length"]/FPS,2),对白=s["dialog"],
                要求="。".join(x for x in [s["note"],*controls] if x),**style_values(p))

def words(p,s,opts,model="",video_model=""):
    still=shot_values(p,s,True)
    motion=shot_values(p,s)
    return (expand(template(opts,"分镜图片",model),still),
            expand(template(opts,"分镜视频",video_model or model),motion),
            expand(template(opts,"负面提示词",model),motion))

def compact_prompt(required,extras,limit):
    # Whole clauses only. Never silently cut a hand-written instruction or reference mapping.
    parts=[]
    for item in required:
        text=item.strip(" 。\n")
        if text and text not in parts:
            parts.append(text)
    if len("。".join(parts))>limit:
        raise ValueError(f"必要提示词超过 {limit} 字，请精简本镜指令、资产描述或提高字数上限。未发送截断内容。")
    for item in extras:
        for text in re.split(r"[。\n]",item):
            text=text.strip()
            if text and text not in parts and len("。".join([*parts,text]))<=limit:
                parts.append(text)
    return "。".join(parts)

def render_prompt(p,s,opts,video=False,model="",mapping="",segment=None):
    values=shot_values(p,s,not video)
    def get(k):
        return expand(template(opts,k,model),values)
    positive=s["video" if video else "still"]
    limit=min(1350 if video else 3600,opts.get("limit",1300))
    required=[get("全片视觉风格规范"),mapping]
    extras=[]
    if segment is not None:
        j,sizes,task=segment
        start=sum(sizes[:j])/FPS
        required.extend([f"第{j+1}/{len(sizes)}段，{start:.2f}至{start+sizes[j]/FPS:.2f}秒，仅执行：{task}",get("长镜头分段规划")])
        if j:
            required.append(get("首尾帧衔接"))
        if not task or pinned(s,"video") or s.get("manual_video") or s.get("keep_video"):
            required.append(positive)
        else:
            required.extend([values["要求"],"本段只拍上述进度，以下为整体镜头风格参考"])
            extras.append(s.get("plan_style",""))
            for k in s["assets"]:
                a=p["assets"][k]
                holder=s.get("holders",{}).get(k,a["owner"]) if a["kind"]=="道具" else ""
                extras.append(title(a)+(" 起始持有人"+holder if holder and not j else ""))
    else:
        required.append(positive)
    if s.get("continuity") and (not video or not segment or not segment[0]):
        required.append(get("首尾帧衔接"))
    if s.get("correction") and (video or s.get("repair_frame")):
        required.append(s["correction"])
    kinds={p["assets"][k]["kind"] for k in s["assets"]}
    if video and segment is None and not s.get("motion"):
        extras.append(get("动作时间规划"))
    for kind,key in zip(KINDS,("人物身份一致性","场景空间连续性","道具状态连续性")):
        if kind in kinds:
            extras.append(get(key))
    neg=[s["negative"]]
    if not pinned(s,"negative"):
        neg.append(get("视频负面提示词" if video else "图片负面提示词"))
        if "人物" in kinds:
            neg.append("变脸，多余肢体，手指畸形，脚底滑动" if video else "五官错位，多余肢体，手指畸形，肢体穿插")
        if "道具" in kinds:
            neg.append("物件变形，持握穿模")
    negatives="，".join(dict.fromkeys(v.strip() for v in re.split("[，,、]", "，".join(neg)) if v.strip()))
    if negatives:
        required.append("避免："+negatives)
    required.append("无文字、无字幕、无水印")
    # If expanded asset prose is too long, prioritise names, versions, holders and blocking.
    # Only shorten automatic descriptions; hand-written, pinned and AI-polished text stays intact.
    if (segment is None and len("。".join(required))>limit and values["资产"] and
            not pinned(s,"video" if video else "still") and positive==get("分镜视频" if video else "分镜图片")):
        short=[]
        details=[]
        for k in s["assets"]:
            a=p["assets"][k]
            holder=s.get("holders",{}).get(k,a["owner"]) if a["kind"]=="道具" else ""
            short.append(title(a)+(" 持有人"+holder if holder else ""))
            desc=visual_description(a) if a["kind"] in p["redesign"] else a["desc"]
            if desc:
                details.append(title(a)+" "+desc)
        required=[v.replace(values["资产"],"；".join(short)) if v==positive else v for v in required]
        extras.extend(details)
    return compact_prompt(required,extras,limit)

def segment_tasks(s,sizes):
    plan=s.get("plan",[])
    if s.get("plan_sizes")==sizes and s.get("plan_video")==s["video"] and len(plan)==len(sizes):
        return plan
    actions=[x.strip() for x in re.split(r"[，。；,;]|然后|随后|接着",s["action"]) if x.strip()]
    result=[]
    for j in range(len(sizes)):
        a=round(j*len(actions)/len(sizes))
        b=round((j+1)*len(actions)/len(sizes))
        task="，".join(actions[a:b])
        if not task:
            task="准备动作，保持起始姿态" if not j else "延续已开始的运动和表情，不重新起势"
        if j==len(sizes)-1:
            task+="，"+boundaries(s)[1]
        result.append(task)
    return result

def segment_text(p,s,opts,model,j,sizes):
    custom=s.get("part_text",{}).get(str(j),"")
    if len(sizes)==1 and not custom:
        return render_prompt(p,s,opts,True,model)
    task=custom or segment_tasks(s,sizes)[j]
    return render_prompt(p,s,opts,True,model,segment=(j,sizes,task))


def clean(pic,box):
    if not any(box):
        return pic
    h,w=pic.shape[:2]
    x,y,r,b=[round(v*t/100) for v,t in zip(box,[w,h,w,h])]
    mask=np.zeros((h,w),np.uint8)
    mask[y:b,x:r]=255
    return cv2.inpaint(pic,mask,4,cv2.INPAINT_TELEA)

def detect(pic):
    h,w=pic.shape[:2]
    g=cv2.cvtColor(pic,cv2.COLOR_BGR2GRAY)
    edges=cv2.morphologyEx(cv2.threshold(g,195,255,cv2.THRESH_BINARY)[1],cv2.MORPH_CLOSE,
                           cv2.getStructuringElement(cv2.MORPH_RECT,(max(5,w//35),3)))
    boxes=[cv2.boundingRect(c) for c in cv2.findContours(edges,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)[0]]
    boxes=[a for a in boxes if a[1]>.56*h and .012*h<a[3]<.12*h and a[2]>.16*w and a[2]>3*a[3]]
    if not boxes:
        return [0,0,0,0]
    x,y,r,b=max(boxes,key=lambda a:a[2])
    return [max(0,int(100*x/w)-2),int(100*y/h)-1,min(100,int(100*(x+r)/w)+2),min(100,int(100*(y+b)/h)+2)]

