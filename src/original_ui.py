"""Novel workspace. The remake workspace stays mounted while the user switches modes."""
import json
import os
import shutil
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QWidget,QDialog,QVBoxLayout,QHBoxLayout,QFormLayout,QLabel,
    QComboBox,QPlainTextEdit,QCheckBox,QListWidget,QListWidgetItem,QLineEdit,QSpinBox,QDoubleSpinBox,
    QScrollArea,QFrame,QFileDialog,QMessageBox,QInputDialog,QSizePolicy,QTabWidget,QProgressBar)
from widgets import button,combo,label,row,Job,Preview
from media import STYLES,read_img,put_img,save_json
from original import (STEPS,ROLES,TEXT,PRICES,Production,uid,new_project,load_project,read_novel,
                      route,base,asset,clear_media,arrange,estimate,dialogue,windows_voice)
from routing import services,model_list,protocol,supported,selection,api_base,address

def scroll(widget):
    panel=QScrollArea()
    panel.setWidgetResizable(True)
    panel.setWidget(widget)
    panel.setFrameShape(QFrame.NoFrame)
    return panel

def number(value,high,low=0):
    w=QSpinBox()
    w.setRange(low,high)
    w.setValue(value)
    return w

def editor(hint,height=0):
    w=QPlainTextEdit()
    w.setPlaceholderText(hint)
    w.setAcceptDrops(False)
    if height:
        w.setFixedHeight(height)
    return w

def ask(parent,text):
    return QMessageBox.question(parent,"确认操作",text,QMessageBox.Yes|QMessageBox.No,QMessageBox.No)==QMessageBox.Yes

class Models(QDialog):
    def __init__(self,parent):
        super().__init__(parent)
        self.setWindowTitle("原创模型与估价")
        self.resize(770,min(740,self.screen().availableGeometry().height()-80))
        self.cfg=parent.studio.cfg
        self.settings=parent.settings
        layout=QVBoxLayout(self)
        layout.addWidget(label("原创模型","brand"))
        layout.addWidget(label("默认沿用引擎设置中的供应商和密钥。主文本模型用于所有未单独指定的文本步骤。可逐项选择本地或云端，也可混用。"))
        form=QWidget()
        box=QFormLayout(form)
        self.rows={}
        for role,title in {"text":"主文本模型",**ROLES}.items():
            service=QComboBox()
            service.setMinimumWidth(185)
            model=QComboBox()
            model.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            model.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Fixed)
            service.addItem("跟随主文本" if role in TEXT else "默认配置","")
            for key,name in services(self.cfg).items():
                if role=="voice":
                    if key!="local" and protocol(self.cfg,key)!="custom":
                        continue
                    if key=="local":
                        name="Windows 语音"
                elif not supported(self.cfg,key,base(role)):
                    continue
                service.addItem(name,key)
            self.rows[role]=(service,model)
            box.addRow(title,row(service,model))
            pair=self.settings.get("routes",{}).get(role)
            if pair:
                service.setCurrentIndex(max(0,service.findData(pair[0])))
            service.currentIndexChanged.connect(lambda _,k=role:self.fill(k))
            self.fill(role)
            if pair and service.currentData():
                model.setCurrentText(pair[1])
        box.addRow(label("纯文本本地工作流使用 workflows 下的 text_image.json 与 text_video.json。参考图重绘走首帧工作流。云端语音需支持 /audio/speech，音色填服务商的 ID。"))
        box.addRow(label("估价单价   /   元","heading"))
        self.prices={}
        for k,title in PRICES.items():
            field=QDoubleSpinBox()
            field.setDecimals(4)
            field.setMaximum(99999)
            field.setValue(self.settings.get("prices",{}).get(k,0))
            self.prices[k]=field
            box.addRow(title,field)
        box.addRow(label("按待处理项和已有台词粗估，未拆镜章节按 4 镜、20 秒、70 字计，资产按每段 3 张计。缓存、重试和平台计费规则会影响实际金额，单价 0 的项目不计费。"))
        layout.addWidget(scroll(form))
        layout.addLayout(row(None,button("取消",self.reject),button("应用配置",self.apply,True)))

    def fill(self,role):
        field,model=self.rows[role]
        key=field.currentData()
        stage=base(role)
        model.clear()
        model.setEditable(bool(key and not (key=="local" and (stage!="vision" or role=="voice"))))
        model.setEnabled(bool(key))
        if not key:
            default=route(self.cfg,{},"script" if role=="text" else role)
            model.addItem("主文本模型" if role in TEXT else services(self.cfg).get(default[0],"")+" · "+default[1])
        elif role=="voice":
            model.addItem("Windows" if key=="local" else "tts-1")
        elif key=="local" and stage!="vision":
            if role in ("image","video"):
                model.addItem(stage+".json")
                model.addItems([k for k,v in self.cfg["flows"].items() if v["kind"]==stage])
            else:
                model.addItem("text_"+stage+".json")
        else:
            if role=="direct" and protocol(self.cfg,key)=="cloud":
                model.addItem("wan2.6-t2v")
            model.addItems([k for k,v in model_list(self.cfg,key).items() if v["kind"] in
                            ("any",stage,"opt" if stage=="vision" else stage)])
            if not model.count() and selection(self.cfg,stage)[0]==key:
                model.setCurrentText(selection(self.cfg,stage)[1])

    def apply(self):
        pairs={}
        try:
            for role,(field,model) in self.rows.items():
                key=field.currentData()
                if key:
                    mid=model.currentText().strip()
                    if not mid:
                        raise ValueError("请填写模型 ID · "+ROLES.get(role,"主文本模型"))
                    if key not in ("local","ark","cloud"):
                        api_base(address(self.cfg,key))
                    pairs[role]=[key,mid]
        except ValueError as exc:
            QMessageBox.warning(self,"请检查原创配置",str(exc))
            return
        self.settings.update(routes=pairs,prices={k:v.value() for k,v in self.prices.items()})
        self.accept()

class Original(QWidget):
    def __init__(self,studio,root):
        super().__init__()
        self.studio,self.root=studio,root
        self.worker=self.p=self.folder=None
        self.loading=False
        self.config=root/"settings.original.json"
        self.settings=json.loads(self.config.read_text("utf8")) if self.config.exists() else {}
        self.setAcceptDrops(True)
        self.timer=QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.save)
        box=QVBoxLayout(self)
        self.body=QWidget()
        box.addWidget(self.body,1)
        main=QVBoxLayout(self.body)
        main.setContentsMargins(4,0,4,0)
        badge=label("  ●  AI 原创  ")
        badge.setStyleSheet("background:#443779;color:#eeeaff;border-radius:7px;padding:9px;font-weight:bold")
        main.addLayout(row(label("映绘  /  SendVideo","brand"),button("AI 翻拍",self.back),badge,None,
                           button("打开原创项目",self.open_project),button("导入小说",self.choose,True),
                           button("引擎设置",studio.settings),button("原创模型",self.models)))
        content=QHBoxLayout()
        main.addLayout(content,1)
        left=QWidget()
        left.setFixedWidth(206)
        rail=QVBoxLayout(left)
        rail.setContentsMargins(0,0,4,0)
        self.chapters=QListWidget()
        self.shots=QListWidget()
        rail.addWidget(label("章节   /   长文分段","heading"))
        rail.addWidget(self.chapters,2)
        rail.addWidget(label("分镜时间线","heading"))
        rail.addWidget(self.shots,3)
        for group in (("新增","拆分","删除"),("上移","合并下镜","下移")):
            rail.addLayout(row(*(button(t,lambda t=t:self.arrange(t)) for t in group)))
        rail.addWidget(button("项目目录",lambda:self.open_media("")))
        content.addWidget(left)
        self.tabs=QTabWidget()
        self.tabs.setStyleSheet("QTabBar::tab:selected{color:white;background:#373051;border-bottom:2px solid #b6a4ff}")
        content.addWidget(self.tabs,1)
        def page(title):
            w=QWidget()
            layout=QVBoxLayout(w)
            layout.setContentsMargins(6,8,6,2)
            self.tabs.addTab(scroll(w),title)
            return layout
        book=page("小说与剧本")
        book.addLayout(row(label("原文","heading"),None,button("粘贴新小说",self.paste)))
        self.source=editor("拖入 TXT、MD 或 DOCX 小说，也可以直接粘贴正文。\n\n系统会按章节分段，保留前情摘要。")
        book.addWidget(self.source,2)
        self.create=button("识别章节并创建项目",self.from_text,True)
        book.addWidget(self.create)
        self.summary=editor("本段摘要与人物关系",64)
        book.addWidget(self.summary)
        book.addLayout(row(label("剧本   /   可直接编辑","heading"),None,button("重写本段",self.rewrite)))
        self.script=editor("【场景与时间】\n角色动作与调度\n旁白：……\n角色名：……")
        book.addWidget(self.script,3)
        design=page("资产库")
        self.asset_select=QComboBox()
        design.addLayout(row(self.asset_select,button("添加资产",self.add_asset)))
        self.art=self.preview(design)
        self.name=QLineEdit()
        self.lock=QCheckBox("锁定定稿")
        self.sheet=QCheckBox("人物三视图")
        design.addLayout(row(self.name,self.sheet,self.lock))
        self.desc=editor("外观、服饰、材质与颜色",88)
        design.addWidget(self.desc)
        self.versions=QComboBox()
        design.addLayout(row(self.versions,button("使用此版",self.restore)))
        design.addLayout(row(button("导入参考图",self.reference),button("移除参考",self.unref),
                             button("重绘此项",self.redesign,True)))
        story=page("分镜与提示词")
        self.screen=self.preview(story)
        self.seconds=number(5,3600,1)
        story.addLayout(row(QLabel("秒"),self.seconds,button("关联资产",self.links),button("预览视频",self.play)))
        self.linked=label("请选择分镜")
        story.addWidget(self.linked)
        self.action=editor("构图与动作",62)
        self.speech=editor("台词与字幕，每行一人，如  小林：出发吧！",70)
        self.still=editor("首帧提示词",70)
        self.motion=editor("视频提示词",70)
        self.negative=QLineEdit()
        self.negative.setPlaceholderText("负面提示词")
        for field,title in [(self.action,"镜头与动作"),(self.speech,"台词与字幕"),(self.still,"首帧提示词"),
                            (self.motion,"视频提示词"),(self.negative,"负面提示词")]:
            field.setToolTip(title)
            caption=label(title)
            caption.setFixedWidth(76)
            story.addLayout(row(caption,field))
        story.addLayout(row(button("重写提示词",lambda:self.redo("prompts")),button("重绘首帧",lambda:self.redo("image")),
                            button("重做视频",lambda:self.redo("video"))))

        audio=page("声音与字幕")
        self.dub=QCheckBox("自动配音，按实录长度延长镜头")
        self.subtitles=QCheckBox("嵌入可开关字幕并导出 SRT")
        audio.addWidget(self.dub)
        audio.addWidget(self.subtitles)
        audio.addWidget(label("角色音色","heading"))
        self.speaker=QComboBox()
        self.voice=QComboBox()
        self.voice.setEditable(True)
        audio.addLayout(row(self.speaker,self.voice,button("绑定",self.bind)))
        audio.addWidget(label("分镜台词每行写「角色名：台词」。未指定音色时轮流分配，旁白也可以单独绑定。"))
        self.music_volume=number(15,100)
        self.fx_volume=number(45,100)
        for key,title,volume in [("music","全片背景音乐",self.music_volume),("fx","选中镜头音效",self.fx_volume)]:
            audio.addWidget(label(title,"heading"))
            info=label("未导入")
            setattr(self,key+"_label",info)
            audio.addWidget(info)
            audio.addLayout(row(button("导入音频",lambda k=key:self.audio_file(k)),button("移除",lambda k=key:self.audio_file(k,True)),
                                None,QLabel("音量 %"),volume))
        audio.addStretch()
        panel=QWidget()
        side=QVBoxLayout(panel)
        side.setContentsMargins(4,0,4,0)
        side.setSpacing(5)
        side.addWidget(label("画面设定","heading"))
        self.style=combo(STYLES)
        self.extra=QLineEdit()
        self.extra.setPlaceholderText("改编要求、画风与节奏")
        self.ratio=combo(["9:16","16:9"])
        self.quality=combo(["720P","1080P"])
        self.direct=combo(["图生视频   ·   先绘制首帧","文生视频   ·   跳过首帧"])
        side.addWidget(self.style)
        side.addWidget(self.extra)
        side.addLayout(row(self.ratio,self.quality))
        side.addWidget(self.direct)
        side.addWidget(label("制作流程","heading"))
        self.actions={}
        for i,(stage,title) in enumerate(STEPS.items(),1):
            b=button(f"{i:02}   {title}",lambda k=stage:self.start(k))
            self.actions[stage]=b
            side.addWidget(b)
        self.cost=label("")
        side.addWidget(self.cost)
        side.addWidget(button("一键原创  /  继续制作",lambda:self.start("all"),True))
        self.retry=button("重试失败项",self.retry_failed)
        side.addWidget(self.retry)
        self.output=button("播放成片",lambda:self.open_media(self.p["output"]))
        side.addWidget(self.output)
        side.addStretch()
        right=scroll(panel)
        right.setFixedWidth(266)
        content.addWidget(right)
        self.bar=QProgressBar()
        self.bar.setValue(0)
        self.bar.setTextVisible(False)
        self.status=label("就绪")
        self.stop=button("暂停任务",self.pause)
        self.stop.hide()
        box.addWidget(self.bar)
        box.addLayout(row(self.status,self.stop))
        self.chapters.currentRowChanged.connect(self.show_chapter)
        self.chapters.itemClicked.connect(lambda _:self.tabs.setCurrentIndex(0))
        self.shots.currentRowChanged.connect(self.show_shot)
        self.asset_select.currentIndexChanged.connect(self.show_asset)
        self.speaker.currentTextChanged.connect(self.show_voice)
        self.versions.currentIndexChanged.connect(self.show_version)
        self.tabs.currentChanged.connect(self.tab_changed)
        for key in ("summary","script","name","desc","action","speech","still","motion","negative","extra"):
            getattr(self,key).textChanged.connect(lambda *_,k=key:self.edit(k))
        for key in ("dub","subtitles","sheet","lock"):
            getattr(self,key).toggled.connect(lambda *_,k=key:self.edit(k))
        for key in ("style","ratio","quality","direct"):
            getattr(self,key).currentIndexChanged.connect(lambda *_,k=key:self.edit(k))
        for key in ("music_volume","fx_volume","seconds"):
            getattr(self,key).valueChanged.connect(lambda *_,k=key:self.edit(k))
        self.refresh()

    def preview(self,layout):
        v=Preview("暂无画面")
        v.setObjectName("monitor")
        v.setAlignment(Qt.AlignCenter)
        v.setMinimumHeight(114)
        v.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Expanding)
        layout.addWidget(v,1)
        return v

    def back(self):
        self.save()
        self.studio.pages_stack.setCurrentIndex(0)

    def models(self):
        before=route(self.studio.cfg,self.settings,"voice")
        if Models(self).exec():
            save_json(self.config,self.settings)
            if self.p and route(self.studio.cfg,self.settings,"voice")!=before:
                self.p["voices"]={}
                self.changed()
            self.refresh()

    def choose(self):
        path,_=QFileDialog.getOpenFileName(self,"导入小说","","小说 (*.txt *.md *.docx)")
        if path:
            self.import_file(Path(path))

    def import_file(self,path):
        try:
            self.create_book(read_novel(path))
        except Exception as exc:
            QMessageBox.warning(self,"导入失败",str(exc))

    def dragEnterEvent(self,e):
        if not self.worker and e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self,e):
        if not self.worker and e.mimeData().urls():
            e.acceptProposedAction()
            self.import_file(Path(e.mimeData().urls()[0].toLocalFile()))

    def paste(self):
        text,ok=QInputDialog.getMultiLineText(self,"新建原创项目","粘贴小说正文")
        if ok and text.strip():
            self.create_book(text)

    def from_text(self):
        if not self.source.toPlainText().strip():
            self.choose()
        else:
            self.create_book(self.source.toPlainText())

    def create_book(self,text):
        p=new_project(text)
        for k in ("style","ratio","quality"):
            p[k]=getattr(self,k).currentText()
        p.update(extra=self.extra.text(),direct=bool(self.direct.currentIndex()))
        self.save()
        folder=self.root/"projects"/(datetime.now().strftime("原创_%Y%m%d_%H%M%S_")+uid()[:5])
        folder.mkdir(parents=True)
        save_json(folder/"project.json",p)
        self.open_folder(folder)

    def open_project(self):
        path,_=QFileDialog.getOpenFileName(self,"打开原创项目",str(self.root/"projects"),"项目 (project.json)")
        if path:
            try:
                self.open_folder(Path(path).parent)
            except Exception as exc:
                QMessageBox.warning(self,"打开失败",str(exc))

    def open_folder(self,folder):
        self.save()
        self.p=load_project(folder)
        self.folder=folder
        self.tabs.setCurrentIndex(0)
        self.refresh(0)
        self.status.setText(f"已打开  {folder.name}   ·   {len(self.p['chapters'])} 段   ·   自动保存")

    def save(self):
        self.timer.stop()
        if self.p and not self.worker:
            save_json(self.folder/"project.json",self.p)

    def changed(self):
        self.p["output"]=""
        self.output.hide()
        self.timer.start(450)
        self.cost.setText(estimate(self.p,self.settings.get("prices",{})))

    def current(self,kind):
        if not self.p:
            return
        if kind=="asset":
            return self.p["assets"].get(self.asset_select.currentData())
        index=getattr(self,kind).currentRow()
        if 0<=index<len(self.p[kind]):
            return self.p[kind][index]

    def refresh(self,idx=None):
        self.loading=True
        p=self.p
        self.create.setVisible(not p)
        for k,b in self.actions.items():
            b.setEnabled(bool(p) or k=="script")
        self.actions["image"].setEnabled(bool(p) and not self.direct.currentIndex())
        self.source.setReadOnly(bool(p))
        for w in (self.summary,self.script):
            w.setEnabled(bool(p))
        for i in range(1,4):
            self.tabs.setTabEnabled(i,bool(p))
        self.output.setVisible(bool(p and p["output"]))
        self.retry.setVisible(bool(p and p["failures"]))
        if not p:
            self.cost.setText("导入后可估算任务量和费用")
            self.status.setText("导入小说或直接粘贴正文，先生成剧本，也可以一键完成。")
        else:
            for k in ("style","ratio","quality"):
                getattr(self,k).setCurrentText(p[k])
            for k in ("dub","subtitles"):
                getattr(self,k).setChecked(p[k])
            for k in ("music_volume","fx_volume"):
                getattr(self,k).setValue(p[k])
            self.extra.setText(p["extra"])
            self.direct.setCurrentIndex(int(p["direct"]))
            self.actions["image"].setEnabled(not p["direct"])
            pos=self.chapters.currentRow()
            self.chapters.clear()
            self.chapters.addItems([("✓ " if c["script"] else "")+c["title"] for c in p["chapters"]])
            self.chapters.setCurrentRow(max(0,pos if idx is None else idx))
            pos=self.shots.currentRow()
            self.shots.clear()
            titles={c["id"]:c["title"] for c in p["chapters"]}
            for i,s in enumerate(p["shots"]):
                mark="✓" if s["clip"] else "◐" if s["frame"] else "○"
                self.shots.addItem(f"{mark}  {i+1:02}   {s['action'][:12] or '新镜头'}")
                self.shots.item(i).setToolTip(titles[s["chapter"]]+" · "+s["action"])
            self.shots.setCurrentRow(min(max(0,pos),len(p["shots"])-1))
            prev=self.asset_select.currentData()
            self.asset_select.clear()
            for key,a in p["assets"].items():
                self.asset_select.addItem(a["kind"]+"  /  "+a["name"],key)
            self.asset_select.setCurrentIndex(max(0,self.asset_select.findData(prev)))
            self.music_label.setText(p["music"] or "未导入")
            self.cost.setText(estimate(p,self.settings.get("prices",{})))
        self.loading=False
        if p:
            self.show_chapter(False)
            self.show_asset()
            self.show_shot(False)
            self.tab_changed(self.tabs.currentIndex())

    def show_chapter(self,switch=True):
        c=self.current("chapters")
        if self.loading or not c:
            return
        self.loading=True
        if switch is not False:
            self.tabs.setCurrentIndex(0)
        for k in ("summary","script"):
            getattr(self,k).setPlainText(c[k])
        self.source.setPlainText(c["text"])
        self.loading=False

    def show_asset(self,*args):
        if self.loading:
            return
        self.loading=True
        a=self.current("asset")
        locked=bool(a and a["locked"])
        self.lock.setChecked(locked)
        self.lock.setEnabled(bool(a))
        self.name.setText(a["name"] if a else "")
        self.desc.setPlainText(a["desc"] if a else "")
        self.sheet.setChecked(bool(a and a["sheet"]))
        self.sheet.setVisible(bool(a and a["kind"]=="人物"))
        for w in (self.sheet,self.name,self.desc):
            w.setEnabled(bool(a and not locked))
        self.versions.clear()
        if a:
            for i,file in enumerate(a["versions"]):
                self.versions.addItem(f"版本 {i+1}"+("   ·   当前" if file==a["file"] else ""),file)
            self.versions.setCurrentIndex(self.versions.findData(a["file"]))
        self.loading=False
        self.show_version()


    def show_version(self,*args):
        if self.loading:
            return
        a=self.current("asset")
        self.picture(self.art,self.versions.currentData() or (a and a["ref"]))

    def picture(self,w,file):
        if file and (self.folder/file).is_file():
            w.show_image(read_img(self.folder/file))
        else:
            w.setText("暂无画面")

    def show_shot(self,switch=True):
        if self.loading:
            return
        self.loading=True
        s=self.current("shots")
        if s and switch is not False and self.tabs.currentIndex()!=3:
            self.tabs.setCurrentIndex(2)
        if s and switch is not False:
            self.chapters.setCurrentRow(next(i for i,c in enumerate(self.p["chapters"]) if c["id"]==s["chapter"]))
        for k in ("action","speech","still","motion","negative","seconds"):
            w=getattr(self,k)
            w.setEnabled(bool(s))
            if k=="seconds":
                w.setValue(s[k] if s else 5)
            elif k=="negative":
                w.setText(s[k] if s else "")
            else:
                w.setPlainText(s[k] if s else "")
        self.picture(self.screen,s and s["frame"])
        self.linked.setText(" / ".join(self.p["assets"][k]["name"] for k in s["assets"]) if s else "请选择或新增分镜")
        self.fx_label.setText((s and s["fx"]) or "未导入")
        self.loading=False
        if s and switch is not False:
            self.show_chapter(False)

    def tab_changed(self,index):
        if index!=3 or not self.p or self.loading:
            return
        self.speaker.clear()
        names=["旁白"]+[who for s in self.p["shots"] for who,line in dialogue(s)]
        names+=[a["name"] for a in self.p["assets"].values() if a["kind"]=="人物"]
        self.speaker.addItems(list(dict.fromkeys(names)))
        self.voice.clear()
        if route(self.studio.cfg,self.settings,"voice")[0]=="local":
            try:
                self.voice.addItems(windows_voice())
            except Exception as exc:
                self.status.setText(str(exc))
        else:
            self.voice.addItems(["alloy","nova","echo"])
        self.show_voice()

    def show_voice(self,*args):
        val=self.p["voices"].get(self.speaker.currentText())
        if val:
            self.voice.setCurrentText(val)
        else:
            self.voice.setCurrentIndex(0)

    def bind(self):
        if self.voice.currentText().strip():
            self.p["voices"][self.speaker.currentText()]=self.voice.currentText().strip()
            self.changed()
            self.status.setText("已绑定 "+self.speaker.currentText()+" · "+self.voice.currentText())

    def invalidate(self,key):
        for s in self.p["shots"]:
            if key in s["assets"]:
                clear_media(s)

    def edit(self,k):
        if self.loading or not self.p or self.worker:
            return
        w=getattr(self,k)
        if isinstance(w,QPlainTextEdit):
            v=w.toPlainText()
        elif isinstance(w,QComboBox):
            v=bool(w.currentIndex()) if k=="direct" else w.currentText()
        elif isinstance(w,QCheckBox):
            v=w.isChecked()
        elif isinstance(w,QSpinBox):
            v=w.value()
        else:
            v=w.text()
        if k in ("summary","script"):
            c=self.current("chapters")
            if k=="script":
                c.update(cast=False,dirty=c["board"])
            c[k]=v
        elif k in ("name","desc","sheet","lock"):
            a=self.current("asset")
            if k=="lock":
                if v and not a["file"]:
                    self.status.setText("请先生成定稿或导入参考图，再锁定。")
                    self.show_asset()
                    return
                a["locked"]=v
                self.show_asset()
            else:
                a[k]=v
                if k=="name":
                    self.asset_select.setItemText(self.asset_select.currentIndex(),a["kind"]+"  /  "+v)
                a["file"]=""
                self.invalidate(self.asset_select.currentData())
        elif k in ("action","speech","still","motion","negative","seconds"):
            s=self.current("shots")
            s[k]=v
            if k in ("action","still","negative","motion"):
                clear_media(s,k!="motion")
            if k in ("speech","seconds"):
                s.pop("frames",None)
            if k=="action":
                self.shots.currentItem().setText(f"○  {self.shots.currentRow()+1:02}   {v[:12]}")
        else:
            self.p[k]=v
            if k=="direct":
                self.actions["image"].setEnabled(not v)
            if k in ("style","extra"):
                for a in self.p["assets"].values():
                    if not a["locked"]:
                        a["file"]=""
            if k in ("style","extra","ratio","direct","quality"):
                for s in self.p["shots"]:
                    clear_media(s,k not in ("direct","quality"))
                self.show_shot(False)
                self.show_asset()
        self.changed()

    def arrange(self,op):
        if not self.p or (op!="新增" and not self.current("shots")):
            self.status.setText("请先创建项目并选择分镜。")
            return
        if op=="删除" and not ask(self,"删除选中的分镜？"):
            return
        c=self.current("chapters")
        try:
            idx=arrange(self.p,self.shots.currentRow(),op,c["id"])
        except ValueError as exc:
            self.status.setText(str(exc))
            return
        if op=="新增":
            c["board"]=True
        self.p["failures"]=[]
        self.changed()
        self.refresh()
        self.shots.setCurrentRow(idx)
        self.tabs.setCurrentIndex(2)

    def links(self):
        s=self.current("shots")
        if not s:
            return
        d=QDialog(self)
        d.setWindowTitle("关联资产")
        layout=QVBoxLayout(d)
        items=QListWidget()
        layout.addWidget(items)
        for k,a in self.p["assets"].items():
            item=QListWidgetItem(a["kind"]+" · "+a["name"],items)
            item.setCheckState(Qt.Checked if k in s["assets"] else Qt.Unchecked)
        layout.addWidget(button("应用",d.accept,True))
        if d.exec():
            s["assets"]=[k for i,k in enumerate(self.p["assets"]) if items.item(i).checkState()==Qt.Checked]
            clear_media(s)
            self.changed()
            self.show_shot(False)

    def add_asset(self):
        kind,ok=QInputDialog.getItem(self,"新增资产","类别",["人物","场景","道具"],0,False)
        if ok:
            name,ok=QInputDialog.getText(self,"新增"+kind,"名称")
            if ok and name.strip():
                key=uid()
                self.p["assets"][key]=asset(kind,name.strip(),"")
                self.changed()
                self.refresh()
                self.asset_select.setCurrentIndex(self.asset_select.findData(key))

    def unlocked(self):
        a=self.current("asset")
        if not a or a["locked"]:
            self.status.setText("请先选择资产并解除锁定。")
            return
        return a

    def restore(self):
        a=self.unlocked()
        file=self.versions.currentData()
        if a and file:
            a["file"]=file
            self.invalidate(self.asset_select.currentData())
            self.changed()
            self.refresh()

    def reference(self):
        a=self.unlocked()
        if not a:
            return
        path,_=QFileDialog.getOpenFileName(self,"导入参考图","","图片 (*.jpg *.jpeg *.png *.webp)")
        if path:
            file="ref_"+uid()+".jpg"
            put_img(self.folder/file,read_img(Path(path)))
            a["versions"].append(file)
            a.update(ref=file,file=file)
            self.invalidate(self.asset_select.currentData())
            self.changed()
            self.refresh()
            self.status.setText("参考图已作为当前定稿，可直接使用或点击重绘。")

    def unref(self):
        a=self.unlocked()
        if a:
            a["ref"]=""
            self.changed()
            self.status.setText("已移除重绘参考，定稿可在版本列表中切换。")

    def audio_file(self,k,remove=False):
        target=self.p if k=="music" else self.current("shots")
        if not target:
            self.status.setText("请在左侧选择镜头")
            return
        name=""
        if not remove:
            path,_=QFileDialog.getOpenFileName(self,"导入有权使用的音频","","音频 (*.wav *.mp3 *.m4a *.flac *.ogg)")
            if not path:
                return
            name=k+"_"+uid()+Path(path).suffix
            shutil.copyfile(path,self.folder/name)
        target[k]=name
        getattr(self,k+"_label").setText(name or "未导入")
        self.changed()

    def open_media(self,file):
        if not self.folder or not (self.folder/file).exists():
            self.status.setText("请先创建项目或生成文件。")
            return
        os.startfile(self.folder/file)

    def play(self):
        s=self.current("shots")
        if s and s["clip"]:
            self.open_media(s["clip"])
        else:
            self.status.setText("请先生成这一镜的视频。")

    def rewrite(self):
        c=self.current("chapters")
        if c:
            self.start("script",self.chapters.currentRow(),True)

    def redesign(self):
        if self.unlocked():
            self.start("design",self.asset_select.currentIndex(),True)

    def redo(self,stage):
        if self.current("shots"):
            self.start(stage,self.shots.currentRow(),True)

    def retry_failed(self):
        if self.p["failures"]:
            step=self.p["failures"][0][0]
            self.start(step,[i for k,i in self.p["failures"] if k==step])


    def start(self,step,only=None,redo=False):
        if self.worker:
            return
        if not self.p:
            self.from_text()
            if not self.p:
                return
        p=self.p
        dirty=[c for c in p["chapters"] if c.get("dirty")] if step in ("board","all") else []
        roles={"script":["script","summary"],"design":["person","scene","prop","image"],
               "video":["direct" if p["direct"] else "video"],"image":["image","scene"],
               "export":["voice"]}.get(step,[step])
        if step=="all":
            roles=[k for k in ROLES if k!=("video" if p["direct"] else "direct")]
        if not p["dub"] and "voice" in roles:
            roles.remove("voice")
        cfg=self.studio.cfg
        keys=self.studio.keys
        ids={route(cfg,self.settings,k)[0] for k in roles}
        names=services(cfg)
        if not ids.issubset(names):
            QMessageBox.warning(self,"供应商不可用","请重新选择原创模型。")
            return
        title=STEPS.get(step,"一键原创")
        msg=title+("  ·  重做选中项" if redo else "  ·  使用已有结果，继续未完成项")
        if dirty:
            msg+=f"\n剧本已修改，将替换 {len(dirty)} 段的分镜和手动分镜编辑。"
        if ids-{"local"}:
            msg+="\n\n可能向以下服务发送正文、台词或素材，调用可能收费。\n"+"\n".join(
                names[k]+" "+address(cfg,k) for k in ids-{"local"})
        if step=="all":
            msg+="\n\n粗估（按原创模型中的单价）\n"+self.cost.text()
        if (redo or dirty or step=="all" or ids-{"local"}) and not ask(self,msg+"\n\n继续吗？"):
            return
        if dirty or redo:
            save_json(self.folder/"重做前备份.json",p)
        if dirty:
            remove={c["id"] for c in dirty}
            p["shots"]=[s for s in p["shots"] if s["chapter"] not in remove]
            for c in dirty:
                c.update(dirty=False,board=False)
        if redo:
            if step=="script":
                c=p["chapters"][only]
                c.update(script="",cast=False,dirty=c["board"])
            elif step=="design":
                a=self.current("asset")
                a.update(file="",revision=a["revision"]+1)
                self.invalidate(self.asset_select.currentData())
            else:
                s=p["shots"][only]
                if step=="prompts":
                    s.update(still="",motion="")
                s["revision"]+=1
                clear_media(s,step!="video")
        if isinstance(only,int):
            only=[only]
        self.save()
        self.stage=step
        self.bar.setValue(0)
        self.status.setText("正在执行  ·  "+title)
        self.stop.show()
        self.stop.setEnabled(True)
        self.body.setEnabled(False)
        self.studio.setAcceptDrops(False)
        self.worker=Job(lambda report:Production(self.folder,p,cfg,keys,self.settings,report).run(step,only),keys.values())
        self.worker.progress.connect(self.progress)
        self.worker.finished.connect(self.finished)
        self.worker.start()

    def progress(self,text,n,*args):
        self.status.setText(text)
        self.bar.setValue(n)

    def pause(self):
        self.stop.setEnabled(False)
        self.worker.requestInterruption()
        self.status.setText("等待当前请求完成后暂停…")

    def finished(self):
        job=self.worker
        self.worker=None
        self.stop.hide()
        self.body.setEnabled(True)
        self.studio.setAcceptDrops(True)
        self.save()
        self.refresh()
        if job.error:
            self.status.setText(job.error[:115])
            if not job.paused:
                QMessageBox.warning(self,"任务未完成",job.error)
        else:
            self.tabs.setCurrentIndex({"script":0,"cast":1,"design":1,"voice":3}.get(self.stage,2))
            self.status.setText("已完成  ·  "+(job.result or STEPS.get(self.stage,"原创制作")))
        job.deleteLater()
