"""Project-derived status and prerequisites for the novel workspace."""
from original import STEPS,present,voiced

PAGES=("小说与剧本","资产库","分镜与提示词","声音与字幕")
PAGE={"script":0,"cast":1,"design":1,"board":2,"prompts":2,"voice":3,"image":2,"video":2,"export":2}
PURPOSE=("导入小说或粘贴正文","提取人物、场景和道具","设计分镜并编写图像与视频提示词","设置角色音色、旁白和字幕")
SHORT={"script":"生成剧本","cast":"提取资产","design":"绘制资产","board":"生成分镜",
       "prompts":"编写提示词","voice":"配音与字幕","image":"绘制首帧","video":"生成视频","export":"合成导出"}

def prerequisite(p,folder,step,only=None):
    """Return the missing input and a destination. One-click handles its own dependencies."""
    if step in ("script","all"):
        return
    if step=="image" and p["direct"]:
        return "文生视频模式已跳过首帧，填写视频提示词后可直接生成视频。","video"
    if step in ("cast","board"):
        missing=[str(i) for i,c in enumerate(p["chapters"],1) if not c["script"].strip()]
        if missing:
            return "请先补全剧本，第 "+"、".join(missing[:6])+" 段尚未完成。","script"
    if step in ("design","board") and not p["assets"]:
        return "还没有资产，请先提取或手动添加人物、场景、道具。","cast"
    if step in ("cast","board","design"):
        return
    if not p["shots"]:
        return "请先生成分镜，也可以手动新增镜头。","board"
    if step=="export" and p["music"] and not present(folder,p["music"]):
        return "背景音乐文件缺失，请在声音与字幕页重新导入或移除。","voice"
    rows=range(len(p["shots"])) if only is None else only
    for i in rows:
        s=p["shots"][i]
        name=f"第 {i+1} 镜"
        if step=="image":
            if not s["still"].strip():
                return name+"缺少首帧提示词，请先编写或手动填写。","prompts"
            if any(not present(folder,p["assets"][k]["file"]) for k in s["assets"]):
                return name+"关联的资产尚无定稿，请先绘制或导入参考图。","design"
        if step=="video":
            if not s["motion"].strip():
                return name+"缺少视频提示词，请先编写或手动填写。","prompts"
            if not p["direct"] and not present(folder,s["frame"]):
                return name+"缺少首帧，请先绘制分镜首帧。","image"
        if step=="export":
            if not present(folder,s["clip"]):
                return name+"缺少视频，请先补全分镜视频。","video"
            if s["fx"] and not present(folder,s["fx"]):
                return name+"音效文件缺失，请重新导入或移除。","voice"

def progress(p,folder):
    chapters,assets,shots=p["chapters"],p["assets"].values(),p["shots"]
    n,a,m=len(chapters),len(assets),len(shots)
    counts={
        "script":(sum(bool(c["script"].strip()) for c in chapters),n),
        "cast":(sum(bool(c["cast"]) for c in chapters),n),
        "design":(sum(present(folder,x["file"]) for x in assets),a),
        "board":(sum(c["board"] and not c.get("dirty") for c in chapters),n),
        "prompts":(sum(bool(s["still"].strip() and s["motion"].strip()) for s in shots),m),
        "voice":(sum(voiced(p,s,folder) for s in shots),m),
        "image":(sum(present(folder,s["frame"]) for s in shots),m),
        "video":(sum(present(folder,s["clip"]) for s in shots),m),
        "export":(int(present(folder,p["output"])),1)}
    dirty=any(c.get("dirty") for c in chapters)
    failed=[key for key,i in p["failures"]]
    states={}
    for k,(done,total) in counts.items():
        text=f"{done}/{total}" if total else "待制作"
        status="done" if total and done==total else "idle"
        if k=="export":
            text="已导出" if done else "待导出"
        if k=="image" and p["direct"]:
            status,text="skip","已跳过"
        elif k in failed:
            status,text="error",f"{failed.count(k)} 项失败"
        elif dirty and k in ("board","prompts","voice","image","video","export"):
            status,text="warn","待更新"
        elif status!="done" and prerequisite(p,folder,k):
            status="locked"
        states[k]=(status,text)
    target=next((k for k in STEPS if states[k][0] in ("error","idle","warn")),None)
    if target and states[target][0]=="idle":
        states[target]=("next",states[target][1])
    return states
