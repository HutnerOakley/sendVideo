"""Settings probes. Only trial() issues inference requests."""
import tempfile
from pathlib import Path
import cv2
import numpy as np
from engines import Engines, request
from media import run, FPS
from routing import (selection, validate, workflow, model_list, category,
                     base_stage, protocol, SLOTS, api_base, address)

def check(cfg,keys,s,level):
    key,mid=selection(cfg,s)
    base=base_stage(s)
    if level=="static":
        validate(cfg,[s])
        if key=="local" and base!="vision":
            workflow(cfg,base,mid)
            return "ok","工作流结构和占位符有效，节点与权重请用连接测试确认",[]
        kind=model_list(cfg,key).get(mid,{}).get("kind","any")
        if kind!="any" and kind!=category(s) and not (kind=="vision" and s=="opt"):
            return "warn","模型分类与"+SLOTS[s]+"不符，请检查模型能力",[]
        return "ok","地址与协议配置有效，实际能力待试运行",[]
    if not mid and level in ("list","check","connect") and key!="local":
        if key not in ("cloud","ark"):
            api_base(address(cfg,key))
    else:
        validate(cfg,[s])
    engine=Engines(cfg,keys).for_slot(s)
    if level=="trial":
        trial(engine,s)
        return "ok","实际调用成功，已验证返回内容",[]
    if level=="connect":
        if key=="local":
            url=engine.ollama+"/api/version" if base=="vision" else engine.comfy+"/system_stats"
            request("GET",url,timeout=(4,12)).json()
        else:
            proto=protocol(cfg,key)
            path="/compatible-mode/v1/models" if proto=="cloud" else "/models"
            engine.service(proto,path,timeout=(5,12))
        return "ok","服务已连接 · 未验证生成权限",[]
    if s=="motion":
        engine.cfg["cloud_vid"]=mid
    state,msg,ids=engine.check(base)
    if level=="list" and ids:
        return "ok",f"获取到 {len(ids)} 个模型，已更新模型库",ids
    return state,msg,ids

def trial(engine,s):
    prompt="白色背景，一只蓝色纸船缓慢前进，固定镜头。"
    pic=np.full((576,1024,3),245,np.uint8)
    cv2.fillConvexPoly(pic,np.array([[280,255],[744,255],[652,365],[375,365]]),(200,115,53))
    if s=="opt":
        engine.chat([],"将下面的描述精简成一条提示词："+prompt)
    elif s=="vision":
        result=engine.describe([pic]*3,'只输出 JSON，含 action 字符串描述画面和 assets 数组。')
        if not result.get("action") or not isinstance(result.get("assets"),list):
            raise ValueError("未返回分镜所需的 action 和 assets")
    elif base_stage(s)=="image":
        raw=engine.picture(prompt,[pic,pic] if s=="image" else [pic],1024,576,101)
        if cv2.imdecode(np.frombuffer(raw,np.uint8),cv2.IMREAD_COLOR) is None:
            raise ValueError("返回内容无法解码为图片")
    else:
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            motion=None
            if s=="motion":
                cv2.imencode(".png",pic)[1].tofile(folder/"sample.png")
                run("-loop",1,"-i",folder/"sample.png","-t",2,"-r",FPS,"-pix_fmt","yuv420p",folder/"source.mp4")
                motion=(folder,{"a":0,"b":FPS*2})
            raw=engine.video(prompt,pic,2,101,"720P",folder/"trial.task",motion)
            path=folder/"result.mp4"
            path.write_bytes(raw)
            cap=cv2.VideoCapture(str(path))
            try:
                if not cap.read()[0]:
                    raise ValueError("返回内容无法解码为视频")
            finally:
                cap.release()
