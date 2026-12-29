"""Service choices and non-secret settings. API keys never enter this structure."""
import re
import json
from pathlib import Path
from copy import deepcopy
from urllib.parse import urlsplit
from media import ROOT

STAGES={"vision":"分镜理解", "image":"素材与首帧", "video":"图生视频"}
MODES={"local":"本地运行", "cloud":"云端运行", "mixed":"混合运行"}
SERVICES={"local":"本地", "cloud":"阿里云百炼", "ark":"火山方舟",
          "custom":"自定义 · OpenAI 兼容", "gateway":"自定义 · 方舟兼容"}
LOCAL={"vision":"Ollama","image":"ComfyUI","video":"ComfyUI"}
MODELS={
    "local":{"vision":"local_vl"},
    "cloud":{"vision":"cloud_vl","image":"cloud_img","video":"cloud_vid"},
    "ark":{"vision":"ark_vl","image":"ark_img","video":"ark_model"},
    "custom":{"vision":"custom_vl","image":"custom_img"},
    "gateway":{"vision":"gateway_vl","image":"gateway_img","video":"gateway_vid"},
}
OPTIONS={
    "local_vl":["qwen3-vl:4b","qwen3-vl:2b","qwen3-vl:8b"],
    "cloud_vl":["qwen3-vl-plus","qwen3-vl-flash"],
    "cloud_img":["qwen-image-2.1-turbo","qwen-image-2.1-pro"],
    "cloud_vid":["wan2.6-i2v-flash"],
    "ark_vl":["doubao-seed-2-0-lite-260215","doubao-seed-1-6-vision-250815"],
    "ark_img":["doubao-seedream-4-5-251128","doubao-seedream-4-0-250828"],
    "ark_model":["doubao-seedance-2-0-260128","doubao-seedance-2-5-260628"],
}
DEFAULT=dict(mode="local",vision="local",image="local",video="local",
             workspace="",ollama="11434",comfy="8188",custom_url="",gateway_url="")
for fields in MODELS.values():
    for field in fields.values():
        DEFAULT[field]=OPTIONS.get(field,[""])[0]
for stage in STAGES:
    DEFAULT["cloud_"+stage]="cloud"
    DEFAULT["mixed_"+stage]="local" if stage=="vision" else "cloud"

def api_base(value):
    value=value.strip().rstrip("/")
    url=urlsplit(value)
    if (not url.hostname or url.username is not None or url.query or url.fragment
        or any(c in value for c in "\\?#") or any(c.isspace() for c in value)
        or url.port==0 or not (url.scheme=="https" or
        (url.scheme=="http" and url.hostname in ("localhost","127.0.0.1","::1")))):
        raise ValueError("请填写 HTTPS API 基础地址，不含密钥、参数或片段。本机可用 HTTP。")
    if url.path.endswith(("/chat/completions","/images/edits","/images/generations","/contents/generations/tasks","/models")):
        raise ValueError("只需填写 API 基础地址，如 https://example.com/v1，不要附加具体接口路径。")
    return value


SLOTS={"vision":"分镜理解","opt":"提示词优化","person":"人物生成","scene":"场景生成",
       "prop":"道具生成","image":"分镜首帧","video":"图生视频","motion":"动作跟随"}
KINDS={"vision":"视觉理解","opt":"文本优化","image":"图片生成","video":"视频生成","motion":"动作跟随","any":"未分类"}
PROTOCOLS={"custom":"OpenAI 兼容","gateway":"方舟兼容","cloud":"百炼兼容"}
ASSETS={"人物":"person","角色":"person","场景":"scene","背景":"scene","道具":"prop"}
MOTION="wan2.7-videoedit"
DEFAULT.update(providers={},catalog={},flows={},advanced=False,chosen={},slots={})

def services(c):
    return {**SERVICES,**{k:v["name"] for k,v in c.get("providers",{}).items()}}

def protocol(c,key):
    return c.get("providers",{}).get(key,{}).get("protocol",key)

def address(c,key):
    return c.get("providers",{}).get(key,{}).get("url",c.get(key+"_url",""))

def base_stage(s):
    return {"opt":"vision","motion":"video"}.get(s,s if s in STAGES else "image")

def category(s):
    return s if s in KINDS else "image"

def supported(c,key,s):
    if s=="motion":
        return key=="cloud"
    return base_stage(s) in MODELS.get(protocol(c,key),{} ) or key=="local"

def load_settings(data):
    c=deepcopy(DEFAULT)
    for k,v in DEFAULT.items():
        if isinstance(v,str) and isinstance(data.get(k),str):
            c[k]=data[k]
    c["advanced"]=data.get("advanced") is True
    for k,v in data.get("providers",{}).items():
        if re.fullmatch("p_[0-9a-f]+",k) and v.get("protocol") in PROTOCOLS:
            c["providers"][k]={a:v[a] for a in ("name","protocol","url")}
    for k in ("catalog","flows","chosen","slots"):
        if isinstance(data.get(k),dict):
            c[k]=deepcopy(data[k])
    for s in STAGES:
        for prefix in ("","cloud_","mixed_"):
            k=prefix+s
            if not supported(c,c[k],s) or (prefix=="cloud_" and c[k]=="local"):
                c[k]=DEFAULT[k]
    active={c[k] for k in STAGES}
    inferred="local" if active=={"local"} else "mixed" if "local" in active else "cloud"
    c["mode"]="mixed" if data.get("mode")=="mixed" else inferred
    if c["mode"]!="local":
        for s in STAGES:
            c[c["mode"]+"_"+s]=c[s]
    return c

def selection(c,s):
    if s in STAGES:
        key=c[s]
        field=MODELS.get(key,{}).get(s)
        default=s+".json" if key=="local" else ""
        mid=c[field] if field else c.get("chosen",{}).get(key,{}).get(s,default)
        return key,mid.strip()
    if c.get("advanced"):
        pair=c["slots"].get(c["mode"],{}).get(s)
        if pair:
            return tuple(pair)
    if s=="motion":
        return ("cloud",MOTION) if c["video"]=="cloud" else ("","")
    if s=="opt":
        return "",""
    return selection(c,"image")

def assign(c,s,key,mid):
    mid=mid.strip()
    if s not in STAGES:
        c["slots"].setdefault(c["mode"],{})[s]=[key,mid]
        return
    c[s]=key
    if c["mode"]!="local":
        c[c["mode"]+"_"+s]=key
    field=MODELS.get(key,{}).get(s)
    if field:
        c[field]=mid
    else:
        c["chosen"].setdefault(key,{})[s]=mid

def model_id(c,s):
    return selection(c,s)[1]

def active_slots(c):
    if not c.get("advanced"):
        return list(STAGES)
    return [s for s in SLOTS if selection(c,s)[0]]

def needed(c,stages,tracking=False):
    result=list(stages)
    if c.get("advanced") and "image" in stages:
        result+=["person","scene","prop"]
        if selection(c,"opt")[0]:
            result.append("opt")
    if tracking:
        result.append("motion")
    return result

def workflow(c,s,mid=None):
    name=mid or model_id(c,s)
    if name==s+".json":
        path=ROOT/"workflows"/name
    else:
        item=c.get("flows",{}).get(name)
        if not item or item["kind"]!=s:
            raise ValueError("请重新选择 "+STAGES[s]+" 工作流")
        path=Path(item["path"])
    try:
        graph=json.loads(path.read_text("utf-8-sig"))
    except (OSError,ValueError):
        raise ValueError("无法读取工作流 "+name+"，请检查文件位置和 JSON 格式") from None
    if not isinstance(graph,dict) or not graph or any(not isinstance(n,dict) or
            not n.get("class_type") or not isinstance(n.get("inputs"),dict) for n in graph.values()):
        raise ValueError("请使用 ComfyUI 导出的 API 格式工作流")
    values=[v for n in graph.values() for v in n["inputs"].values() if isinstance(v,str)]
    if s.startswith("text_"):
        if "$prompt" not in values or "$image" in values or "$reference" in values:
            raise ValueError("纯文本工作流需要 $prompt 且不接收参考图")
    elif "$image" not in values or "$prompt" not in values:
        raise ValueError("工作流需要包含 $image 和 $prompt 输入占位符")
    return graph

def validate(c,stages):
    for s in stages:
        key,mid=selection(c,s)
        if not supported(c,key,s):
            raise ValueError(SLOTS[s]+"需要选择兼容供应商"+("（百炼视频编辑）" if s=="motion" else ""))
        if key=="local":
            base=base_stage(s)
            port=c["ollama" if base=="vision" else "comfy"]
            if not re.fullmatch("[0-9]{1,5}",port) or not 1<=int(port)<=65535:
                raise ValueError(SLOTS[s]+"的本地端口应在 1 到 65535 之间")
            if base!="vision" and mid!=base+".json":
                workflow(c,base,mid)
        elif key=="cloud" and not re.fullmatch("[a-zA-Z0-9-]*",c["workspace"]):
            raise ValueError("百炼工作空间仅填写 ID")
        elif key in ("custom","gateway") or key in c.get("providers",{}):
            api_base(address(c,key))
        if not mid:
            raise ValueError("请填写"+SLOTS[s]+"的模型 ID")

def backend_id(c,s):
    key,mid=selection(c,s)
    if key=="local" and base_stage(s)!="vision":
        if mid==base_stage(s)+".json":
            return (ROOT/"workflows"/mid).read_text("utf8")
        return workflow(c,base_stage(s),mid)
    if key=="cloud" or (key=="ark" and s=="video"):
        return mid
    if key in SERVICES:
        return [key,address(c,key).rstrip("/"),mid]
    return [key,protocol(c,key),address(c,key).rstrip("/"),mid]

def model_list(c,key):
    items={}
    for stage,field in MODELS.get(key,{}).items():
        for mid in OPTIONS.get(field,[]):
            items[mid]=dict(kind=stage)
    if key=="cloud":
        items[MOTION]=dict(kind="motion")
    items.update(c["catalog"].get(key,{}))
    return {k:v for k,v in items.items() if not v.get("hidden")}

def remember(c,key,mid,kind="any"):
    if not mid:
        return
    records=c["catalog"].setdefault(key,{})
    if mid not in records or records[mid].get("hidden"):
        records[mid]={"kind":kind}

def forget_provider(c,key):
    c["providers"].pop(key)
    for name in ("chosen","catalog"):
        c[name].pop(key,None)
    for s in STAGES:
        for prefix in ("","cloud_","mixed_"):
            if c[prefix+s]==key:
                c[prefix+s]="cloud"
    for slots in c["slots"].values():
        for s,pair in list(slots.items()):
            if pair[0]==key:
                del slots[s]
