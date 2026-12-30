"""Remake navigation. Only the workbench commits a page change."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QWidget,QHBoxLayout,QLabel,QSizePolicy,QFrame,QMessageBox
from widgets import button
from asset_tools import needs
from media import FPS

TITLES=("导入视频","确认素材","分镜制作","成片导出")
LOCKED=("选择本地视频或打开已有项目","请先导入视频，再解析人物、场景和道具。",
        "请先导入视频，系统将在本地自动切分镜头。","请先导入视频或打开已有项目，再查看可导出的内容。")
# Use Windows system glyphs, including a monochrome lock.
MARKS={"locked":("\ue72e","#929eb4"),"done":("\ue73e","#77e4bc"),"next":("\ue72a","#c0a8ff"),
       "idle":("\uecca","#aab5ce"),"busy":("\ue895","#83ccff"),"warn":("\ue7ba","#ffc279"),
       "error":("\ue783","#ff949e")}

def steps(p,clips,exported):
    if not p:
        return [("next","等待导入",LOCKED[0])]+[("locked","待导入",msg) for msg in LOCKED[1:]],0
    shots=p["shots"]
    n=len(shots)
    parsed=sum(bool(s.get("analyzed") or s["locked"]) for s in shots)
    assets=[a for a in p["assets"].values() if needs(p,a)]
    confirmed=sum(bool(a["file"] and a["confirmed"]) for a in assets)
    frames=sum(bool(s.get("frame")) for s in shots)
    missing=n-clips
    stale=[i+1 for i,s in enumerate(shots) if not s.get("clip") and s["history"]]
    errors=sum(bool(s.get("failure")) for s in shots)
    review=sum(s.get("qc") not in (None,"通过") for s in shots)
    analysis=parsed<n or p.get("pending_script")
    atext=f"已确认 {confirmed}/{len(assets)}"
    info=f"已解析或锁定 {parsed}/{n} 镜，{atext} 项需绘制的素材"
    if not p["redesign"]:
        art=("done","沿用原片","无需重绘素材，可直接查看分镜")
    elif any(a.get("error") for a in assets) or any(s.get("failure")=="解析" for s in shots):
        art=("error","待修复",info+"，请检查解析或素材错误")
    elif analysis:
        detail=f"解析 {parsed}/{n}" if parsed else "待 AI 解析"
        art=("next",detail if parsed<n else "待整理剧本",info)
    elif confirmed<len(assets):
        pending=any(a["history"] and not a["file"] for a in assets)
        art=("warn" if pending or p.get("art_queue") else "next","素材待更新" if pending else atext,info)
    else:
        art=("done",atext if assets else "无需绘图",info)
    progress=f"{clips}/{n} 镜"
    hint=f"首帧 {frames}/{n}，视频 {progress}"
    if stale:
        hint+="。第 "+"、".join(map(str,stale[:12]))+(" 等" if len(stale)>12 else "")+" 镜需更新，完成后请重新合成"
    if errors:
        board=("error",f"{errors} 镜失败",hint+"，请检查失败镜头")
    elif stale or review:
        board=("warn",f"{len(stale)} 镜待更新" if stale else f"{review} 镜待复核",hint)
    else:
        board=("idle" if missing else "done",progress,hint)
    if missing:
        detail=f"缺 {missing} 镜" if clips else "待生成视频"
        export=("warn" if stale else "idle","待重新合成" if stale else detail,
                "视频 "+progress+"，可先导出已有后期素材")
    elif exported:
        export=("done","已合成","查看成片与导出历史")
    else:
        export=("idle","可导出","全部镜头已生成，可预览和导出")
    target=1 if art[0]!="done" else 2 if missing or errors or review else 3
    result=[("done",f"{n}镜 · {sum(s['length'] for s in shots)/FPS:.1f}秒","查看原片或调整翻拍方式"),art,board,export]
    if result[target][0]=="idle":
        result[target]=("next",*result[target][1:])
    return result,target

class FlowBar(QWidget):
    def __init__(self,go,titles=TITLES):
        super().__init__()
        self.go=go
        self.titles=titles
        self.items=[]
        line=QHBoxLayout(self)
        line.setContentsMargins(0,0,0,0)
        line.setSpacing(6)
        for i,title in enumerate(titles):
            b=button("",lambda i=i:self.go(i))
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Fixed)
            box=QHBoxLayout(b)
            box.setContentsMargins(9,0,9,0)
            box.setSpacing(6)
            b.mark,b.title,b.detail=QLabel(),QLabel(f"0{i+1}  {title}"),QLabel()
            b.detail.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
            b.detail.setAlignment(Qt.AlignRight|Qt.AlignVCenter)
            for w in (b.mark,b.title,b.detail):
                w.setAttribute(Qt.WA_TransparentForMouseEvents)
                box.addWidget(w,1 if w==b.detail else 0)
            self.items.append(b)
            line.addWidget(b,1)

    def setCurrentIndex(self,i):
        self.go(i)

    def paint_steps(self,current,states,target):
        for i,(b,(state,detail,tip)) in enumerate(zip(self.items,states)):
            selected=current==i
            recommended=target==i and not selected and state not in ("done","busy")
            b.setChecked(selected)
            signature=state,detail,tip,selected,recommended
            if getattr(b,"signature",None)==signature:
                continue
            b.signature=signature
            b.setAccessibleName(f"{self.titles[i]}  {detail}")
            b.setToolTip(("建议下一步 · " if recommended else "")+tip)
            glyph,color=MARKS[state]
            b.mark.setText(glyph)
            b.detail.setText(detail)
            bg,border=("#423569","#ac93ff") if selected else ("#262337","#9474ed") if recommended else (
                ("#1a1f2a","#2b3140") if state=="locked" else ("#222836","#343c4c"))
            b.setStyleSheet(f"QPushButton{{background:{bg};border:1px solid {border};padding:0;min-height:34px}}"
                            "QPushButton:hover,QPushButton:focus{border-color:#c3afff} QLabel{background:transparent}")
            b.mark.setStyleSheet(f'font:11pt "Segoe MDL2 Assets";color:{color}')
            b.title.setStyleSheet("color:#929eb4" if state=="locked" else "font-weight:bold" if selected else "color:#e6e8ed")
            b.detail.setStyleSheet(f"font-size:9pt;color:{color}")

class Guidance(QFrame):
    def __init__(self):
        super().__init__()
        self.setObjectName("flowHelp")
        self.setStyleSheet("QFrame#flowHelp{background:#232537;border:1px solid #423c61;border-radius:7px}"
                           "QLabel{background:transparent;color:#d4d8ed;font-size:9pt} QPushButton{padding:2px 8px}")
        line=QHBoxLayout(self)
        line.setContentsMargins(12,4,5,4)
        self.message=QLabel()
        self.message.setWordWrap(True)
        self.message.setTextFormat(Qt.PlainText)
        line.addWidget(self.message,1)
        self.primary=button("",lambda:self.first(),True)
        self.secondary=button("",lambda:self.second())
        self.close_btn=button("×",self.hide)
        self.close_btn.setAccessibleName("收起提示")
        for b in (self.primary,self.secondary,self.close_btn):
            line.addWidget(b)
        self.hide()

    def show_hint(self,message,primary="",first=None,secondary="",second=None):
        self.message.setText(message)
        self.first,self.second=first,second
        for b,text in ((self.primary,primary),(self.secondary,secondary)):
            b.setText(text)
            b.setVisible(bool(text))
        self.show()

def check_step(parent,title,message,forward,back):
    dialog=QMessageBox(QMessageBox.Question,title,message,parent=parent)
    accept=dialog.addButton(forward,QMessageBox.AcceptRole)
    cancel=dialog.addButton(back,QMessageBox.RejectRole)
    dialog.setDefaultButton(cancel)
    dialog.exec()
    return dialog.clickedButton()==accept
