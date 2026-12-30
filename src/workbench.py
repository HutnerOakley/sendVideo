"""Four-step remake workspace."""
import json
import os
import shutil
import time
import tempfile
from copy import deepcopy
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np
from PySide6.QtCore import Qt,QTimer,QSize
from PySide6.QtGui import QIcon,QPixmap,QPainter,QColor,QPolygon,QLinearGradient
from PySide6.QtCore import QPoint
from PySide6.QtWidgets import (QWidget,QVBoxLayout,QHBoxLayout,QFormLayout,QMainWindow,QStackedWidget,
    QLineEdit,QPushButton,QListWidget,QListWidgetItem,QListView,QSizePolicy,QProgressBar,QFileDialog,QMessageBox,
    QMenu,QLabel,QInputDialog,QStyle)
from widgets import button,combo,label,row,Job
from panels import Editors,Form,checked,get_checked,confirm,check,area,scroll,number
from media import read_img,save_json,scan,STYLES,FPS
from remake import (KINDS,MODES,load,upgrade,title,inside,uid,remember,invalidate,timeline,
                    affected,variant,sync_links,pinned)
from production import Run,STAGES,charges,slots
from routing import load_settings,selection,services,validate,address
from delivery_ui import DeliveryDesk,LOCAL_JOBS,movies
from finishing import available,timeline_id
from original import EXT
from source_preview import SourcePreview
from asset_ui import AssetDesk
from board_ui import Board
from flow_ui import FlowBar,Guidance,LOCKED,steps

GUIDES={
    "仅换画风":("补充画风要求",["线条清晰，色彩柔和，保留人物服装和原片构图。","保留原有动作与场景，统一使用暖色光影。"]),
    "角色翻拍":("人物改编要求",["男主改为白发剑客，女主穿青衣，保留原有场景与道具。","主角换成短发青年，深蓝外套，跨镜保持造型一致。"]),
    "全面翻拍":("全片改编要求",["将全片改成古代水乡，保留原剧情和对白。","故事发生在未来都市，人物与道具统一采用复古科技风。"]),
    "自由翻拍":("自定义翻拍要求",["只调整勾选的元素，保留原片构图和人物动作。","选中的元素改为古风设定，未选部分沿用原片。"])
}

def thumbnail(i):
    palette=[("#669de1","#ffe6ad","#274674"),("#eee8ca","#afcac4","#395759"),("#eb95bb","#ffe1c7","#56446e"),
             ("#457e87","#eedca4","#103c4c"),("#ee4542","#ffd259","#22345a"),("#b76843","#fdda96","#653733"),
             ("#918f8c","#eeebe1","#414044"),("#1f9386","#f9df90","#a14150"),("#264666","#de895e","#182e41")]
    sky,light,ink=map(QColor,palette[i%9])
    canvas=QPixmap(188,98)
    q=QPainter(canvas)
    q.setRenderHint(QPainter.Antialiasing)
    grad=QLinearGradient(0,0,0,93)
    grad.setColorAt(0,sky)
    grad.setColorAt(1,light)
    q.fillRect(canvas.rect(),grad)
    q.setPen(Qt.NoPen)
    q.setBrush(QColor("#fff3cc"))
    q.drawEllipse(106,15,33,33)
    for j in range(3):
        c=QColor(ink)
        c.setAlpha(100+j*75)
        q.setBrush(c)
        q.drawPolygon(QPolygon([QPoint(0,98),*[QPoint(x,int(52+j*16+16*np.sin(x/23+j*2)+5*np.sin(x/6))) for x in range(0,202,10)],QPoint(188,98)]))
    q.setBrush(ink)
    for x,y in [(40,46),(31,64),(157,53),(171,72)]:
        for n in range(3):
            q.drawPolygon(QPolygon([QPoint(x,y+n*9),QPoint(x-8-n*3,y+18+n*9),QPoint(x+8+n*3,y+18+n*9)]))
    q.setBrush(ink)
    if i in (2,8):
        for n in range(12):
            y=42+(n*43%28)
            q.fillRect(n*17,y,16,98-y,ink)
            for k in range(3):
                q.fillRect(n*17+3+k*4,y+6,2,4,light)
    elif i in (1,3):
        for y,w in [(66,26),(52,20),(40,13)]:
            q.fillRect(72-w//2,y,w,18,ink)
            q.drawPolygon(QPolygon([QPoint(72-w,y+3),QPoint(72,y-10),QPoint(72+w,y+3)]))
        q.fillRect(71,20,2,20,ink)
    elif i==4:
        q.setBrush(QColor(255,230,99,135))
        for x in range(0,188,7):
            for y in range(0,98,7):
                q.drawEllipse(x,y,3,3)
    elif i==6:
        q.setPen(QColor(40,40,40,65))
        for x in range(0,225,4):
            q.drawLine(x,45,x-38,98)
    elif i==7:
        for x in range(0,188,15):
            for y in range(0,98,15):
                q.setBrush(QColor.fromHsv((x*3+y)%360,200,220,165))
                q.drawPolygon(QPolygon([QPoint(x,y),QPoint(x+15,y),QPoint(x+15,y+15)]))
    q.end()
    return QIcon(canvas)

def menu(name,items):
    b=QPushButton(name)
    m=QMenu(b)
    for t,fn in items.items():
        m.addAction(t,lambda checked=False,f=fn:f())
    b.setMenu(m)
    return b

def cards():
    w=QListWidget()
    w.setViewMode(QListView.IconMode)
    w.setResizeMode(QListView.Adjust)
    w.setMovement(QListView.Static)
    w.setSpacing(6)
    w.setWordWrap(True)
    return w

def filetag():
    return datetime.now().strftime("%Y%m%d_%H%M%S_")+uid()[:4]

class Workbench(DeliveryDesk,Board,AssetDesk,Editors,QMainWindow):
    def __init__(self,root,choice):
        super().__init__()
        self.root=root
        self.resize(min(1350,self.screen().availableGeometry().width()-34),min(880,self.screen().availableGeometry().height()-58))
        self.setWindowTitle("映绘  ·  SendVideo   |   漫剧工作台  V1.3")
        self.setAcceptDrops(True)
        self.p=self.folder=self.original=self.worker=self.output=self.retry=None
        self.keys={}
        self.current=0
        self.loading=self.connection_issue=False
        self.config_file=root/"settings.json"
        self.options_file=root/"settings.remake.json"
        self.cfg=load_settings(json.loads(self.config_file.read_text("utf8")) if self.config_file.exists() else {})
        self.opts=json.loads(self.options_file.read_text("utf8")) if self.options_file.exists() else {}
        self.timer=QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.save_timer=QTimer(self)
        self.save_timer.setSingleShot(True)
        self.save_timer.timeout.connect(self.save)
        self.pages_stack=QStackedWidget()
        self.setCentralWidget(self.pages_stack)
        shell=QWidget()
        self.pages_stack.addWidget(shell)
        main=QVBoxLayout(shell)
        main.setContentsMargins(16,10,16,10)
        self.header=QWidget()
        top=QHBoxLayout(self.header)
        top.setContentsMargins(0,0,0,0)
        self.novel_btn=button("AI 原创",self.show_original)
        self.settings_btn=button("引擎设置",self.settings)
        self.import_btn=button("导入视频",self.choose)
        self.open_btn=button("打开项目",self.open_project)
        self.utilities=menu("更多",{"AI 提示词模板管理":self.templates,"任务与费用":self.costs,"多项目队列":self.queue,
            "模型能力与单价":self.pricing,"画风模板":self.custom_style,"参考图文字修复":self.mask_safe,"缓存管理":self.cache_info,"项目目录":self.directory,
            "使用说明":lambda:os.startfile(root/"使用说明.txt")})
        badge=QLabel("  AI 翻拍  ")
        badge.setStyleSheet("background:#4e3987;border:1px solid #8664e5;border-radius:7px;padding:8px;color:white;font-weight:bold")
        for w in (label("映绘  /  SendVideo","brand"),badge,self.novel_btn,None,self.open_btn,self.import_btn,self.settings_btn,self.utilities):
            top.addWidget(w) if w else top.addStretch()
        main.addWidget(self.header)
        self.nav=FlowBar(self.page)
        self.guide=Guidance()
        self.failed_step=None
        main.addWidget(self.nav)
        main.addWidget(self.guide)
        self.pages=QStackedWidget()
        main.addWidget(self.pages,1)
        self.home(choice)
        self.library_page()
        self.board()
        self.delivery_page()
        self.bar=QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setValue(0)
        self.status=label("先选画风或直接导入视频。对白仅供后台理解，成片不添加字幕。")
        self.status.setMinimumHeight(24)
        self.status.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
        self.stop=button("暂停任务",self.interrupt)
        self.resume=button("继续任务",self.repeat)
        main.addWidget(self.bar)
        main.addLayout(row(self.status,self.resume,self.stop))
        self.refresh()
        self.home_state()

    def home(self,choice):
        page=QWidget()
        layout=QVBoxLayout(page)
        layout.setContentsMargins(8,4,8,4)
        layout.setSpacing(6)
        self.scroll=scroll(page)
        self.deck=QStackedWidget()
        self.deck.setMinimumHeight(224)
        layout.addWidget(self.deck,2)
        self.drop=button("",self.choose)
        self.drop.setObjectName("drop")
        self.drop.setAccessibleName("选择或拖入原视频")
        self.drop.setCursor(Qt.PointingHandCursor)
        self.drop.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Expanding)
        empty=QVBoxLayout(self.drop)
        empty.addStretch()
        for text,css in [("＋","color:#bba8ff;font-size:28pt"),("点击选择视频，或将原片拖到这里","font-weight:bold;font-size:13pt"),
                        ("MP4   ·   MOV   ·   MKV   ·   AVI   ·   WebM   ·   M4V","color:#a2a3bb;font-size:9pt")]:
            item=QLabel(text)
            item.setAttribute(Qt.WA_TransparentForMouseEvents)
            item.setStyleSheet(css+";background:transparent")
            empty.addWidget(item,0,Qt.AlignCenter)
        empty.addStretch()
        self.deck.addWidget(self.drop)
        self.preview=SourcePreview(self.choose,self.remove_video)
        self.deck.addWidget(self.preview)
        self.busy=QWidget()
        self.busy.setStyleSheet("background:#1c2232;border-radius:10px")
        loading=QVBoxLayout(self.busy)
        loading.addStretch()
        self.phase=QLabel()
        self.phase.setStyleSheet("color:#a0c9ff;font-size:13pt;font-weight:bold")
        loading.addWidget(self.phase,0,Qt.AlignCenter)
        self.import_bar=QProgressBar()
        self.import_bar.setTextVisible(False)
        self.import_bar.setFixedWidth(328)
        self.import_bar.setStyleSheet("QProgressBar{background:#353d58} QProgressBar::chunk{background:#86baff}")
        loading.addWidget(self.import_bar,0,Qt.AlignCenter)
        self.phases=QLabel()
        loading.addWidget(self.phases,0,Qt.AlignCenter)
        loading.addStretch()
        self.deck.addWidget(self.busy)
        self.animation=QTimer(self)
        self.animation.setInterval(300)
        self.animation.timeout.connect(lambda:self.import_btn.setText("导入中"+"·"*(1+int(time.monotonic()*3)%3)))
        self.problem=QWidget()
        self.problem.setObjectName("failure")
        self.problem.setStyleSheet("QWidget#failure{background:#291e28;border:1px solid #814050;border-radius:10px} QLabel{background:transparent}")
        error=QVBoxLayout(self.problem)
        error.addStretch()
        self.failure=QLabel()
        self.failure.setTextFormat(Qt.PlainText)
        self.failure.setStyleSheet("color:#ffadba;font-size:12pt;font-weight:bold")
        self.failure.setAlignment(Qt.AlignCenter)
        self.failure.setWordWrap(True)
        error.addWidget(self.failure)
        self.dismiss=button("返回",self.home_state)
        self.retry_import=button("重新尝试",lambda:self.import_file(*self.last_import))
        error.addLayout(row(None,self.dismiss,self.retry_import,button("重新选择",self.choose,True),None))
        error.addStretch()
        self.deck.addWidget(self.problem)
        self.drag_hint=QLabel("↓    松开鼠标即可导入视频")
        self.drag_hint.setAlignment(Qt.AlignCenter)
        self.drag_hint.setStyleSheet("background:#392f61;border:2px dashed #c7afff;border-radius:12px;color:white;font-weight:bold;font-size:14pt")
        self.deck.addWidget(self.drag_hint)
        self.before_drag=None
        self.demo=button("体验示例",lambda:self.import_file(self.root/"examples/测试片.mp4"))
        self.recent=combo(["最近项目"])
        self.recent.setMinimumContentsLength(16)
        self.recent.setSizeAdjustPolicy(self.recent.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.recent.activated.connect(lambda i:self.open_folder(Path(self.recent.itemData(i))) if i else None)
        self.route=label("")
        self.route.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Preferred)
        self.route.setWordWrap(False)
        self.privacy=label("本地导入切镜  ·  云端按需上传，可能收费")
        self.privacy.setWordWrap(False)
        self.privacy.setToolTip("导入、切镜和语音识别在本机完成。云端解析或生成会发送所需文字与图片，动作跟随还会发送视频片段。")
        layout.addLayout(row(self.route,self.privacy,self.demo,self.recent))
        self.mode=choice({k:k for k in MODES})
        self.mode.setCurrentIndex(2)
        layout.addLayout(row(QLabel("翻拍方式  "),self.mode))
        self.custom=QWidget()
        options=QHBoxLayout(self.custom)
        self.kinds={k:check("重设计"+k,True) for k in KINDS}
        for w in self.kinds.values():
            options.addWidget(w)
        self.custom.hide()
        layout.addWidget(self.custom)
        self.style_heading=label("画风   /   配色示意","heading")
        layout.addWidget(self.style_heading)
        self.style=cards()
        self.style.setIconSize(QSize(96,48))
        self.style.setGridSize(QSize(126,81))
        self.style.setFixedHeight(107)
        self.style.setFlow(QListView.LeftToRight)
        self.style.setWrapping(False)
        for i,k in enumerate(STYLES):
            item=QListWidgetItem(thumbnail(i),k,self.style)
            item.setToolTip(STYLES[k])
        for i,name in enumerate(self.opts.get("styles",{})):
            item=QListWidgetItem(thumbnail(i+3),name,self.style)
            item.setToolTip(self.opts["styles"][name])
        self.style.setCurrentRow(0)
        layout.addWidget(self.style)
        self.ratio=combo(["跟随原片","9:16","16:9"])
        self.quality=combo(["720P","1080P"])
        self.policy=combo(["重要资产","全部资产"])
        self.crop=check("居中裁切")
        layout.addLayout(row(QLabel("画幅"),self.ratio,self.quality,self.crop,None,QLabel("绘制定稿"),self.policy))
        self.extra=QLineEdit()
        self.requirement=QLabel()
        self.extra.setMinimumWidth(94)
        self.optimize=button("AI 优化",self.improve)
        self.example_btn=button("参考示例",self.examples)
        self.reset_guide=button("清空",lambda:self.set_requirement(""))
        self.extra.textChanged.connect(lambda text:self.optimize.setEnabled(bool(text.strip())))
        layout.addLayout(row(self.requirement,self.extra,self.example_btn,self.optimize,self.reset_guide))
        self.main_action=button("一键翻拍",lambda:self.begin("all"),True)
        self.step_btn=button("分步制作",self.next_step)
        self.trial=button("一键试拍",lambda:self.begin("trial"))
        panel=QWidget()
        col=QVBoxLayout(panel)
        col.setContentsMargins(0,0,0,0)
        col.addWidget(self.scroll)
        col.addLayout(row(button("离线滤镜",self.offline),None,self.trial,self.step_btn,self.main_action))
        self.pages.addWidget(panel)
        for w in (self.ratio,self.quality,self.mode,self.policy):
            w.currentIndexChanged.connect(self.options_changed)
        self.style.currentRowChanged.connect(self.options_changed)
        for w in [self.crop,*self.kinds.values()]:
            w.toggled.connect(self.options_changed)
        self.extra.editingFinished.connect(self.options_changed)

    def resizeEvent(self,e):
        super().resizeEvent(e)
        if hasattr(self,"style_heading"):
            self.style_heading.setVisible(self.height()>=736)
        if hasattr(self,"left_art") and hasattr(self,"right"):
            self.adapt_art()
        if hasattr(self,"side_shots"):
            self.adapt_board()

        if hasattr(self,"delivery_mode"):
            self.adapt_delivery()

    def analysis_action(self):
        roles=slots(self.cfg,"analyze",self.p,[])
        try:
            validate(self.cfg,roles)
            providers={selection(self.cfg,k)[0] for k in roles}
            if all(self.keys.get(k) for k in providers & {"cloud","ark"}):
                return ("开始 AI 解析",lambda:self.begin("analyze"))
        except ValueError:
            pass
        return ("配置 AI 引擎",lambda:self.settings())

    def show_materials(self):
        if self.delivery_panel.isHidden():
            self.toggle_settings()
        self.delivery_panel.ensureWidgetVisible(self.outputs["script"])
        self.outputs["script"].setFocus()
        self.status.setText("选择已有的后期素材，取消勾选缺失的视频项目，再点击「一键导出」。")

    def page_hint(self):
        self.guide.hide()
        if not self.p or self.worker:
            return
        i=self.pages.currentIndex()
        shots=self.p["shots"]
        n=len(shots)
        count=self.clip_count
        if i==2 and not count and self.next_index==0:
            self.guide.show_hint(f"原片已切分为 {n} 镜，可直接查看。解析后可生成分镜提示词。",
                *self.analysis_action(),"确认素材",lambda:self.page(1))
        elif i==3 and count<n:
            self.guide.show_hint(f"视频 {count}/{n} 镜，"+("暂无可合成视频。" if not count else "可以先导出已完成的镜头。"),
                "前往分镜制作",lambda:self.page(2),"查看后期素材",self.show_materials)

    def page(self,index):
        current=self.pages.currentIndex()
        self.nav.items[index].setChecked(index==current)
        if self.worker:
            self.guide.show_hint(f"正在{self.stage}，任务结束后可切换页面。也可使用下方「{self.stop.text()}」。")
            return
        if index and not self.p:
            self.guide.show_hint(LOCKED[index],"导入视频",lambda:self.choose(),"打开项目",lambda:self.open_project())
            return
        if current==1 and index!=1 and self.drafts and not self.loading:
            self.ready(self.p["assets"])
            self.guide.show_hint("素材还有未保存的修改，请先保存或撤销，再切换工作台。")
            return
        if current!=index:
            if current==3:
                self.leave_delivery()
            self.stop_play()
            self.preview.media.pause()
            self.pages.setCurrentIndex(index)
            if self.p:
                self.p["last_step"]=index
                self.save_timer.start(350)
        self.next_action()
        self.page_hint()
        if self.p and not self.loading:
            if index==1:
                self.assets_changed()
            elif index==2:
                self.selected(self.current)
            elif index==3:
                self.overview_refresh()

    def refresh(self):
        self.loading=True
        self.next_action()
        self.stop_play()
        self.route.setText("    ".join(t+" · "+services(self.cfg)[selection(self.cfg,k)[0]] for t,k in [("解析","vision"),("图片","image"),("视频","video")]))
        self.stop.setVisible(bool(self.worker))
        self.resume.setVisible(bool(self.retry and not self.worker))
        self.recent.clear()
        self.recent.addItem("最近项目")
        for f in sorted((self.root/"projects").glob("*/project.json"),key=lambda v:v.stat().st_mtime,reverse=True)[:15]:
            self.recent.addItem(f.parent.name,str(f.parent))
        self.page_hint()
        if self.p:
            p=self.p
            matches=self.style.findItems(p["style"],Qt.MatchExactly)
            if not matches:
                item=QListWidgetItem(thumbnail(0),p["style"],self.style)
                matches=[item]
            self.style.setCurrentItem(matches[0])
            for k in ("mode","ratio","policy","quality"):
                getattr(self,k).setCurrentText(p[k])
            self.crop.setChecked(p["crop"])
            self.extra.setText(p["extra"])
            for k,w in self.kinds.items():
                w.setChecked(k in p["redesign"])
            self.custom.setVisible(p["mode"]=="自由翻拍")
            self.current=min(self.current,len(p["shots"])-1)
            self.populate_shots()
        self.loading=False
        if self.p:
            self.selected(self.current)
            self.assets_changed()
            self.overview_refresh()

    def preset(self):
        mode=self.mode.currentText()
        kinds=[k for k,w in self.kinds.items() if w.isChecked()] if mode=="自由翻拍" else MODES[mode]
        return dict(mode=mode,redesign=kinds,style=self.style.currentItem().text(),custom_style=self.opts.get("styles",{}).get(self.style.currentItem().text(),""),ratio=self.ratio.currentText(),
                    quality=self.quality.currentText(),policy=self.policy.currentText(),extra=self.extra.text().strip(),crop=self.crop.isChecked())

    def options_changed(self,*args):
        if self.loading or self.worker:
            return
        self.update_requirement()
        self.custom.setVisible(self.mode.currentText()=="自由翻拍")
        if not self.p:
            return
        options=self.preset()
        if options["ratio"]=="跟随原片":
            options["ratio"]=self.p["native"]
        changes={k for k,v in options.items() if self.p[k]!=v}
        if not changes:
            return
        if "extra" in changes and (any(not a["locked"] and a["file"] for a in self.p["assets"].values()) or
                any(not s["locked"] and (s.get("clip") or s.get("frame")) for s in self.p["shots"])):
            if not confirm(self,"修改全片要求后，未锁定的定稿与分镜将需要重新生成。历史结果可以恢复，是否应用？"):
                self.extra.setText(self.p["extra"])
                options["extra"]=self.p["extra"]
                changes.remove("extra")
                if not changes:
                    return
        self.p.update(options)
        if changes-{"quality","ratio","crop"}:
            self.p["art_queue"]=[]
            for a in self.p["assets"].values():
                if not a["locked"]:
                    remember(a)
                    a.update(file="",face="",views=[],confirmed=False,candidates=[],view_names={},error="")
        for s in self.p["shots"]:
            if not s["locked"]:
                invalidate(s,changes!={"quality"},bool(changes-{"quality","ratio","crop"}))
        self.changed()

    def arrange(self,op):
        if op in ("删除","合并") and not confirm(self,f"确定{op}当前镜头？原声将按新顺序重新排列。"):
            return
        n=None
        if op=="拆分":
            n,ok=QInputDialog.getInt(self,"在指定帧拆分","第一段帧数（24 帧 / 秒）",max(1,round(self.position_frame*self.shot()["length"]/(self.playhead.maximum()+1)) or self.shot()["length"]//2),1,max(1,self.shot()["length"]-1))
            if not ok:
                return
        self.current=timeline(self.p,self.current,op,n)
        if op in ("拆分","合并"):
            from remake import source_pos
            from media import put_img
            cap=cv2.VideoCapture(str(self.folder/"source.mp4"))
            try:
                for i in ([self.current-1,self.current] if op=="拆分" else [self.current]):
                    item=self.p["shots"][i]
                    if item.get("reference"):
                        continue
                    cap.set(cv2.CAP_PROP_POS_FRAMES,source_pos(item,sum(b-a for a,b in item["ranges"])//2))
                    ok,img=cap.read()
                    if ok:
                        item["reference"]=uid()+".jpg"
                        put_img(self.folder/item["reference"],img)
            finally:
                cap.release()
        self.changed()

    def batch_note(self):
        t,ok=QInputDialog.getMultiLineText(self,"修改所选镜头","统一拍摄要求")
        if ok:
            for i in self.selected_rows():
                s=self.p["shots"][i]
                if not s["locked"]:
                    invalidate(s)
                    s["note"]=t
            self.changed()

    def plan(self):
        value,ok=QInputDialog.getMultiLineText(self,"AI 修改","描述对象与镜号范围，确认方案后才会修改")
        if ok and value.strip():
            self.execute("plan",self.group(),request=value)

    def review(self,plan):
        indices=sorted({int(i)-1 for i in plan["shots"] if int(i)-1 in self.group()})
        k=plan.get("asset")
        change=str(plan["change"])
        if not indices or not change.strip():
            raise ValueError("未识别到修改范围")
        if k and k not in self.p["assets"]:
            raise ValueError("未找到指定资产，请选择已有资产")
        name=title(self.p["assets"][k]) if k else "镜头指令"
        if not confirm(self,f"对象  {name}\n镜号  {[i+1 for i in indices]}\n{change}\n只保存变更，不提交生成。应用吗？"):
            return
        if k:
            new=variant(self.p["assets"][k],"改编 "+uid()[:4])
            new["replace"]=change
            self.apply_asset(k,new,2,indices=indices)
        else:
            for i in indices:
                s=self.p["shots"][i]
                if not s["locked"] and not s["frozen"]:
                    if plan.get("motion_only"):
                        if pinned(s,"video"):
                            continue
                        invalidate(s,False,False)
                        s["video"]=(s["video"] or s["action"])+"。"+change
                        s["manual_video"]=True
                    else:
                        invalidate(s)
                        s["note"]=change
            self.changed()


    def next_step(self):
        if self.next_index:
            self.page(self.next_index)
        else:
            self.begin("analyze")

    def next_action(self):
        if self.worker:
            return
        self.clip_count=0
        exported=False
        if self.p:
            self.clip_count=sum(available(self.folder,s) for s in self.p["shots"])
            if self.clip_count==len(self.p["shots"]) and self.p.get("exports"):
                current=timeline_id(self.folder,self.p)
                exported=any(r["kind"] in ("正式成片","一键翻拍","高清合成") and r["timeline"]==current
                             and movies(self.record_dir(r)) for r in reversed(self.p["exports"]))
        self.states,target=steps(self.p,self.clip_count,exported)
        if self.failed_step is not None:
            self.states[self.failed_step]=("error","任务失败","请检查下方错误信息，处理后重试")
        self.nav.paint_steps(self.pages.currentIndex(),self.states,target)
        self.next_index=target
        if self.p and (self.p.get("pending_script") or any(not s.get("analyzed") and not s["locked"] for s in self.p["shots"])):
            self.next_index=0
        self.step_btn.setText(["分步制作","确认素材","继续分镜","成片导出"][self.next_index])
        self.main_action.setObjectName("primary" if self.p and not self.next_index else "")
        self.step_btn.setObjectName("primary" if self.next_index else "")
        self.step_btn.setStyleSheet("QPushButton:enabled{border:1px solid #9277da;color:#cbbcff} QPushButton:hover{background:#463c62}" if self.p and not self.next_index else "")
        for b in (self.main_action,self.step_btn):
            b.style().unpolish(b)
            b.style().polish(b)

    def home_state(self):
        self.deck.setCurrentWidget(self.preview if self.p else self.drop)
        self.import_btn.setText("更换视频" if self.p else "＋  导入视频")
        self.import_btn.setStyleSheet("""
        QPushButton{background:#302949;border:1px solid #9674fa;color:#ddcfff;font-weight:bold}
        QPushButton:hover{background:#534080} QPushButton:pressed{background:#403268}
        """ if self.p else """
        QPushButton{background:#7851dd;border:1px solid #a089ff;color:white;font-weight:bold;padding:7px 14px}
        QPushButton:hover{background:#9166f7} QPushButton:pressed{background:#5b37bc}
        """)
        self.import_btn.setCursor(Qt.PointingHandCursor)
        self.next_action()
        self.demo.setVisible(not self.p)
        self.update_requirement()

    def remove_video(self):
        if self.worker or not self.p or QMessageBox.question(self,"移除视频","关闭当前视频并返回导入页？原片和已保存的项目均会保留。",
                QMessageBox.Yes|QMessageBox.No,QMessageBox.No)!=QMessageBox.Yes:
            return
        self.save()
        self.stop_play()
        self.preview.clear()
        self.player.clear()
        self.failed_step=None
        self.p=self.folder=self.output=self.retry=None
        self.reset_art()
        self.current=0
        self.extra.clear()
        self.list.clear()
        self.assets.clear()
        self.bar.setValue(0)
        self.home_state()
        self.refresh()
        self.status.setText("已关闭视频，可通过最近项目继续制作。")

    def update_requirement(self):
        title,examples=GUIDES[self.mode.currentText()]
        self.requirement.setText(title+"（选填）")
        self.extra.setPlaceholderText(examples[0])
        self.extra.setToolTip("要求用于整部影片。修改后未锁定的定稿和分镜需要更新，历史结果可恢复。")
        self.optimize.setEnabled(bool(self.extra.text().strip()))

    def set_requirement(self,value):
        self.extra.setText(value)
        self.options_changed()

    def examples(self):
        options=GUIDES[self.mode.currentText()][1]
        chosen,ok=QInputDialog.getItem(self,"参考示例","选择后填入，可继续编辑",options,0,False)
        if ok:
            self.set_requirement(chosen)

    def improve(self):
        text=self.extra.text().strip()
        if not text or self.worker:
            return
        p=self.p or dict(shots=[],budget=self.opts.get("budget",0),ledger=[],**self.preset())
        try:
            info=self.preflight(p,"improve",[])
        except ValueError as exc:
            QMessageBox.warning(self,"请检查引擎",str(exc))
            self.settings()
            return
        if not confirm(self,"优化全片要求。只发送当前要求、翻拍方式和画风文字，不上传视频。云端调用可能计费。\n"+info):
            return
        def work(report):
            report("正在优化改编要求",10)
            with tempfile.TemporaryDirectory(dir=self.root) as tmp:
                run=Run(self.folder or Path(tmp),p,self.cfg,self.keys,self.opts,report)
                data=run.chat("全片要求优化",dict(要求=text,方式=p["mode"],画风=p["style"],重设计=p["redesign"]),'{"suggestion":"优化后的中文要求"}')
                suggestion=data.get("suggestion")
                if not isinstance(suggestion,str) or not suggestion.strip():
                    raise ValueError("模型没有返回有效建议，原要求已保留")
                return suggestion.strip()
        def finish(value):
            suggestion,ok=QInputDialog.getMultiLineText(self,"确认 AI 优化建议","原要求  "+text[:90]+"\n可编辑建议，点击确定后应用到全片",value)
            if ok and suggestion.strip():
                self.set_requirement(" ".join(suggestion.splitlines()).strip())
        self.start(work,finish,"AI 优化")

    def choose(self):
        self.preview.media.pause()
        file,_=QFileDialog.getOpenFileName(self,"导入视频","","视频 (*.mp4 *.mov *.mkv *.avi *.webm *.m4v)")
        if file:
            self.import_file(file)

    def dragEnterEvent(self,e):
        if not self.worker and e.mimeData().hasUrls() and e.mimeData().urls()[0].isLocalFile():
            if self.before_drag is None:
                self.before_drag=self.deck.currentWidget()
            self.drop.setProperty("drag",True)
            self.deck.setCurrentWidget(self.drag_hint)
            e.acceptProposedAction()

    def dragLeaveEvent(self,e):
        self.drop.setProperty("drag",False)
        if self.before_drag is not None:
            self.deck.setCurrentWidget(self.before_drag)
            self.before_drag=None

    def dropEvent(self,e):
        self.dragLeaveEvent(e)
        if not self.worker and e.mimeData().urls():
            e.acceptProposedAction()
            self.import_file(e.mimeData().urls()[0].toLocalFile())

    def import_error(self,message):
        self.home_state()
        self.failure.setText("导入失败   ·   "+message.splitlines()[0][:78])
        self.failure.setToolTip(message[:1200])
        self.dismiss.setText("返回原视频" if self.p else "返回")
        self.deck.setCurrentWidget(self.problem)
        self.status.setText("无法导入，"+("原项目已保留。" if self.p else "请重新尝试或更换文件。"))

    def import_file(self,file,after=None):
        if self.worker:
            return
        file=Path(file)
        if file.suffix.lower() in EXT:
            self.show_original()
            self.original.import_file(file)
            return
        self.nav.setCurrentIndex(0)
        self.scroll.verticalScrollBar().setValue(0)
        self.last_import=(file,after)
        self.preview.media.pause()
        if file.suffix.lower() not in (".mp4",".mov",".avi",".webm",".m4v",".mkv") or not file.is_file():
            self.import_error("请选择支持的本地视频文件")
            return
        if self.p and not confirm(self,"即将另建翻拍项目。当前项目会保存，可从最近项目重新打开。继续导入吗？"):
            self.home_state()
            return
        dest=self.root/"projects"/filetag()
        opts=self.preset()
        def imported(p):
            self.load(dest,p)
            if after:
                self.begin(after)
        def work(report):
            dest.parent.mkdir(parents=True,exist_ok=True)
            with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
                stage=Path(tmp)/"import"
                p=scan(file,stage,report,opts)
                p["schema"]=0
                p["budget"]=self.opts.get("budget",0)
                report("保存分镜索引",99)
                stage.rename(dest)
                return p
        self.deck.setCurrentWidget(self.busy)
        self.animation.start()
        self.import_btn.setText("导入中…")
        self.stop.setText("取消导入")
        self.start(work,imported,"导入视频")
        self.progress("读取视频信息",1)

    def open_project(self):
        path,_=QFileDialog.getOpenFileName(self,"打开项目",str(self.root/"projects"),"项目 (project.json)")
        if path:
            self.open_folder(Path(path).parent)

    def open_folder(self,folder):
        self.save()
        p=json.loads((folder/"project.json").read_text("utf-8-sig"))
        if p.get("type")=="novel_original":
            self.show_original(folder)
            return
        if not (folder/"source.mp4").is_file():
            raise ValueError("项目缺少源画面")
        if not Path(p["original"]).is_file():
            path,_=QFileDialog.getOpenFileName(self,"重新关联原视频，取消可继续制作无声画面")
            if path:
                p["original"]=path
        self.load(folder,p,restore=True)

    def load(self,folder,p,restore=False):
        self.save()
        p=upgrade(folder,p)
        if not p.get("native"):
            cap=cv2.VideoCapture(str(folder/"source.mp4"))
            p["native"]="16:9" if cap.get(cv2.CAP_PROP_FRAME_WIDTH)>=cap.get(cv2.CAP_PROP_FRAME_HEIGHT) else "9:16"
            cap.release()
        if p["ratio"]=="跟随原片":
            p["ratio"]=p["native"]
        self.loading=True
        self.reset_art()
        self.variants.setCurrentIndex(0)
        self.confirmed_only.setChecked(True)
        self.checked_ids.clear()
        self.thumb_cache.clear()
        self.range_box.setCurrentIndex(0)
        self.find_shot.clear()
        self.shot_filter.setCurrentIndex(0)
        self.view.setCurrentIndex(0)
        self.text_tabs.setCurrentIndex(0)
        self.failed_step=None
        self.pages.setCurrentIndex(0)
        self.folder,self.p,self.current,self.retry=folder,p,0,None
        self.loading=False
        self.output=inside(folder,p["output"]) if p["output"] else None
        self.preview.open(folder,p)
        self.reset_delivery()
        self.refresh()
        self.home_state()
        index=p.get("last_step",0) if restore else 0
        self.page(index if type(index)==int and 0<=index<4 else 0)
        self.scroll.verticalScrollBar().setValue(0)
        self.save()
        self.status.setText(f"已打开 {folder.name}，共 {len(p['shots'])} 镜。"+("已恢复上次查看的工作台。" if restore and index else "选择分步制作或一键翻拍。"))

    def save(self):
        self.save_timer.stop()
        if self.p and not self.worker:
            sync_links(self.p)
            if not self.p["output"] and self.output and not self.output.name.startswith("试拍_"):
                self.output=None
            save_json(self.folder/"project.json",self.p)
            self.next_action()

    def changed(self):
        self.failed_step=None
        self.output=self.retry=None
        self.p["output"]=""
        self.save()
        self.refresh()
        self.status.setText(self.states[2][2] if "待更新" in self.states[2][1] else "已保存修改，旧画面可在「候选与历史」恢复。")

    def start(self,fn,finish,stage):
        if self.worker:
            return
        self.stop_play()
        self.save()
        self.preview.media.pause()
        self.finish=finish
        self.stage=stage
        self.player.media.pause()
        self.auto_timer.stop()
        if stage in LOCAL_JOBS:
            self.progress_start=time.monotonic()
            self.stop.setText("取消任务")
        self.worker=Job(fn,self.keys.values())
        self.worker.progress.connect(self.progress)
        self.worker.finished.connect(self.finished)
        self.bar.setValue(0)
        self.status.setText("正在执行  ·  "+stage)
        self.pages.setEnabled(False)
        self.guide.hide()
        self.failed_step=None
        if stage in LOCAL_JOBS:
            self.running_step=3
        elif stage in ("智能解析","绘制资产","多角度设定","改写剧本","资产复核","优化资产","一键翻拍","试拍","720P 试拍"):
            self.running_step=1
        elif stage in ("导入视频","AI 优化","多项目制作"):
            self.running_step=0
        else:
            self.running_step=2
        self.task_status()
        for w in [self.open_btn,self.novel_btn,self.import_btn,self.utilities]:
            w.setEnabled(False)
        self.stop.show()
        self.stop.setEnabled(True)
        self.resume.hide()
        self.worker.start()

    def task_status(self):
        tip=f"正在{self.stage}，任务结束后可切换页面"
        states=[(kind,detail,tip) for kind,detail,_ in self.states]
        states[self.running_step]=("busy",f"执行中 {self.bar.value()}%",tip)
        self.nav.paint_steps(self.pages.currentIndex(),states,None)

    def progress(self,t,n,phase="",snapshot=None):
        if phase=="shot" and 0<=snapshot<self.list.count():
            item=self.list.item(snapshot)
            item.setText(item.text().split("\n")[0]+"\n● 生成中")
        if phase=="art":
            for i in range(self.assets.count()):
                item=self.assets.item(i)
                if snapshot in item.data(Qt.UserRole+1):
                    item.setText(item.text().split("\n")[0]+"\n● 生成中")
                    self.assets.scrollToItem(item)
                elif item.text().endswith("生成中"):
                    item.setText(item.text().split("\n")[0]+"\n✓ 已处理")
        if self.stage=="导入视频":
            self.phase.setText(t+f"    {n}%")
            self.import_bar.setValue(n)
            self.phases.setText("     ".join(("✓ " if n>=end else "● " if n>=start else "○ ")+name
                for start,end,name in [(1,7,"原片"),(7,15,"对白"),(15,80,"分镜"),(80,99,"关键帧")]))
        if self.stage in LOCAL_JOBS:
            self.local_progress(t,n)
        self.status.setText(t)
        self.bar.setValue(max(self.bar.value(),min(n,99)))
        if self.stage in ("一键翻拍","试拍","720P 试拍","生成首帧","生成视频"):
            if t.startswith(("检查导出","合成","导出","编码","处理分镜")):
                self.running_step=3
            elif phase=="art" or t.startswith(("资产","解析","整理剧本")):
                self.running_step=1
            elif phase=="shot" or t.startswith(("首帧","视频","编写提示词")):
                self.running_step=2
        self.task_status()

    def interrupt(self):
        if self.worker:
            self.worker.requestInterruption()
            self.stop.setEnabled(False)
            if self.stage=="导入视频":
                self.status.setText("正在取消导入并清理临时文件…")
                return
            if self.stage in LOCAL_JOBS:
                self.status.setText("正在取消本地任务，已完成的分镜缓存会保留。")
                return
            self.status.setText("当前请求返回后暂停，已提交的云任务可能继续计费。")

    def finished(self):
        job=self.worker
        self.worker=None
        self.guide.hide()
        if job.error and not job.paused:
            self.failed_step=self.running_step
        self.stop.hide()
        for w in [self.pages,self.nav,self.open_btn,self.novel_btn,self.import_btn,self.utilities]:
            w.setEnabled(True)
        job.deleteLater()
        self.stop.setText("暂停任务")
        if self.stage=="导入视频":
            self.animation.stop()
            self.stop.setText("暂停任务")
            self.home_state()
            if job.error:
                self.bar.setValue(0)
                if job.paused:
                    self.status.setText("已取消导入，未更改原项目。")
                else:
                    self.import_error(job.error)
                return
        self.save()
        if job.error:
            if self.stage=="绘制资产" and not self.p["output"]:
                self.output=None
            self.refresh()
            if self.stage in LOCAL_JOBS:
                self.auto_timer.stop()
                self.export_retry.setVisible(bool(self.export_attempt))
                self.export_result.setText("已取消任务，缓存可复用" if job.paused else "导出未完成，请检查后重试")
            self.status.setText("已取消本地任务，原有成片保持不变" if job.paused and self.stage in LOCAL_JOBS else job.error[:100])
            if not job.paused:
                QMessageBox.warning(self,"任务未完成",job.error[:900])
            return
        if self.stage not in ("AI 优化","优化资产","资产复核"):
            self.retry=None
        self.bar.setValue(100)
        self.status.setText(self.stage+"已完成")
        self.refresh()
        self.finish(job.result)

    def repeat(self):
        if self.retry:
            self.execute(*self.retry)

    def begin(self,stage):
        if self.p and not self.ready(self.p["assets"]):
            return
        if not self.p:
            file,_=QFileDialog.getOpenFileName(self,"选择原片","","视频 (*.mp4 *.mov *.mkv *.avi *.webm *.m4v)")
            if file:
                self.import_file(file,stage)
            return
        indices=None
        if stage=="trial":
            dialog=Form(self,"试拍镜头","准备试拍")
            items=checked({i:f"{i+1}  {s['action']}" for i,s in enumerate(self.p["shots"])},[0])
            items.setMinimumHeight(240)
            dialog.add(items)
            low=check("预览用 720P（正式分辨率不同会重做视频）")
            dialog.add(low)
            if not dialog.exec():
                return
            indices=get_checked(items)
            if not indices:
                return
            if low.isChecked() and self.p["quality"]=="1080P":
                return self.preview_trial(indices)
        self.execute(stage,indices)

    def preview_trial(self,indices):
        p=deepcopy(self.p)
        p.update(quality="720P",preview=True)
        for i in indices:
            invalidate(p["shots"][i],False,False)
        info=self.preflight(p,"trial",indices)
        if not confirm(self,"试拍 720P，保留正式项目画质。云端会接收素材并可能计费。\n"+info):
            return
        def work(report):
            try:
                return Run(self.folder,p,self.cfg,self.keys,self.opts,report).run("trial",indices)
            finally:
                self.p["ledger"]=p["ledger"]
        def finish(dest):
            self.record_output(dest,"试拍",p,indices)
            self.nav.setCurrentIndex(3)
            self.status.setText("720P 试拍已完成，正式项目仍为 1080P")
        self.start(work,finish,"720P 试拍")

    def preflight(self,p,stage,indices,keys=None,copies=1):
        from probes import check as check_stage
        stages=slots(self.cfg,stage,p,indices)
        warnings=[]
        for role in stages:
            level,msg,_=check_stage(self.cfg,self.keys,role,"static")
            if level=="warn":
                warnings.append(msg)
        validate(self.cfg,stages)
        names=services(self.cfg)
        providers={selection(self.cfg,k)[0] for k in stages}
        missing=[names[k] for k in providers if k in ("ark","cloud") and not self.keys.get(k)]
        if missing:
            raise ValueError("请先配置密钥  "+"、".join(missing))
        info,_=charges(p,self.opts,stage,indices,keys,copies)
        if stage in ("all","frames","trial","video","prompts","rewrite"):
            from quality import conflicts
            notes=[f"第 {i+1} 镜 · {t}" for i in indices for t in conflicts(p,p["shots"][i])]
            if notes:
                info+="\n建议核对 "+str(len(notes))+" 项\n"+"\n".join(notes[:4])
        if stage=="fix":
            from quality import repair_plan
            from remake import chunks
            for i in indices[:6]:
                shot=p["shots"][i]
                frame,technical,first=repair_plan(shot,chunks(shot,self.opts.get("seconds",5)))
                mode="本地重新编码并复核" if technical else "重绘首帧与视频" if frame and not shot.get("frame_lock") and shot.get("continuity")!=2 else f"保留首帧，从第 {first+1} 段重做"
                info+=f"\n第 {i+1} 镜 · "+mode
            info+="\n片段缓存不匹配时需从第一段开始，按整镜估算。"
        if warnings:
            info+="\n"+" / ".join(warnings)
        if self.opts.get("prices"):
            info+="\n任务按模型覆盖价预留，以上为通用价粗估。"
        if "image" in stages:
            info+="\n首帧使用构图图和定稿拼图，需要图像编辑能力。"
        return info+"\n"+"\n".join(names[k]+" "+address(self.cfg,k) for k in sorted(providers))

    def execute(self,stage,indices=None,keys=None,request="",redo=False,segment=None,allow_dialog=False):
        if self.worker:
            return
        p=self.p
        if indices is None:
            indices=list(range(len(p["shots"])))
        if stage=="assets" and not p["assets"]:
            raise ValueError("请先分步解析或添加素材")
        try:
            if not indices and not keys:
                self.status.setText("请先选择镜头范围")
                return
            copies=int(request) if stage in ("frames","video") and request in ("1","2","4") else 1
            if stage in ("frames","video","all","trial"):
                for i in indices:
                    x=p["shots"][i]
                    if x["locked"] and not x.get("clip") and stage in ("all","trial"):
                        self.status.setText(f"第 {i+1} 镜已锁定且缺少视频，请先解锁或恢复历史视频。")
                        return
                    if x.get("continuity") and (not x.get("frame") or stage=="frames" and redo):
                        if i==0 or not (p["shots"][i-1].get("clip") or stage!="frames" and i-1 in indices):
                            self.status.setText(f"第 {i+1} 镜依赖上一镜尾帧，请先生成上一镜视频或在「衔接」中选择独立构图。")
                            return
            if request=="resume":
                copies=1+max(p["shots"][i].get("more_"+stage,0) for i in indices)
            estimate=p
            if (redo or segment) and not keys:
                estimate=deepcopy(p)
                for i in indices:
                    x=estimate["shots"][i]
                    if x["locked"] or stage=="frames" and x.get("frame_lock"):
                        self.status.setText("请先解锁本镜或首帧")
                        return
                    if stage=="analyze":
                        x["analyzed"]=False
                    else:
                        invalidate(x,stage!="video",False)
            info=self.preflight(estimate,stage,indices,keys,copies)
            if not keys:
                info+="\n镜号  "+", ".join(str(i+1) for i in indices[:28])+(" …" if len(indices)>28 else "")
                if segment:
                    info+=f"\n从第 {segment[1]+1} 段重做至本镜末尾。按整镜估算，参数未变的前段将使用缓存。"
                if copies>1:
                    info+=f"\n每镜 {copies} 个候选，最后一版作为当前结果，可在历史中选择。"
                if redo or stage in ("direct","prompts","rewrite","fix"):
                    info+="\n受影响的旧结果会保留在历史版本中。"
                if stage in ("frames","video","trial","all","fix"):
                    info+=f"\n范围总时长 {sum(p['shots'][i]['length'] for i in indices)/FPS:.2f} 秒。"
                    if stage=="frames" and redo:
                        info+="重绘后本镜视频需要重新生成。"
                if stage=="prompts":
                    info+="\n未锁定的提示词改变后，相关画面或视频需重新生成。"
        except ValueError as exc:
            self.status.setText(str(exc))
            QMessageBox.warning(self,"请检查引擎",str(exc))
            self.settings()
            return
        if not confirm(self,STAGES[stage]+f"   ·   {len(indices)} 镜\n"+info+
            "\n估算随解析结果、模型、重试和缓存变化。云端会收到所需文字、图片，跟随动作会发送原视频片段，可能收费。继续吗？"):
            return
        if segment:
            shot=p["shots"][indices[0]]
            invalidate(shot,False,False)
            shot["part_text"]=segment[0]
            shot.setdefault("part_rev",{})[str(segment[1])]=uid()
        if redo:
            if keys:
                for k in keys:
                    a=p["assets"][k]
                    remember(a)
                    a.update(file="",face="",views=[],confirmed=False,revision=a["revision"]+1)
                    for i in affected(p,[k]):
                        if not p["shots"][i]["locked"]:
                            invalidate(p["shots"][i])
            else:
                for i in indices:
                    s=p["shots"][i]
                    if s["locked"]:
                        raise ValueError("请先解除分镜锁定")
                    if stage=="analyze":
                        s["analyzed"]=False
                    else:
                        invalidate(s,stage!="video",False)
                        s["revision"]+=1
        if stage in ("frames","video") and request and request!="resume":
            for i in indices:
                p["shots"][i]["more_"+stage]=copies-1
        if stage not in ("plan","audit","direct"):
            self.output=None
            p["output"]=""
        from_delivery=self.pages.currentIndex()==3
        self.retry=(stage,indices,keys,"resume" if stage in ("frames","video") and request else request)
        def finish(value):
            if stage=="rewrite" and p.get("script_alerts"):
                QMessageBox.information(self,"请核对原声与改编内容","\n".join(p["script_alerts"][:12]))
            if stage=="direct":
                return self.apply_director(value,indices)
            if stage=="plan":
                return self.review(value)
            if value:
                self.record_output(value,"试拍" if stage=="trial" else "一键翻拍",p,indices)
            dest={"analyze":1,"rewrite":1,"assets":1,"views":1,"all":3,"trial":3}.get(stage,2)
            if stage=="analyze" and not p["redesign"]:
                dest=2
            if from_delivery and stage in ("audit","fix","video"):
                dest=3
                self.review_tabs.setCurrentIndex(2)
            self.nav.setCurrentIndex(dest)
            if dest==2:
                if stage in ("video","fix","audit","frames"):
                    self.view.setCurrentIndex(1 if stage=="frames" else 3)
                if copies>1:
                    self.status.setText("候选已保存，请在「候选与历史」选择版本")
            self.refresh()
        self.start(lambda r:Run(self.folder,p,self.cfg,self.keys,self.opts,r).run(stage,indices,keys,request,allow_dialog),finish,STAGES[stage])

    def queue(self):
        d=Form(self,"多项目队列   /   顺序执行")
        projects={str(f.parent):f.parent.name for f in (self.root/"projects").glob("*/project.json") if (f.parent/"source.mp4").exists()}
        w=checked(projects,[])
        w.setMinimumHeight(260)
        d.add(w)
        if not d.exec():
            return
        self.save()
        jobs=[]
        info=[]
        for name in get_checked(w):
            folder=Path(name)
            p=self.p if folder==self.folder else load(folder)
            rows=list(range(len(p["shots"])))
            info.append(folder.name+"  "+self.preflight(p,"all",rows))
            jobs.append((folder,p,rows))
        if not jobs or not confirm(self,"\n".join(info)+"\n所选项目将依次提交，云端可能接收原片片段和资产并计费。继续吗？"):
            return
        def work(report):
            for folder,p,rows in jobs:
                report(folder.name,0)
                output=Run(folder,p,self.cfg,self.keys,self.opts,report).run("all",rows)
                p["output"]=output.name
                save_json(folder/"project.json",p)
        self.start(work,lambda _:self.refresh(),"多项目制作")

    def mask_safe(self):
        if not self.p:
            raise ValueError("请先导入视频")
        self.mask_editor()

    def cache_info(self):
        if not self.folder:
            raise ValueError("请先打开项目")
        folder=self.folder/"renders"
        files=list(folder.glob("*"))
        data=json.dumps(self.p)
        # A render retired from the current timeline may still belong to an export snapshot.
        for snapshot in (self.folder/"delivery_versions").glob("*.json"):
            data+=snapshot.read_text("utf8")
        unused=[f for f in files if f.suffix in (".jpg",".mp4") and f.name not in data and f.stem.split("_")[0] not in data]
        if confirm(self,f"渲染目录共 {sum(f.stat().st_size for f in files)/1048576:.1f} MB。将 {len(unused)} 个未引用缓存移至项目内的回收目录？"):
            trash=self.folder/("缓存回收_"+filetag())
            trash.mkdir()
            for f in unused:
                f.rename(trash/f.name)

    def directory(self):
        if self.folder:
            os.startfile(self.folder)

    def offline(self):
        if not self.p:
            self.choose()
            return
        if self.p["style"] not in STYLES:
            raise ValueError("离线滤镜请选择内置画风")
        self.package(True)

    def director(self):
        text,ok=QInputDialog.getText(self,"AI 设计分镜","选中镜头的改编要求，可包含过渡空镜")
        if ok:
            self.execute("direct",self.selected_rows(),request=text)

    def apply_director(self,result,indices):
        changes={}
        links={}
        modes=["独立构图","参考尾帧","采用尾帧"]
        for row_data in result["shots"]:
            i=int(row_data["i"])-1
            if i in indices and not self.p["shots"][i]["locked"]:
                if i and row_data.get("continuity") in modes:
                    links[i]=modes.index(row_data["continuity"])
                changes[i]=(str(row_data["action"]),str(row_data["note"]),str(row_data.get("bridge") or ""))
        if not changes:
            raise ValueError("没有适用的镜头")
        d=Form(self,"核对新分镜","应用")
        summary=area("\n\n".join(f"第 {i+1} 镜   {a}\n{b}\n过渡   {c or '无'}   ·   衔接   {modes[links[i]] if i in links else '沿用'}" for i,(a,b,c) in changes.items()),330)
        summary.setReadOnly(True)
        d.add(summary)
        add=check("加入建议的过渡空镜（各 2 秒，配静音）")
        d.add(add)
        link=check("同时应用衔接建议，插入过渡空镜时请单独核对")
        if links:
            d.add(link)
        if not d.exec():
            return
        for i,(action,note,bridge) in sorted(changes.items(),reverse=True):
            s=self.p["shots"][i]
            invalidate(s)
            s.update(action=action,note=note)
            if i in links and link.isChecked() and not s.get("frame_lock"):
                s["continuity"]=links[i]
            if bridge and add.isChecked():
                pos=timeline(self.p,i,"新增")
                self.p["shots"][pos].update(action=bridge,length=2*FPS,assets=[k for k in s["assets"] if self.p["assets"][k]["kind"]=="场景"])
        self.changed()

    def custom_style(self):
        d=Form(self,"我的翻拍画风","保存并使用",(560,420))
        name=QLineEdit()
        prompt=area("",145)
        names=combo(["新画风",*self.opts.get("styles",{})])
        def select(i):
            name.setText(names.currentText() if i else "")
            prompt.setPlainText(self.opts.get("styles",{}).get(name.text(),""))
        names.currentIndexChanged.connect(select)
        d.add("编辑",names)
        d.add("名称",name)
        d.add("风格描述",prompt)
        d.add(label("适用于生成模型。离线滤镜仅支持内置画风。"))
        if d.exec():
            k=name.text().strip()
            text=prompt.toPlainText().strip()
            if not k or not text or k in STYLES:
                raise ValueError("请使用新名称并填写风格描述")
            self.opts.setdefault("styles",{})[k]=text
            save_json(self.options_file,self.opts)
            items=self.style.findItems(k,Qt.MatchExactly)
            item=items[0] if items else QListWidgetItem(thumbnail(3),k,self.style)
            item.setToolTip(text)
            self.style.setCurrentItem(item)
            self.options_changed()

    def pricing(self):
        d=Form(self,"模型能力与单价","保存")
        d.add(label("按模型 ID 设置覆盖单价，0 表示使用通用参考价。仅支持一张参考图时，用拼图合并原构图和定稿。模型的真实权限请在引擎设置中测试。"))
        rows={}
        refs={}
        for role in ["vision","opt","image","person","scene","prop","video","motion"]:
            key,mid=selection(self.cfg,role)
            if not key or mid in rows:
                continue
            unit="次" if role in ("vision","opt") else "秒" if role in ("video","motion") else "张"
            rows[mid]=number(self.opts.get("prices",{}).get(mid,0),10000,0,True)
            d.add(label(mid+"   /   元每"+unit,"heading"))
            d.add(rows[mid])
            if unit=="张":
                refs[mid]=check("仅接收单张参考图",mid in self.opts.get("single",[]))
                d.add(refs[mid])
        if d.exec():
            self.opts.setdefault("prices",{}).update({k:w.value() for k,w in rows.items()})
            self.opts["prices"]={k:v for k,v in self.opts["prices"].items() if v}
            self.opts["single"]=list((set(self.opts.get("single",[]))-set(refs))|{k for k,w in refs.items() if w.isChecked()})
            save_json(self.options_file,self.opts)

