"""Novel workspace. The remake workspace stays mounted while the user switches modes."""
import json
import os
import shutil
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QWidget,QDialog,QVBoxLayout,QHBoxLayout,QFormLayout,QLabel,
    QComboBox,QPlainTextEdit,QCheckBox,QListWidget,QListWidgetItem,QLineEdit,QSpinBox,QDoubleSpinBox,
    QScrollArea,QFrame,QFileDialog,QMessageBox,QInputDialog,QSizePolicy,QStackedWidget,QProgressBar)
from flow_ui import FlowBar,Guidance,check_step
from original_flow import PAGES,PAGE,PURPOSE,SHORT,prerequisite,progress as stage_progress
from widgets import button,combo,label,row,Job,Preview
from media import STYLES,read_img,put_img,save_json
from original import (STEPS,ROLES,TEXT,PRICES,Production,uid,new_project,load_project,read_novel,
                      route,base,asset,clear_media,arrange,estimate,dialogue,windows_voice,present)
from routing import ASSETS,services,model_list,protocol,supported,selection,api_base,address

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
    return check_step(parent,"确认操作",text,"确认继续","取消")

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
        box.addRow(label("按待处理项和已有台词粗估，未拆镜章节按 4 镜、20 秒、70 字计，资产按每段 3 张计。缓存、重试和平台计费规则会影响实际金额，单价为 0 视为未填，只合计已填写的项目。"))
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
        self.failed_stage=None
        self.header=QWidget()
        box.addWidget(self.header)
        main=QHBoxLayout(self.header)
        main.setContentsMargins(4,0,4,0)
        badge=label("  ●  AI 原创  ")
        badge.setStyleSheet("background:#443779;color:#eeeaff;border-radius:7px;padding:9px;font-weight:bold")
        main.addLayout(row(label("映绘  /  SendVideo","brand"),button("AI 翻拍",self.back),badge,None,
                           button("打开原创项目",self.open_project),button("导入小说",self.choose,True),
                           button("引擎设置",self.engines),button("原创模型",self.models)))
        self.nav=FlowBar(self.go,PAGES)
        box.addWidget(self.nav)
        self.guide=Guidance()
        self.open_hint=button("打开原创项目",lambda:self.open_project())
        self.guide.layout().insertWidget(3,self.open_hint)
        box.addWidget(self.guide)
        self.body=QWidget()
        content=QHBoxLayout(self.body)
        content.setContentsMargins(4,0,4,0)
        box.addWidget(self.body,1)
        left=QWidget()
        left.setFixedWidth(206)
        rail=QVBoxLayout(left)
        rail.setContentsMargins(0,0,4,0)
        self.chapters=QListWidget()
        self.shots=QListWidget()
        rail.addWidget(label("章节   /   长文分段","heading"))
        self.no_chapters=self.placeholder("暂无章节","导入小说后自动分段","导入小说",self.choose)
        rail.addWidget(self.no_chapters,2)
        rail.addWidget(self.chapters,2)
        rail.addWidget(label("分镜时间线","heading"))
        self.no_shots=self.placeholder("暂无分镜","根据剧本生成，或手动新增","查看分镜",lambda:self.arrange("新增") if self.p else self.go(2))
        rail.addWidget(self.no_shots,3)
        rail.addWidget(self.shots,3)
        self.shot_tools=QWidget()
        tools=QVBoxLayout(self.shot_tools)
        tools.setContentsMargins(0,0,0,0)
        for group in (("新增","拆分","删除"),("上移","合并下镜","下移")):
            tools.addLayout(row(*(button(t,lambda t=t:self.arrange(t)) for t in group)))
        rail.addWidget(self.shot_tools)
        self.open_directory=button("项目目录",lambda:self.open_media(""))
        rail.addWidget(self.open_directory)
        content.addWidget(left)
        self.tabs=QStackedWidget()
        self.empty={}
        content.addWidget(self.tabs,1)
        def page(title):
            w=QWidget()
            layout=QVBoxLayout(w)
            layout.setContentsMargins(6,8,6,2)
            i=self.tabs.count()
            if i in (1,2):
                wrapper=QStackedWidget()
                manual=self.add_asset if i==1 else lambda:self.arrange("新增")
                empty=self.placeholder("暂无原创资产" if i==1 else "暂无分镜",
                    "根据剧本提取人物、场景和道具，再绘制设定图。" if i==1 else "根据剧本和资产设计镜头，再编写首帧和视频提示词。",
                    "",lambda:self.empty_action(i))
                self.empty[i]=empty
                empty.layout().insertLayout(empty.layout().count()-1,row(None,
                    button("手动添加资产" if i==1 else "手动新增分镜",manual),
                    button("查看剧本" if i==1 else "查看资产库",lambda:self.go(i-1)),None))
                wrapper.addWidget(empty)
                wrapper.addWidget(scroll(w))
                self.tabs.addWidget(wrapper)
            else:
                self.tabs.addWidget(scroll(w))
            return layout
        book=page("小说与剧本")
        book.addLayout(row(label("原文","heading"),None,button("粘贴新小说",self.paste)))
        self.source=editor("拖入 TXT、MD 或 DOCX 小说，也可以直接粘贴正文。\n\n系统会按章节分段，保留前情摘要。")
        book.addWidget(self.source,2)
        self.create=button("导入小说",self.primary_action,True)
        self.create.setToolTip("只在本地识别章节并创建项目，不调用模型")
        book.addWidget(self.create)
        self.summary=editor("本段摘要与人物关系",64)
        book.addWidget(self.summary)
        self.rewrite_btn=button("重写本段",self.rewrite)
        book.addLayout(row(label("剧本   /   可直接编辑","heading"),None,self.rewrite_btn))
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
        self.voice_hint=label("还没有分镜，可先设置旁白音色。生成分镜后可为各角色配音并制作字幕。")
        audio.addWidget(self.voice_hint)
        self.voice_links=QWidget()
        links=row(button("设置旁白音色",self.narrator),button("查看角色",lambda:self.go(1)),
                  button("前往分镜",lambda:self.go(2)),None)
        links.setContentsMargins(0,0,0,0)
        self.voice_links.setLayout(links)
        audio.addWidget(self.voice_links)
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
        self.step_title=label("制作流程","heading")
        side.addWidget(self.step_title)
        self.actions={}
        for i,(stage,title) in enumerate(STEPS.items(),1):
            b=button("",lambda k=stage:self.start(k))
            b.setCursor(Qt.PointingHandCursor)
            b.caption=QLabel(f"{i:02}   {title}")
            b.detail=QLabel()
            for part in (b.caption,b.detail):
                part.setAttribute(Qt.WA_TransparentForMouseEvents)
            line=row(b.caption,None,b.detail)
            line.setContentsMargins(9,0,9,0)
            b.setLayout(line)
            self.actions[stage]=b
            side.addWidget(b)
        self.cost=label("")
        side.addWidget(self.cost)
        self.one_click=button("一键原创  /  继续制作",lambda:self.start("all"),True)
        self.one_click.setToolTip("确认后按顺序处理未完成的内容，云端调用可能收费")
        self.retry=button("重试失败项",self.retry_failed)
        self.output=button("播放成片",lambda:self.open_media(self.p["output"]))
        side.addStretch()
        self.right=scroll(panel)
        self.right.setFixedWidth(285)
        controls=QVBoxLayout()
        controls.setSpacing(5)
        controls.addWidget(self.right,1)
        controls.addWidget(self.retry)
        controls.addWidget(self.output)
        controls.addWidget(self.one_click)
        content.addLayout(controls)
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
        self.shots.itemClicked.connect(lambda _:self.go(2) if self.tabs.currentIndex()!=3 else None)
        self.asset_select.currentIndexChanged.connect(self.show_asset)
        self.speaker.currentTextChanged.connect(self.show_voice)
        self.versions.currentIndexChanged.connect(self.show_version)
        self.tabs.currentChanged.connect(self.tab_changed)
        self.source.textChanged.connect(self.source_changed)
        for key in ("summary","script","name","desc","action","speech","still","motion","negative","extra"):
            getattr(self,key).textChanged.connect(lambda *_,k=key:self.edit(k))
        for key in ("dub","subtitles","sheet","lock"):
            getattr(self,key).toggled.connect(lambda *_,k=key:self.edit(k))
        for key in ("style","ratio","quality","direct"):
            getattr(self,key).currentIndexChanged.connect(lambda *_,k=key:self.edit(k))
        for key in ("music_volume","fx_volume","seconds"):
            getattr(self,key).valueChanged.connect(lambda *_,k=key:self.edit(k))
        self.refresh()

    def placeholder(self,title,detail,action,fn):
        panel=QFrame()
        panel.setObjectName("emptyPanel")
        panel.setStyleSheet("QFrame#emptyPanel{background:#1b202c;border:1px solid #343b4e;border-radius:9px} QLabel{background:transparent}")
        layout=QVBoxLayout(panel)
        layout.addStretch()
        for text,style in ((title,"heading"),(detail,"hint")):
            line=label(text,style)
            line.setAlignment(Qt.AlignCenter)
            layout.addWidget(line)
        panel.action=button(action,fn,not action)
        layout.addWidget(panel.action,0,Qt.AlignCenter)
        layout.addStretch()
        return panel

    def narrator(self):
        self.speaker.setCurrentIndex(0)
        self.voice.setFocus()
        self.voice.showPopup()

    def engines(self):
        self.studio.settings()
        self.guide.hide()
        self.update_flow()

    def source_changed(self):
        if not self.p and not self.loading:
            self.guide.hide()
            self.create.setText("识别章节并创建项目" if self.source.toPlainText().strip() else "选择小说文件")
            self.update_flow()

    def hint(self,text,*actions):
        self.open_hint.hide()
        self.guide.show_hint(text,*actions)

    def need_project(self,index):
        if self.source.toPlainText().strip():
            self.hint("已填写正文，先在本地创建项目即可"+PURPOSE[index]+"。" if index else "已填写正文，请先在本地创建项目。",
                      "识别章节并创建项目",self.from_text)
        else:
            text="请先创建原创项目，再"+PURPOSE[index]+"。" if index else "请先导入小说或粘贴正文，在本地创建项目。"
            self.hint(text,"导入小说",lambda:self.choose(),"粘贴正文",lambda:self.paste())
            self.open_hint.show()

    def go(self,index):
        self.nav.items[index].setChecked(index==self.tabs.currentIndex())
        if self.worker:
            self.hint("正在"+SHORT[self.active]+"，任务完成或暂停后可以切换页面。")
        elif not self.p and index:
            self.need_project(index)
        else:
            self.guide.hide()
            self.tabs.setCurrentIndex(index)

    def primary_action(self):
        if not self.p:
            self.from_text()
        elif self.recommended in ("script","cast"):
            self.start(self.recommended)
        else:
            self.go(PAGE.get(self.recommended,2))

    def empty_step(self,index):
        if any(not c["script"].strip() for c in self.p["chapters"]):
            return "script"
        return "cast" if index==1 or not self.p["assets"] else "board"

    def empty_action(self,index):
        step=self.empty_step(index)
        issue=self.config_problem(self.routes_for(step))
        if issue:
            issue[2]()
        else:
            self.start(step)

    def routes_for(self,step,only=None):
        p=self.p
        if step=="all":
            roles=set(ROLES)-{"video" if p["direct"] else "direct"}
            if p["direct"] and not any(a["ref"] and route(self.studio.cfg,self.settings,ASSETS[a["kind"]])[0]=="local"
                                       for a in p["assets"].values()):
                roles.discard("image")
        elif step=="design":
            roles=set()
            for i,a in enumerate(p["assets"].values()):
                if only is None or i in only:
                    role=ASSETS[a["kind"]]
                    if a["ref"] and route(self.studio.cfg,self.settings,role)[0]=="local":
                        role="image"
                    roles.add(role)
        elif step=="image":
            roles={"image" if s["assets"] else "scene" for i,s in enumerate(p["shots"]) if only is None or i in only}
        else:
            roles={"script":{"script","summary"},"video":{"direct" if p["direct"] else "video"},
                   "export":{"voice"}}.get(step,{step})
        if not p["dub"] or (step in ("voice","export") and not any(s["speech"].strip() for s in p["shots"])):
            roles.discard("voice")
        return [route(self.studio.cfg,self.settings,k) for k in sorted(roles)]

    def config_problem(self,routes):
        names=services(self.studio.cfg)
        if any(k not in names or not model for k,model in routes):
            return "请补全供应商和模型 ID。","配置原创模型",self.models
        try:
            for k,model in routes:
                if k not in ("cloud","ark","local"):
                    api_base(address(self.studio.cfg,k))
        except ValueError:
            return "请检查自定义供应商的 API 地址。","引擎设置",self.engines
        missing={names[k] for k,model in routes if k in ("cloud","ark") and not self.studio.keys.get(k,"").strip()}
        if missing:
            return "请先填写 "+"、".join(sorted(missing))+" 的 API Key。","引擎设置",self.engines

    def update_flow(self):
        if self.loading or self.worker:
            return
        p=self.p
        if not p:
            ready=bool(self.source.toPlainText().strip())
            self.page_states=[("next","待创建" if ready else "待导入","在本地创建项目，无需调用模型")]
            self.page_states.extend(("locked","待创建","创建项目后可"+text) for text in PURPOSE[1:])
            self.nav.paint_steps(0,self.page_states,0)
            for k in STEPS:
                self.paint_stage(k,"locked","待创建","请先导入小说或粘贴正文，创建原创项目")
            return
        states=stage_progress(p,self.folder)
        if self.failed_stage and states[self.failed_stage][0] not in ("error","skip"):
            states[self.failed_stage]=("error","任务失败")
        self.cost.setText(estimate(p,self.settings.get("prices",{}),self.folder))
        self.cost.setToolTip("按原创模型中填写的单价粗估。未拆镜每段约 4 镜、20 秒、70 字。缓存和重试会影响实际账单。")
        total=sum(tag!="skip" for tag,_ in states.values())
        done=sum(tag=="done" for tag,_ in states.values())
        self.step_title.setText(f"制作流程     {done} / {total} 步")
        target=next((k for k,(tag,_) in states.items() if tag=="error"),None)
        target=target or next((k for k,(tag,_) in states.items() if tag in ("next","warn")),None)
        self.recommended=target
        for k,(tag,detail) in states.items():
            reason=prerequisite(p,self.folder,k)
            routes=self.routes_for(k)
            notice="可能调用云端模型并收费" if any(key!="local" for key,_ in routes) else "在本机处理"
            self.paint_stage(k,tag,detail,(reason[0] if reason else STEPS[k])+" · "+notice)
        if target in ("script","cast"):
            self.create.setText("下一步  ·  "+SHORT[target])
            self.create.setToolTip(self.actions[target].toolTip())
        else:
            self.create.setText("前往"+PAGES[PAGE.get(target,2)])
            self.create.setToolTip("查看工作台，不调用模型")
        self.page_states=[]
        for i,focus in enumerate(("script","design","video","voice")):
            group=[k for k in STEPS if PAGE[k]==i]
            state=next((tag for tag in ("error","warn","next") if any(states[k][0]==tag for k in group)),None)
            tag,detail=states[focus]
            if i==2 and states["export"][0]=="done":
                detail="已导出"
            elif i==2 and not p["shots"]:
                detail="待生成"
            elif i==1 and not p["assets"]:
                detail="待提取"
            elif i==3 and not p["shots"]:
                detail="待配置"
            elif tag=="done" or "/" in detail:
                detail=("剧本 ","定稿 ","视频 ","配音 " if p["dub"] else "时长 ")[i]+detail
            if state in ("error","warn"):
                detail="存在失败项" if state=="error" else "待更新"
            tip="  ·  ".join(SHORT[k]+" "+states[k][1] for k in group)
            self.page_states.append((state or ("done" if tag=="done" else "idle"),detail,tip))
        self.nav.paint_steps(self.tabs.currentIndex(),self.page_states,PAGE.get(target))
        if not self.p["shots"]:
            self.no_shots.action.setText("手动新增分镜")
        for i,panel in self.empty.items():
            k=self.empty_step(i)
            issue=self.config_problem(self.routes_for(k))
            panel.action.setText(issue[1] if issue else SHORT[k])
            panel.action.setToolTip(issue[0] if issue else self.actions[k].toolTip())

    def paint_stage(self,k,tag,detail,tip):
        b=self.actions[k]
        if b.property("stageState")==tag and b.toolTip()==tip and b.accessibleName()==STEPS[k]+" "+detail:
            return
        b.setProperty("stageState",tag)
        b.setToolTip(tip)
        b.setAccessibleName(STEPS[k]+" "+detail)
        mark,color={"next":("→","#ccb6ff"),"done":("✓","#77e4bc"),"error":("!","#ff949e"),
            "busy":("●","#80caff"),"warn":("!","#ffc279"),"idle":("○","#bcc6df"),
            "locked":("","#9ba6bb"),"skip":("↷","#a8b0c4")}[tag]
        b.detail.setText((mark+" "+detail).strip())
        b.detail.setStyleSheet("color:"+color+";font-size:9pt")
        b.caption.setStyleSheet("color:#a4aec3" if tag in ("locked","skip") else "color:#eef0fa")
        border=color if tag in ("next","busy","error") else "#353d50"
        bg="#382e55" if tag=="next" else "#1e2330" if tag in ("skip","locked") else "#272f40"
        b.setStyleSheet(f"QPushButton{{background:{bg};border:1px solid {border};padding:5px 0}}"
                        "QPushButton:hover,QPushButton:focus{border-color:#b9a6ff} QLabel{background:transparent}")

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
                for s in self.p["shots"]:
                    s.pop("frames",None)
                self.changed()
            self.guide.hide()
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
        self.failed_stage=None
        self.guide.hide()
        self.bar.setValue(0)
        page,chapter,shot=(self.p.get(k,0) for k in ("last_page","last_chapter","last_shot"))
        self.loading=True
        self.tabs.setCurrentIndex(page if page in range(4) else 0)
        self.refresh(chapter,shot)
        self.status.setText(f"已打开  {folder.name}   ·   {len(self.p['chapters'])} 段   ·   自动保存")

    def save(self):
        self.timer.stop()
        if self.p and not self.worker:
            self.p.update(last_page=self.tabs.currentIndex(),last_chapter=self.chapters.currentRow(),last_shot=self.shots.currentRow())
            save_json(self.folder/"project.json",self.p)

    def changed(self):
        self.p["output"]=""
        self.output.hide()
        self.timer.start(450)
        self.update_flow()

    def current(self,kind):
        if not self.p:
            return
        if kind=="asset":
            return self.p["assets"].get(self.asset_select.currentData())
        index=getattr(self,kind).currentRow()
        if 0<=index<len(self.p[kind]):
            return self.p[kind][index]

    def refresh(self,idx=None,shot_idx=None):
        self.loading=True
        p=self.p
        self.rewrite_btn.setVisible(bool(p))
        self.shot_tools.setVisible(bool(p and p["shots"]))
        self.open_directory.setVisible(bool(p))
        self.no_chapters.setVisible(not p)
        self.chapters.setVisible(bool(p))
        self.no_shots.setVisible(not p or not p["shots"])
        self.shots.setVisible(bool(p and p["shots"]))
        self.source.setReadOnly(bool(p))
        for w in (self.summary,self.script):
            w.setEnabled(bool(p))
        self.output.setVisible(bool(p and p["output"] and (self.folder/p["output"]).is_file()))
        self.retry.setVisible(bool(p and (p["failures"] or self.failed_stage)))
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
            pos=self.chapters.currentRow()
            self.chapters.clear()
            self.chapters.addItems([("✓ " if c["script"] else "")+c["title"] for c in p["chapters"]])
            self.chapters.setCurrentRow(min(len(p["chapters"])-1,max(0,pos if idx is None else idx)))
            pos=self.shots.currentRow() if shot_idx is None else shot_idx
            self.shots.clear()
            titles={c["id"]:c["title"] for c in p["chapters"]}
            for i,s in enumerate(p["shots"]):
                self.shots.addItem("")
                self.shot_label(i)
                self.shots.item(i).setToolTip(titles[s["chapter"]]+" · "+s["action"])
            self.shots.setCurrentRow(min(max(0,pos),len(p["shots"])-1))
            prev=self.asset_select.currentData()
            self.asset_select.clear()
            for key,a in p["assets"].items():
                self.asset_select.addItem(a["kind"]+"  /  "+a["name"],key)
            self.asset_select.setCurrentIndex(max(0,self.asset_select.findData(prev)))
            self.music_label.setText(p["music"] or "未导入")
            for i,items in ((1,p["assets"]),(2,p["shots"])):
                self.tabs.widget(i).setCurrentIndex(int(bool(items)))
            self.voice_links.setVisible(not p["shots"])
            self.voice_hint.setVisible(not p["shots"])
        self.loading=False
        if p:
            self.show_chapter(False)
            self.show_asset()
            self.show_shot(False)
            self.tab_changed(self.tabs.currentIndex())
        else:
            self.source_changed()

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
        if switch is not False:
            self.tab_changed(0)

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

    def shot_label(self,i):
        s=self.p["shots"][i]
        mark="✓" if present(self.folder,s["clip"]) else "◐" if present(self.folder,s["frame"]) else "○"
        self.shots.item(i).setText(f"{mark}  {i+1:02}   {s['action'][:12] or '新镜头'}")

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
            self.tab_changed(self.tabs.currentIndex())

    def tab_changed(self,index):
        if not self.p or self.loading:
            return
        self.guide.hide()
        self.update_flow()
        self.timer.start(450)
        if index!=3:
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
            for s in self.p["shots"]:
                if any(who==self.speaker.currentText() for who,line in dialogue(s)):
                    s.pop("frames",None)
            self.changed()
            self.status.setText("已绑定 "+self.speaker.currentText()+" · "+self.voice.currentText())

    def invalidate(self,key):
        rows=[i for i,s in enumerate(self.p["shots"]) if key in s["assets"]]
        for i in rows:
            clear_media(self.p["shots"][i])
            self.shot_label(i)
        if self.shots.currentRow() in rows:
            self.picture(self.screen,"")
        if rows:
            affected="、".join(str(i+1) for i in rows[:8])+(" 等" if len(rows)>8 else "")
            media="视频" if self.p["direct"] else "首帧和视频"
            self.hint(f"资产已修改，第 {affected} 镜的{media}需更新，完成后请重新导出。","查看分镜",lambda:self.go(2))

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
                self.chapters.currentItem().setText(("✓ " if v.strip() else "")+c["title"])
                note="重新生成分镜会替换本段旧镜头及手动编辑。" if c["board"] else "请在生成分镜前核对资产。"
                self.hint("本段剧本已修改，需重新核对人物、场景和道具。"+note,"查看资产",lambda:self.go(1))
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
                self.shot_label(self.shots.currentRow())
                if not s["frame"]:
                    self.picture(self.screen,"")
            if k in ("speech","seconds"):
                s.pop("frames",None)
        else:
            self.p[k]=v
            if k=="dub":
                for s in self.p["shots"]:
                    s.pop("frames",None)
            if k in ("style","extra"):
                for a in self.p["assets"].values():
                    if not a["locked"]:
                        a["file"]=""
            if k in ("style","extra","ratio","direct","quality"):
                for i,s in enumerate(self.p["shots"]):
                    clear_media(s,k not in ("direct","quality"))
                    self.shot_label(i)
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
        if op=="删除" and not any(s["chapter"]==c["id"] for s in self.p["shots"]):
            c.update(board=False,dirty=False)
        if op in ("拆分","合并下镜"):
            for s in self.p["shots"][idx:idx+(2 if op=="拆分" else 1)]:
                s.pop("frames",None)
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
        elif self.failed_stage:
            self.start(self.failed_stage)

    def focus_stage(self,step):
        self.go(PAGE[step])
        self.actions[step].setFocus()
        self.right.ensureWidgetVisible(self.actions[step])

    def start(self,step,only=None,redo=False):
        if self.worker:
            return
        if not self.p:
            if step!="all" and (step!="script" or not self.source.toPlainText().strip()):
                self.need_project(PAGE[step])
                return
            self.from_text()
            if not self.p:
                return
        p=self.p
        rows=[only] if isinstance(only,int) else only
        problem=prerequisite(p,self.folder,step,rows)
        if problem:
            message,dest=problem
            self.hint(message,"前往"+SHORT[dest],lambda:self.focus_stage(dest))
            return
        dirty=[c for c in p["chapters"] if c.get("dirty")] if step in ("board","all") else []
        cfg=self.studio.cfg
        keys=self.studio.keys
        routes=self.routes_for(step,rows)
        issue=self.config_problem(routes)
        if issue:
            if issue[1]=="引擎设置":
                self.hint(*issue,"原创模型",self.models)
            else:
                self.hint(*issue)
            return
        ids={k for k,model in routes}
        names=services(cfg)
        title=STEPS.get(step,"一键原创")
        msg=title+("  ·  重做选中项" if redo else "  ·  使用已有结果，继续未完成项")
        if dirty:
            msg+=f"\n剧本已修改，将替换 {len(dirty)} 段的分镜和手动分镜编辑。"
        if ids-{"local"}:
            msg+="\n\n可能向以下服务发送正文、台词或素材，调用可能收费。\n"+"\n".join(
                names[k]+" "+address(cfg,k) for k in ids-{"local"})
        if step=="all":
            msg+="\n\n粗估（按原创模型中的单价）\n"+self.cost.text()
        outdated=step not in ("all","script","cast","design","board") and any(c.get("dirty") for c in p["chapters"])
        if outdated:
            msg+="\n剧本已改写，继续将使用现有分镜。需要更新时请先执行「生成分镜」。"
        if (redo or dirty or outdated or step=="all" or ids-{"local"}) and not ask(self,msg+"\n\n继续吗？"):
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
        self.save()
        self.stage=step
        self.bar.setValue(0)
        self.status.setText("正在执行  ·  "+title)
        self.stop.show()
        self.stop.setEnabled(True)
        self.header.setEnabled(False)
        self.body.setEnabled(False)
        self.guide.hide()
        self.failed_stage=None
        self.active="script" if step=="all" else step
        self.studio.setAcceptDrops(False)
        self.worker=Job(lambda report:Production(self.folder,p,cfg,keys,self.settings,report).run(step,rows),keys.values())
        self.worker.progress.connect(self.progress)
        self.worker.finished.connect(self.finished)
        self.progress("正在执行 · "+title,0)
        self.worker.start()

    def progress(self,text,n,*args):
        self.status.setText(text)
        if self.stage=="all":
            key=next((k for k,v in STEPS.items() if text.startswith(v+" · ")),None)
            if key and self.active!=key:
                self.paint_stage(self.active,"done","完成","处理完成")
                self.active=key
        detail=f"{n}%"
        self.paint_stage(self.active,"busy",detail,text)
        index=PAGE[self.active]
        states=list(self.page_states)
        states[index]=("busy",SHORT[self.active]+" "+detail,"任务完成或暂停后可以切换工作台")
        self.nav.paint_steps(self.tabs.currentIndex(),states,None)
        self.right.ensureWidgetVisible(self.actions[self.active])
        if self.stage=="all":
            order=[k for k in STEPS if k!="image" or not self.p["direct"]]
            n=int((100*order.index(self.active)+n)/len(order))
        self.bar.setValue(max(self.bar.value(),n))

    def pause(self):
        self.stop.setEnabled(False)
        self.worker.requestInterruption()
        self.status.setText("等待当前请求完成后暂停，已提交的云端任务可能继续计费。")

    def finished(self):
        job=self.worker
        self.worker=None
        self.stop.hide()
        self.header.setEnabled(True)
        self.body.setEnabled(True)
        self.guide.hide()
        self.failed_stage=self.active if job.error and not job.paused else None
        self.studio.setAcceptDrops(True)
        self.save()
        self.refresh()
        if job.error:
            self.status.setText(job.error[:115])
            if not job.paused:
                self.retry.show()
                self.hint(SHORT[self.failed_stage]+"未完成，请检查配置或重试。","重试失败项",self.retry_failed,"原创模型",self.models)
                QMessageBox.warning(self,"任务未完成",job.error)
        else:
            self.tabs.setCurrentIndex(PAGE.get(self.stage,2))
            self.status.setText("已完成  ·  "+(job.result or STEPS.get(self.stage,"原创制作")))
        job.deleteLater()
