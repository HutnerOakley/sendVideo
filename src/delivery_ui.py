"""Review, checks, packaging and version history for AI remakes."""
from copy import deepcopy
from datetime import datetime
import json
import os
from pathlib import Path
import re
import shutil
import time

from PySide6.QtCore import Qt,QTimer,QSize
from PySide6.QtGui import QColor,QIcon
from PySide6.QtWidgets import (QApplication,QWidget,QLabel,QLineEdit,QListWidget,QListWidgetItem,
    QStackedWidget,QSplitter,QVBoxLayout,QFormLayout,QGridLayout,QSizePolicy,QFileDialog,
    QInputDialog,QMessageBox,QTreeWidget,QTreeWidgetItem)
from widgets import label,button,row,combo
from panels import Form,scroll,check,number,confirm,checked,get_checked,pick
from media import FPS,save_json
from remake import inside,uid,upgrade
from board_ui import CSS,column
from shot_player import tabs
from final_player import FinalPlayer
from delivery import deliver,OUTPUTS,PRESETS,asset_files
from finishing import (profile,size_for,available,timeline_id,estimate,preflight,inspect_shots,
                       DEVICES)
from source_preview import stamp

LOCAL_JOBS=("快速预览","高清合成","导出素材包","离线滤镜","本地质检")

def summary_at(path):
    try:
        return json.loads((path/"素材清单.json").read_text("utf8"))
    except (OSError,ValueError):
        return {}

def movies(dest):
    if not dest:
        return []
    base=dest/"01_完整成片"
    return sorted((f for f in base.glob("*") if f.suffix.lower() in (".mp4",".mov") and f.is_file()),
                  key=lambda f:f.stem=="无声")

def short_size(n):
    return f"{n/2**30:.2f} GB" if n>=2**30 else f"{n/2**20:.1f} MB"

def compact():
    w=QLabel()
    w.setTextFormat(Qt.PlainText)
    w.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
    return w

class DeliveryDesk:
    def delivery_page(self):
        page=QWidget()
        page.setStyleSheet(CSS+"""
        QPushButton#preset{padding:6px 5px;background:#252b39}
        QPushButton#preset:checked{background:#493875;color:white;border:1px solid #ac92fb;font-weight:bold}
        QPushButton#primary{padding:6px 14px}
        QTreeWidget{background:#202533;border:1px solid #383e4f}
        """)
        self.pages.addWidget(page)
        layout=column(page)
        self.delivery_state=QLabel()
        self.overview=compact()
        self.overview.setStyleSheet("color:#c4ccdc")
        self.issues_btn=button("检查",lambda:self.review_tabs.setCurrentIndex(2))
        self.settings_toggle=button("导出设置",self.toggle_settings)
        header=row(self.delivery_state,self.overview,self.issues_btn,
                   button("全片分镜总览",self.open_board_grid),self.settings_toggle)
        header.setStretch(1,1)
        layout.addLayout(header)
        self.delivery_split=QSplitter()
        self.delivery_split.setChildrenCollapsible(False)
        layout.addWidget(self.delivery_split,1)
        left=QWidget()
        left.setMinimumWidth(480)
        box=column(left)
        self.review_tabs=tabs(["成片预览","原片对比","质量检查","历史版本"])
        self.review_tabs.currentChanged.connect(self.delivery_tab)
        self.version_label=compact()
        self.version_label.setStyleSheet("color:#c0afff")
        self.track_choice=combo([])
        self.track_choice.currentIndexChanged.connect(self.switch_movie)
        box.addLayout(row(self.review_tabs,self.version_label,self.track_choice))
        self.review_stack=QStackedWidget()
        box.addWidget(self.review_stack,1)
        self.player=FinalPlayer()
        self.player.edit.connect(self.edit_from_review)
        self.review_stack.addWidget(self.player)
        self.build_inspection()
        self.build_history()
        self.delivery_split.addWidget(left)
        self.build_settings()
        self.delivery_split.setSizes([910,360])
        self.delivery_split.setStretchFactor(0,1)
        self.delivery_split.setStretchFactor(1,0)
        self.export_result=compact()
        self.export_result.setStyleSheet("color:#83dbbd")
        self.show_files=button("打开目录",self.show_output)
        self.copy_path=button("复制路径",self.copy_destination)
        self.actual_list=button("查看成果",lambda:self.contents(True))
        self.external_play=button("外部播放",self.play_output)
        result=row(self.export_result,self.external_play,self.actual_list,self.copy_path,self.show_files)
        result.setStretch(0,1)
        layout.addLayout(result)
        self.auto_cut=check("自动预览",True)
        self.quick_btn=button("快速预览",lambda:self.render("快速预览"))
        self.hd_btn=button("高清合成",lambda:self.render("高清合成"))
        self.export_btn=button("一键导出",self.package,True)
        self.export_retry=button("重试",self.retry_export)
        self.export_retry.hide()
        layout.addLayout(row(button("← 返回分镜",lambda:self.nav.setCurrentIndex(2)),self.auto_cut,None,
            self.export_retry,self.quick_btn,self.hd_btn,button("素材清单",self.contents),self.export_btn))
        self.auto_timer=QTimer(self)
        self.auto_timer.setSingleShot(True)
        self.auto_timer.timeout.connect(self.auto_preview)
        self.auto_cut.toggled.connect(self.schedule_preview)
        self.active_record=None
        self.review_path=None
        self.delivery_id=""
        self.review_back=None
        self.export_attempt=None
        self.scan_id=None
        self.checked_report=[]
        self.delivery_mode=None
        self.progress_start=0
        self.displayed=None

    def build_inspection(self):
        page=QWidget()
        box=column(page)
        box.addWidget(label("本地检查可检查解码、时长、尺寸、黑帧、静止和跳变。AI 质检须另行确认，可能计费。双击问题返回对应分镜。"))
        self.inspections=QListWidget()
        self.inspections.setIconSize(QSize(78,46))
        self.inspections.itemDoubleClicked.connect(lambda item:self.edit_from_review(item.data(Qt.UserRole)))
        box.addWidget(self.inspections,1)
        box.addLayout(row(button("本地检查",self.inspect_local),button("AI 全片质检",self.inspect_ai),
            button("修复所选",self.repair_selected),button("忽略提示",self.ignore_alert)))
        box.addLayout(row(button("补全缺镜",self.fill_gaps),button("定位修改",self.edit_issue),None,button("重新显示提示",self.reset_alerts)))
        self.review_stack.addWidget(page)

    def build_history(self):
        page=QWidget()
        box=column(page)
        box.addWidget(label("双击播放所选版本。历史版本保留原始导出文件，选择「恢复快照」前会备份当前项目。"))
        self.versions=QListWidget()
        self.versions.setIconSize(QSize(105,64))
        self.versions.itemDoubleClicked.connect(lambda *_:self.view_record())
        box.addWidget(self.versions,1)
        box.addLayout(row(button("查看版本",self.view_record,True),button("与当前对比",self.compare_record),
                        button("打开目录",self.open_record),button("修改备注",self.annotate)))
        box.addLayout(row(button("恢复制作快照",self.restore_record),button("重新导出",self.export_record),None))
        self.review_stack.addWidget(page)

    def build_settings(self):
        side=QWidget()
        box=column(side)
        self.delivery_panel=scroll(side)
        self.delivery_panel.setMinimumWidth(316)
        self.delivery_split.addWidget(self.delivery_panel)
        box.addLayout(row(label("导出方案","heading"),None,button("我的预设",self.choose_profile),button("保存",self.save_profile)))
        grid=QGridLayout()
        self.preset_buttons={}
        for i,name in enumerate(PRESETS):
            b=button(name,lambda name=name:self.use_preset(name))
            b.setCheckable(True)
            b.setObjectName("preset")
            grid.addWidget(b,i//2,i%2)
            self.preset_buttons[name]=b
        box.addLayout(grid)
        self.plan_hint=label("")
        box.addWidget(self.plan_hint)
        self.scope_out=combo(["完整时间线","已就绪视频","第三步勾选","指定分镜","连续区间"])
        self.scope_out.currentIndexChanged.connect(self.scope_changed)
        self.choose_scope=button("选择",self.pick_range)
        box.addLayout(row(QLabel("范围"),self.scope_out,self.choose_scope))
        self.video_options={}
        def field(k,items):
            w=combo(items)
            self.video_options[k]=w
            w.currentIndexChanged.connect(self.update_estimate)
            return w
        box.addWidget(label("视频与声音","heading"))
        form=QFormLayout()
        form.setVerticalSpacing(5)
        form.addRow("画幅 / 画质",row(field("ratio",["跟随项目","16:9","9:16","1:1","4:3"]),
                                    field("quality",["跟随项目","720P","1080P","2K","4K"])))
        form.addRow("格式 / 帧率",row(field("format",["MP4","MOV"]),field("fps",[f"{n} FPS" for n in (24,25,30,50,60)])))
        form.addRow("画面适配",field("fit",["跟随项目","模糊背景","完整留边","居中裁剪"]))
        self.audio_mode=combo(["保留原声","无声视频","外部音频"])
        self.audio_mode.currentIndexChanged.connect(self.audio_changed)
        self.volume_out=number(100,200)
        self.volume_out.setSuffix(" %")
        form.addRow("成片声音",row(self.audio_mode,self.volume_out))
        box.addLayout(form)
        self.audio_file=button("选择音频文件",self.choose_audio)
        box.addWidget(self.audio_file)
        self.audio_file.hide()
        self.advanced_out=QWidget()
        advanced=QFormLayout(self.advanced_out)
        advanced.setContentsMargins(0,0,0,0)
        advanced.addRow("视频编码",field("codec",["H.264","H.265"]))
        advanced.addRow("编码设备",field("encoder",["自动","CPU",*DEVICES]))
        advanced.addRow("画质",field("level",["高清","标准","高质量"]))
        self.mbps=number(0,200)
        self.mbps.setSpecialValueText("自动")
        self.mbps.setSuffix(" Mbps")
        self.mbps.valueChanged.connect(self.update_estimate)
        advanced.addRow("视频码率",self.mbps)
        advanced.addRow("AAC 48 kHz",field("aac",["192 kbps","256 kbps","320 kbps"]))
        advanced.addRow(label("高分辨率仅放大，高帧率采用重复帧转换。硬件不支持时回退 CPU。外部音频从首秒起匹配，超出截断，不足补静音。"))
        self.advanced_out.hide()
        self.expand_encoding=button("展开高级编码设置",self.toggle_encoding)
        box.addWidget(self.expand_encoding)
        box.addWidget(self.advanced_out)
        box.addWidget(label("后期素材","heading"))
        self.outputs={k:check(v) for k,v in OUTPUTS.items()}
        self.outputs["full"].setText("带声成片")
        grid=QGridLayout()
        for i,(k,w) in enumerate(self.outputs.items()):
            w.clicked.connect(lambda _,k=k:self.manual_output(k))
            grid.addWidget(w,i//2,i%2)
        self.zip_out=check("附加 ZIP")
        grid.addWidget(self.zip_out,4,1)
        box.addLayout(grid)
        self.cover_choice=button("封面 · 默认首帧",self.choose_cover)
        box.addWidget(self.cover_choice)
        box.addWidget(label("保存位置","heading"))
        self.export_name=QLineEdit()
        self.export_name.setPlaceholderText("导出文件夹名称")
        self.export_dir=QLineEdit()
        self.export_dir.setPlaceholderText("导出目录")
        box.addWidget(self.export_name)
        box.addLayout(row(self.export_dir,button("浏览",self.destination)))
        self.estimate_label=label("")
        self.estimate_label.setStyleSheet("color:#c3b2fa")
        box.addWidget(self.estimate_label)
        box.addStretch()

    def adapt_delivery(self):
        small=self.width()<1060
        if self.delivery_mode!=small:
            self.delivery_mode=small
            self.settings_toggle.setText("导出设置")
            self.settings_toggle.setVisible(small)
            self.delivery_panel.setVisible(not small)
            self.delivery_split.widget(0).show()
        if self.height()<600 and not self.player.track.isHidden():
            self.player.fold_track()

    def toggle_settings(self):
        show=self.delivery_panel.isHidden()
        self.delivery_panel.setVisible(show)
        self.delivery_split.widget(0).setVisible(not show)
        self.settings_toggle.setText("成片预览" if show else "导出设置")

    def toggle_encoding(self):
        show=self.advanced_out.isHidden()
        self.advanced_out.setVisible(show)
        self.expand_encoding.setText("收起高级编码设置" if show else "展开高级编码设置")

    def reset_delivery(self):
        self.auto_timer.stop()
        self.player.clear()
        self.displayed=self.review_path=self.review_back=self.active_record=self.export_attempt=None
        self.export_retry.hide()
        self.checked_report=[]
        self.scan_id=None
        self.picked_ids=[]
        self.ext_sound=""
        self.cover_file=""
        self.auto_signature=None
        self.export_dir.setText(str(self.folder))
        self.export_name.setText(self.next_name())
        self.scope_out.setCurrentIndex(0)
        self.choose_scope.setEnabled(False)
        self.review_tabs.setCurrentIndex(0)
        for w in self.video_options.values():
            w.setCurrentIndex(0)
        self.volume_out.setValue(100)
        self.mbps.setValue(0)
        self.zip_out.setChecked(False)
        self.cover_choice.setText("封面 · 默认首帧")
        self.audio_file.setText("选择音频文件")
        self.use_preset("剪映后期")
        self.player.compare_to(False)
        self.player.timeline.zoom=1

    def next_name(self):
        base=Path(self.p["original"]).stem[:46] or "翻拍"
        return f"{base}_V{len(self.p.get('exports',[]))+1:03}"

    def use_preset(self,name):
        for k,b in self.preset_buttons.items():
            b.setChecked(k==name)
        self.plan_hint.setText({"直接发布":"导出一条完整视频。","剪映后期":"审阅版、无声版、独立分镜及时间线音频。",
            "完整素材":"包含资产设定、提示词、封面和分镜表。","自定义":"勾选需要的内容，可单独导出已有资料。"}[name])
        if name!="自定义":
            for k,w in self.outputs.items():
                w.setChecked(k in PRESETS[name])
            self.audio_mode.setCurrentIndex(0)
        self.update_estimate()

    def manual_output(self,k):
        self.use_preset("自定义")
        if k=="full" and self.outputs[k].isChecked() and self.audio_mode.currentIndex()==1:
            self.audio_mode.setCurrentIndex(0)
        self.update_estimate()

    def audio_changed(self,i):
        self.audio_file.setVisible(i==2)
        self.volume_out.setEnabled(i!=1)
        self.outputs["full"].setChecked(i!=1)
        if i==1:
            self.outputs["mute"].setChecked(True)
        self.update_estimate()

    def choose_audio(self):
        path,_=QFileDialog.getOpenFileName(self,"选择外部音频","","音频 (*.wav *.mp3 *.m4a *.aac *.flac)")
        if path:
            self.ext_sound=path
            self.audio_file.setText(Path(path).name[:25])
            self.audio_file.setToolTip(path)

    def choose_cover(self):
        choice=pick(self,"成片封面",{0:"使用当前播放画面",1:"上传图片",2:"使用首帧"})
        if choice is None:
            return
        if choice==0:
            if not self.player.path or self.player.screen.primary.isNull():
                raise ValueError("请先播放成片并暂停在所需画面")
            path=self.folder/("cover_"+uid()+".png")
            if not self.player.screen.primary.save(str(path)):
                raise ValueError("封面保存失败")
            self.cover_file=str(path)
        elif choice==1:
            path,_=QFileDialog.getOpenFileName(self,"封面","","图片 (*.jpg *.jpeg *.png *.webp)")
            if not path:
                return
            self.cover_file=path
        else:
            self.cover_file=""
        self.cover_choice.setText(["封面 · 当前画面","封面 · 自选图片","封面 · 默认首帧"][choice])
        self.outputs["cover"].setChecked(True)
        self.manual_output("cover")

    def scope_changed(self,i):
        self.choose_scope.setEnabled(i>=3)
        self.picked_ids=[]
        self.update_estimate()

    def pick_range(self):
        shots=self.p["shots"]
        d=Form(self,"选择导出镜头","应用",(560,510))
        if self.scope_out.currentIndex()==4:
            a,b=number(1,len(shots),1),number(len(shots),len(shots),1)
            d.add("开始镜号",a)
            d.add("结束镜号",b)
            if not d.exec():
                return
            if b.value()<a.value():
                raise ValueError("结束镜号不能小于开始镜号")
            self.picked_ids=[s["id"] for s in shots[a.value()-1:b.value()]]
        else:
            w=checked({s["id"]:f"{i+1:03}    {s['action'][:35]}" for i,s in enumerate(shots)},self.picked_ids)
            w.setMinimumHeight(285)
            d.add(w)
            if not d.exec():
                return
            self.picked_ids=get_checked(w)
        self.update_estimate()

    def output_rows(self):
        mode=self.scope_out.currentIndex()
        shots=self.p["shots"]
        if mode==0:
            return list(range(len(shots)))
        if mode==1:
            return [i for i,s in enumerate(shots) if available(self.folder,s)]
        ids=self.checked_ids if mode==2 else self.picked_ids
        return [i for i,s in enumerate(shots) if s["id"] in ids]

    def export_config(self,project=None):
        values={k:w.currentText() for k,w in self.video_options.items() if w.currentIndex() or k not in ("fit","quality","ratio")}
        for key in ("fps","aac"):
            values[key]=int(values[key].split()[0])
        values.update(volume=self.volume_out.value(),mbps=self.mbps.value(),cover=self.cover_file,
                      external=self.ext_sound if self.audio_mode.currentIndex()==2 else "",zip=self.zip_out.isChecked())
        return profile(project or self.p,values)

    def export_options(self):
        return [k for k,w in self.outputs.items() if w.isChecked()]

    def save_profile(self):
        name,ok=QInputDialog.getText(self,"保存导出预设","预设名称")
        if not ok or not name.strip():
            return
        saved=self.opts.setdefault("export_presets",{})
        if name in saved and not confirm(self,"替换同名预设？"):
            return
        saved[name]=dict(fields={k:w.currentIndex() for k,w in self.video_options.items()},options=self.export_options(),
                  volume=self.volume_out.value(),mbps=self.mbps.value(),audio=self.audio_mode.currentIndex(),zip=self.zip_out.isChecked())
        save_json(self.options_file,self.opts)
        self.status.setText("导出预设已保存")

    def choose_profile(self):
        saved=self.opts.get("export_presets",{})
        key=pick(self,"我的预设",{k:k for k in saved})
        if key:
            self.use_preset("自定义")
            data=saved[key]
            for k,i in data["fields"].items():
                self.video_options[k].setCurrentIndex(i)
            self.audio_mode.setCurrentIndex(data["audio"])
            self.volume_out.setValue(data["volume"])
            self.mbps.setValue(data["mbps"])
            self.zip_out.setChecked(data["zip"])
            for k,w in self.outputs.items():
                w.setChecked(k in data["options"])
            self.update_estimate()

    def update_estimate(self,*_):
        if not self.p or self.loading or not hasattr(self,"picked_ids"):
            return
        rows=self.output_rows()
        p=dict(self.p,shots=[self.p["shots"][i] for i in rows])
        cfg=self.export_config()
        w,h=size_for(cfg)
        amount=estimate(p,cfg,self.export_options())
        self.estimate_label.setText(f"{len(rows)} 镜   ·   {w} × {h}   ·   预估 {short_size(amount)}")
        self.export_btn.setEnabled(bool(rows and self.export_options()))
        self.export_btn.setText(f"导出 {len(rows)} 镜" if self.scope_out.currentIndex() else "一键导出")

    def open_board_grid(self):
        self.nav.setCurrentIndex(2)
        self.contact_sheet()

    def edit_from_review(self,key):
        i=next((j for j,s in enumerate(self.p["shots"]) if s["id"]==key),None)
        if i is None:
            self.status.setText("该版本的镜头已不在当前时间线中")
            return
        self.review_back=key
        self.nav.setCurrentIndex(2)
        self.jump_shot(i)
        self.view.setCurrentIndex(3 if self.shot().get("clip") else 0)

    def delivery_tab(self,i):
        self.player.media.pause()
        self.review_stack.setCurrentIndex(max(0,i-1))
        self.player.compare_to(i==1)
        if self.p and not self.loading:
            if i==2:
                self.refresh_checks()
            if i==3:
                self.history_rows()

    def overview_refresh(self):
        if self.pages.currentIndex()!=3 or self.loading or not self.p:
            return
        self.adapt_delivery()
        self.delivery_id=timeline_id(self.folder,self.p)
        shots=self.p["shots"]
        n=len(shots)
        ready=sum(available(self.folder,s) for s in shots)
        alerts=self.find_alerts()
        done=ready==n
        self.delivery_state.setText("✓ 分镜齐全" if done else f"缺少 {n-ready} 镜")
        self.delivery_state.setStyleSheet("font-weight:bold;padding:5px 11px;border-radius:6px;"+
             ("background:#1c403a;color:#81e1be" if done else "background:#493722;color:#ffcc89"))
        duration=sum(s["length"] for s in shots)/FPS
        audio="原片有声" if self.preview.media.hasAudio() else "原片无声或未连接"
        self.overview.setText(f"  视频 {ready} / {n} 镜     ·     {duration:.2f} 秒     ·     {self.p['ratio']}    {self.p['quality']}    {FPS} FPS     ·     {audio}")
        self.overview.setToolTip(self.overview.text())
        problems={shots[i]["id"] for i,_,_ in alerts}
        for shot in self.player.timeline.shots:
            shot["problem"]=shot["id"] in problems
        self.player.timeline.update()
        self.issues_btn.setText(f"待核对  {len(alerts)}" if alerts else "质量检查")
        self.issues_btn.setStyleSheet("color:#ffbf89" if alerts else "")
        self.quick_btn.setEnabled(done)
        self.hd_btn.setEnabled(done)
        self.update_estimate()
        if self.review_tabs.currentIndex()==2:
            self.refresh_checks()
        if self.review_tabs.currentIndex()==3:
            self.history_rows()
        records=self.p.get("exports",[])
        current=next((r for r in reversed(records) if r["timeline"]==self.delivery_id and
                      r["kind"] not in ("离线滤镜","试拍","局部导出") and movies(self.record_dir(r))),None)
        if current is None and self.output and movies(self.output):
            current=next((r for r in reversed(records) if self.record_dir(r)==self.output),None)
            if current is None:
                current=dict(path=str(self.output),kind="已有成片",timeline=self.delivery_id,version=0)
        if self.active_record and self.active_record.get("timeline")==self.delivery_id:
            current=self.active_record
        self.display_version(current)
        self.schedule_preview()

    def schedule_preview(self,*_):
        self.auto_timer.stop()
        if (self.p and not self.worker and self.pages.currentIndex()==3 and self.auto_cut.isChecked()
                and self.quick_btn.isEnabled() and not self.player.path and self.auto_signature!=self.delivery_id):
            self.auto_timer.start(1600)

    def auto_preview(self):
        if (not self.worker and self.p and self.pages.currentIndex()==3 and self.pages_stack.currentIndex()==0
                and self.review_tabs.currentIndex()==0 and not self.player.path and not QApplication.activeModalWidget()):
            self.auto_signature=self.delivery_id
            self.render("快速预览")

    def record_dir(self,record):
        path=Path(record["path"])
        return path if path.is_absolute() else inside(self.folder,path)

    def display_version(self,record,force=False):
        folder=self.record_dir(record) if record else None
        files=movies(folder)
        self.review_path=folder
        self.active_record=record
        old=bool(record and record.get("timeline")!=self.delivery_id)
        name=(f"V{record['version']:03} · "+record["kind"] if record else "当前时间线")
        if old:
            name+=" · 旧版"
        self.version_label.setText(name)
        self.version_label.setToolTip(name)
        self.track_choice.blockSignals(True)
        selected=self.track_choice.currentIndex() if self.displayed==(folder,self.delivery_id) else 0
        self.track_choice.clear()
        for f in files:
            self.track_choice.addItem(f.stem,str(f))
        self.track_choice.setCurrentIndex(max(0,selected))
        self.track_choice.blockSignals(False)
        self.track_choice.setVisible(len(files)>1)
        for w in (self.show_files,self.copy_path,self.actual_list):
            w.setVisible(bool(folder))
        self.external_play.setVisible(bool(files))
        if self.displayed!=(folder,self.delivery_id) or force or self.review_back or bool(files)!=bool(self.player.path):
            self.displayed=(folder,self.delivery_id)
            self.switch_movie()
        if folder:
            info=summary_at(folder)
            size=sum(info.get("files",{}).values())
            dimensions=" × ".join(map(str,info.get("size",[])))
            if files and dimensions:
                name+=f"   ·   {dimensions}   {info.get('fps',FPS)} FPS"
            text=f"{name}   ·   {short_size(size)}   ·   {info.get('codec','')}    {folder}"
        else:
            text="旧版已保留，可在历史版本查看。 " if self.p.get("exports") else ""
            text+="合成使用本地电脑，不调用 AI。" if self.quick_btn.isEnabled() else "缺镜时可选择「已就绪视频」或单独导出素材。"
        self.export_result.setText(self.export_result.fontMetrics().elidedText(text,Qt.ElideMiddle,max(185,self.width()-390)) if folder else text)
        self.export_result.setToolTip(text)

    def switch_movie(self,*_):
        if not self.p:
            return
        path=self.track_choice.currentData()
        info=summary_at(self.review_path) if self.review_path else {}
        if path and Path(path).stem=="无声":
            info["waveform"]=[]
        shots=deepcopy(info.get("shots") or self.p["shots"])
        errors={self.p["shots"][i]["id"] for i,_,_ in self.find_alerts()}
        for s in shots:
            s["problem"]=s["id"] in errors
        msg=""
        if not path:
            if self.review_path:
                msg="此版本仅有素材，点击「查看成果」浏览文件"
            elif self.quick_btn.isEnabled():
                msg="分镜已齐全，点击「快速预览」合成全片"
            else:
                msg="当前为分镜参考图\n补齐视频后可合成全片，或先导出已有素材"
        initial=0
        record=self.active_record
        if record:
            initial=record.get("position",0)
        if _ and self.player.path and path:
            initial=self.player.timeline.position
        if self.review_back and path:
            for j,s in enumerate(shots):
                if s["id"]==self.review_back:
                    initial=round(sum(x["length"] for x in shots[:j])*1000/FPS)
                    self.review_back=None
                    break
        self.player.load(self.folder,Path(path) if path else None,shots,info,msg,initial)

    def leave_delivery(self):
        self.auto_timer.stop()
        self.player.media.pause()
        self.player.release_peer()
        if self.active_record and self.player.path and self.p and not self.worker:
            self.active_record["position"]=self.player.timeline.position
            self.save()

    def play_output(self):
        files=movies(self.review_path or self.output)
        if files:
            path=self.track_choice.currentData()
            os.startfile(Path(path) if path and Path(path) in files else files[0])
        else:
            self.status.setText("请先合成完整视频或试拍。")

    def show_output(self):
        path=self.review_path or self.output
        if path and path.is_dir():
            os.startfile(path)
        else:
            self.status.setText("未找到导出目录")

    def copy_destination(self):
        if self.review_path:
            QApplication.clipboard().setText(str(self.review_path))
            self.status.setText("已复制路径")

    def destination(self):
        dest=QFileDialog.getExistingDirectory(self,"选择导出目录",self.export_dir.text())
        if dest:
            self.export_dir.setText(dest)

    def find_alerts(self):
        results=list(self.checked_report) if self.scan_id==self.delivery_id else []
        for i,s in enumerate(self.p["shots"]):
            if not available(self.folder,s):
                results.append((i,"缺少分镜视频",True))
                continue
            if s.get("failure"):
                results.append((i,"上次任务失败 · "+s["failure"],False))
            if not s.get("approved_clip"):
                results.append((i,"尚未确认视频",False))
            if s.get("qc") not in (None,"通过"):
                results.append((i,s["qc"],False))
            speed=sum(b-a for a,b in s["ranges"])/s["length"]
            if not s.get("silent") and (speed<.75 or speed>1.35):
                results.append((i,f"原声变速 {speed:.2f}×，建议试听",False))
        ignored=self.p.get("ignore_delivery",{})
        return [(i,t,b) for i,t,b in dict.fromkeys(results) if b or
                ignored.get(f"{self.p['shots'][i]['id']}|{t}")!=self.delivery_id]

    def refresh_checks(self):
        self.inspections.clear()
        for i,text,block in self.find_alerts():
            s=self.p["shots"][i]
            item=QListWidgetItem(self.thumb(s),f"第 {i+1:02} 镜   ·   "+("缺失或损坏" if block else "建议核对")+"\n"+text,self.inspections)
            item.setData(Qt.UserRole,s["id"])
            item.setData(Qt.UserRole+1,(i,text,block))
            item.setToolTip(text)
            item.setForeground(QColor("#ff9696" if block else "#f6c485"))
        self.inspections.setSelectionMode(QListWidget.ExtendedSelection)
        if not self.inspections.count():
            msg="本地检查未发现异常" if self.scan_id==self.delivery_id else "分镜文件齐全，可继续执行本地检查或 AI 质检"
            QListWidgetItem(msg,self.inspections)
        self.inspections.setCurrentRow(0)

    def inspect_local(self):
        def finish(result):
            self.scan_id=self.delivery_id
            self.checked_report=result
            self.overview_refresh()
            self.review_tabs.setCurrentIndex(2)
        self.start(lambda r:inspect_shots(self.folder,self.p,r),finish,"本地质检")

    def inspect_ai(self):
        rows=[i for i,s in enumerate(self.p["shots"]) if available(self.folder,s)]
        if rows:
            self.execute("audit",rows)
        else:
            self.status.setText("请先生成分镜视频")

    def edit_issue(self):
        item=self.inspections.currentItem()
        if item and item.data(Qt.UserRole):
            self.edit_from_review(item.data(Qt.UserRole))

    def repair_selected(self):
        rows=sorted({item.data(Qt.UserRole+1)[0] for item in self.inspections.selectedItems() if item.data(Qt.UserRole)})
        rows=[i for i in rows if not self.p["shots"][i]["locked"] and self.p["shots"][i].get("qc") not in (None,"通过")]
        if rows:
            self.execute("fix",rows)
        else:
            self.status.setText("请选择未锁定的 AI 质检异常镜头。其他提示可双击定位处理。")

    def fill_gaps(self):
        rows=[i for i,s in enumerate(self.p["shots"]) if not s["locked"] and not available(self.folder,s)]
        if rows:
            self.execute("video",rows,redo=True)
        else:
            self.status.setText("没有可补全的未锁定镜头")

    def ignore_alert(self):
        for item in self.inspections.selectedItems():
            if item.data(Qt.UserRole):
                i,t,block=item.data(Qt.UserRole+1)
                if not block:
                    self.p.setdefault("ignore_delivery",{})[item.data(Qt.UserRole)+"|"+t]=self.delivery_id
        self.save()
        self.overview_refresh()

    def reset_alerts(self):
        self.p.pop("ignore_delivery",None)
        self.save()
        self.overview_refresh()

    def history_rows(self):
        self.versions.clear()
        for record in reversed(self.p.get("exports",[])):
            folder=self.record_dir(record)
            info=summary_at(folder)
            items=info.get("shots",[])
            pic=QIcon()
            if items:
                name=items[0].get("frame") or f"{items[0]['source']}_1.jpg"
                pic=QIcon(str(inside(self.folder,name)))
            status="目录缺失" if not folder.is_dir() else "当前时间线" if record["timeline"]==self.delivery_id else "已过期"
            title=f"V{record['version']:03}   {record['kind']}   ·   {status}     {record.get('memo','')}"
            details=f"{record['time']}     {len(items)} 镜   ·   {info.get('seconds',0):.2f} 秒   ·   {short_size(sum(info.get('files',{}).values()))}"
            item=QListWidgetItem(pic,title+"\n"+details,self.versions)
            item.setData(Qt.UserRole,record["version"])
            item.setToolTip(str(folder))
        if self.versions.count():
            self.versions.setCurrentRow(0)
        else:
            self.versions.addItem("暂无记录，完成合成或导出后会自动保留版本")

    def selected_record(self):
        item=self.versions.currentItem()
        if item and item.data(Qt.UserRole):
            return next(r for r in self.p["exports"] if r["version"]==item.data(Qt.UserRole))
        raise ValueError("请先选择一个历史版本")

    def view_record(self):
        rec=self.selected_record()
        if not self.record_dir(rec).is_dir():
            raise ValueError("历史文件已移动或丢失")
        self.review_tabs.setCurrentIndex(0)
        self.display_version(rec,True)

    def open_record(self):
        path=self.record_dir(self.selected_record())
        if path.is_dir():
            os.startfile(path)
        else:
            raise ValueError("未找到该版本目录")

    def compare_record(self):
        rec=self.selected_record()
        peer=movies(self.record_dir(rec))
        if not self.player.path or not peer or self.player.path==peer[0]:
            raise ValueError("请先播放一个版本，再选择另一个带视频的版本进行对比")
        self.review_tabs.setCurrentIndex(1)
        self.player.compare_to(True,peer[0])

    def annotate(self):
        rec=self.selected_record()
        name,ok=QInputDialog.getText(self,"版本备注","名称或说明",text=rec.get("memo",""))
        if ok:
            rec["memo"]=name.strip()
            self.save()
            self.history_rows()

    def snapshot_data(self,rec):
        if not rec.get("snapshot"):
            raise ValueError("此版本没有制作快照")
        data=json.loads(inside(self.folder,rec["snapshot"]).read_text("utf8"))
        p=dict(self.p,**data)
        return upgrade(self.folder,p)

    def restore_record(self):
        rec=self.selected_record()
        p=self.snapshot_data(rec)
        if not confirm(self,"恢复该版本的整套分镜和资产设定？当前项目会先备份，历史文件和费用记录均保留。"):
            return
        self.save()
        backup=self.folder/("恢复前_"+uid()+".json")
        shutil.copyfile(self.folder/"project.json",backup)
        self.p=p
        p["output"]=""
        self.load(self.folder,p)
        self.nav.setCurrentIndex(3)
        self.status.setText("已恢复制作快照，原项目备份  "+str(backup))

    def export_record(self):
        rec=self.selected_record()
        p=self.snapshot_data(rec)
        indices=[i for i,s in enumerate(p["shots"]) if s["id"] in rec["ids"]]
        if indices and confirm(self,"使用该版本的制作快照和右侧当前设置重新导出？当前分镜保持不变。"):
            self.render("导出素材包",p,indices)

    def record_output(self,dest,kind,p,rows):
        folder=self.folder
        local=dest.is_relative_to(folder)
        records=self.p.setdefault("exports",[])
        data={k:p[k] for k in ("shots","assets","summary","script","relations","style","extra","quality","ratio","crop",
                                "custom_style","redesign","policy","mode","mask") if k in p}
        path=folder/"delivery_versions"/(uid()+".json")
        path.parent.mkdir(exist_ok=True)
        save_json(path,data)
        rec=dict(version=len(records)+1,path=str(dest.relative_to(folder) if local else dest),
                 timeline=timeline_id(folder,p),time=datetime.now().strftime("%Y-%m-%d %H:%M"),
                 kind=kind,ids=[p["shots"][i]["id"] for i in rows],snapshot=str(path.relative_to(folder)))
        records.append(rec)
        self.active_record=rec
        self.output=dest
        self.p["output"]=rec["path"] if local and kind not in ("局部导出","离线滤镜") and movies(dest) else ""
        self.save()
        self.output=dest
        self.export_name.setText(self.next_name())
        return rec

    def contents(self,actual=False):
        d=Form(self,"导出成果" if actual else "预计导出清单","关闭",(730,680))
        tree=QTreeWidget()
        tree.setHeaderLabels(["文件或目录","说明 / 大小"])
        tree.setColumnWidth(0,410)
        tree.setMinimumHeight(410)
        nodes={}
        def add(name,note=""):
            parts=name.split("/")
            node=tree
            for i,t in enumerate(parts):
                k="/".join(parts[:i+1])
                if k not in nodes:
                    nodes[k]=QTreeWidgetItem(node,[t,note if i==len(parts)-1 else ""])
                node=nodes[k]
        if actual and self.review_path:
            files=[v for v in self.review_path.rglob("*") if v.is_file()]
            for f in sorted(files):
                add(f.relative_to(self.review_path).as_posix(),short_size(f.stat().st_size))
            d.add(label(f"{len(files)} 个文件  ·  {short_size(sum(f.stat().st_size for f in files))}    {self.review_path}"))
        else:
            options=self.export_options()
            rows=self.output_rows()
            cfg=self.export_config()
            ext=cfg["format"].lower()
            if "full" in options:
                name="外部音频" if cfg["external"] else "带原声" if self.preview.media.hasAudio() else "无声"
                add("01_完整成片/"+name+"."+ext)
            if "mute" in options:
                add("01_完整成片/无声."+ext)
            for i in rows:
                s=self.p["shots"][i]
                if "shots" in options and available(self.folder,s):
                    add(f"02_独立分镜/{i+1:04}.{ext}",f"{s['length']/FPS:.2f} 秒")
                if "frames" in options and (available(self.folder,s,"frame") or available(self.folder,s)):
                    add(f"04_分镜首帧/{i+1:04}.png")
            if "audio" in options:
                add("03_原始音频/原始音频.wav","原片有音轨时")
                add("03_原始音频/时间线音频.wav","有可用音轨时")
            if "assets" in options:
                for k,a,base,files in asset_files(self.p):
                    add(base+"设定.txt")
                    for name,path in files:
                        if path:
                            add(base+name+".png")
            if "script" in options:
                for name in ("完整剧本.txt","分镜清单.xlsx","资产关联表.xlsx"):
                    add("08_剧本资料/"+name)
            if "prompts" in options:
                for key in ("图片","视频","负面","资产"):
                    add("09_提示词/"+key+"提示词.txt")
            if "cover" in options:
                add("10_封面/成片封面.png")
            add("素材清单.json")
            add("导入说明.txt")
            if cfg["zip"]:
                add("素材包.zip")
            count=sum(node.childCount()==0 for node in nodes.values())
            d.add(label(f"预计 {count} 个文件    "+self.estimate_label.text()+"\n按选中镜头重排音画，原始音频、剧本与资产资料保留全项目内容。"))
        d.add(tree)
        tree.expandToDepth(0)
        d.exec()

    def package(self,offline=False):
        self.render("离线滤镜" if offline else "导出素材包")

    def retry_export(self):
        if self.export_attempt:
            self.render(*self.export_attempt)

    def render(self,stage,source=None,indices=None):
        self.auto_timer.stop()
        if self.worker or not self.p:
            return
        p=source or self.p
        preview=stage in ("快速预览","高清合成")
        offline=stage=="离线滤镜"
        rows=indices if indices is not None else list(range(len(p["shots"]))) if preview or offline else self.output_rows()
        if not rows:
            self.status.setText("该范围没有镜头，请先选择要导出的分镜")
            return
        selection=dict(p,shots=[dict(p["shots"][i],number=i+1) for i in rows])
        cfg=profile(p) if offline else self.export_config(p)
        options=["full"] if offline else self.export_options()
        if preview:
            options=["mute"] if self.audio_mode.currentIndex()==1 or (not Path(p["original"]).is_file() and not cfg["external"]) else ["full"]
            cfg.update(zip=False,cover="")
            if stage=="快速预览":
                cfg.update(quality="预览",fps=24,format="MP4",codec="H.264",encoder="CPU")
        if preview:
            dest=self.folder/"delivery_versions"/(stage+"_"+uid())
        else:
            name=self.export_name.text().strip()
            parent=Path(self.export_dir.text().strip())
            if not name or re.search(r'[\\/:*?"<>|\x00-\x1f]',name) or name.endswith(".") or Path(name).is_reserved() or not parent.is_absolute():
                self.status.setText("请填写有效文件夹名称，并选择绝对路径作为导出目录")
                return
            dest=parent/name
        if not offline and self.audio_mode.currentIndex()==2 and "full" in options and not cfg["external"]:
            self.status.setText("请先选择外部音频")
            return
        errors,warnings=preflight(self.folder,selection,dest,options,cfg,offline)
        if not offline and self.scan_id==self.delivery_id and source is None and set(options)&{"full","mute","shots"}:
            for i,reason,blocked in self.find_alerts():
                if i in rows and (i,reason,blocked) in self.checked_report and available(self.folder,p["shots"][i]):
                    (errors if blocked else warnings).append(f"第 {i+1} 镜 · {reason}")
        if errors:
            self.status.setText(errors[0])
            QMessageBox.warning(self,"请先处理导出问题","\n".join(errors))
            return
        if not preview and not offline:
            if indices is None and len(rows)!=len(p["shots"]):
                warnings.insert(0,f"仅导出 {len(rows)} / {len(p['shots'])} 镜，将按所选范围重新排列音画。")
            if cfg["encoder"] in DEVICES:
                warnings.append("指定设备不可用时会回退 CPU。")
            if warnings and not confirm(self,"\n".join(warnings[:8])+"\n确认继续导出？"):
                return
        self.export_attempt=(stage,source,indices)
        self.export_retry.hide()
        self.player.media.pause()
        def work(report):
            return deliver(self.folder,selection,dest,options,report,offline,cfg)
        def finish(value):
            kind=stage
            if stage=="导出素材包":
                kind="局部导出" if len(rows)!=len(p["shots"]) else "正式成片" if movies(value) else "素材包"
            rec=self.record_output(value,kind,p,rows)
            self.export_attempt=None
            self.review_tabs.setCurrentIndex(0)
            self.nav.setCurrentIndex(3)
            self.overview_refresh()
            self.display_version(rec)
            self.status.setText("✓ "+kind+"已完成   "+str(value))
            if not self.delivery_panel.isHidden() and self.delivery_mode:
                self.toggle_settings()
        self.start(work,finish,stage)

    def local_progress(self,t,n):
        elapsed=max(0,time.monotonic()-self.progress_start)
        eta=f"   预计剩余 {stamp(int(elapsed*(100-n)*1000/n))}" if 4<n<99 else ""
        self.export_result.setText(f"{n}%   {t}   ·   已用 {stamp(int(elapsed*1000))}"+eta)

