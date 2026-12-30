import json
import time
from copy import deepcopy
import os
import subprocess
import sys
import uuid
from datetime import datetime
from pathlib import Path

import cv2
from PySide6.QtCore import Qt, Signal, QSize, QTimer
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (QApplication,QMainWindow,QWidget,QDialog,QLabel,QPushButton,
    QComboBox,QCheckBox,QLineEdit,QPlainTextEdit,QFormLayout,QHBoxLayout,
    QVBoxLayout,QListWidget,QListWidgetItem,QProgressBar,QTabWidget,QFileDialog,QMessageBox,
    QTableWidget,QTableWidgetItem,QSizePolicy,QStackedWidget,QSplitter,QScrollArea,QFrame,QInputDialog,QMenu)
from media import ROOT, STYLES, FPS, read_img, put_img, fit, render_filter, save_json, scan, export, timecode
from engines import Engines, analyze, generate, prompt_for
from routing import (MODES, SERVICES, STAGES, LOCAL, api_base,
                     load_settings, model_id, validate, SLOTS, MOTION, base_stage, category, active_slots,
                     assign, selection, needed, model_list, remember, supported, services, protocol, address)
from library_ui import Management
from widgets import button, combo, label, row, pix, Job, Preview
from original_ui import Original
from original import EXT
from probes import check as probe

CSS="""
QWidget{color:#e6e8ed;font:10pt "Microsoft YaHei UI";background:#151820}
QLabel#brand{font: bold 16pt "Microsoft YaHei UI";color:#bcafff}
QLabel#heading{font:bold 11pt "Microsoft YaHei UI";padding-top:4px}
QLabel#hint{color:#a4adbf;font-size:9pt}
QPushButton,QComboBox,QLineEdit,QPlainTextEdit,QListWidget,QTableWidget{border:1px solid #363c4b;border-radius:7px;padding:7px 9px;background:#222733;selection-background-color:#535184}
QPushButton{min-height:21px;background:#292e3b}
QPushButton:hover,QComboBox:hover{background:#373b50;border-color:#807bb7}
QPushButton#primary{background:#aa99ff;border-color:#aa99ff;color:#15152a;font-weight:bold}
QPushButton#primary:hover{background:#c0b5ff}
QPushButton:disabled{color:#6b7283;background:#21242d;border-color:#303340}
QListWidget{padding:4px} QListWidget::item{padding:7px;border-radius:5px}
QListWidget::item:selected{background:#423e6b;color:white}
QTabWidget::pane{border:0} QTabBar::tab{padding:8px 16px;color:#a4adbf;border-bottom:2px solid #34374a}
QHeaderView::section{background:#252a36;border:none;padding:6px}
QProgressBar{border:0;background:#303648;border-radius:3px;max-height:6px}
QProgressBar::chunk{background:#a594fc;border-radius:3px}
QLabel#monitor{background:#0b0d12;border:1px solid #2c303c;border-radius:9px;color:#8e97a9}
QSplitter::handle{background:#151820}
QToolTip{background:#303548;color:white}
QPushButton:pressed:enabled{background:#474061}
QPushButton#primary:pressed:enabled{background:#9481fa}
QPushButton#primary[state="warn"]{background:#f4bf72;border-color:#efb360}
QPushButton#primary[state="failed"]{background:#fc929e;border-color:#fc929e}
QPushButton#primary[state="done"]{background:#73dfbc;border-color:#73dfbc}
QPushButton#primary:disabled,QPushButton#option:disabled{background:#252b39;color:#9ba5bb;border-color:#363d4f}
QPushButton#option{padding:5px 3px}
QPushButton#option:checked:disabled{background:#332f48;color:#c3bada;border-color:#74689d}
QPushButton#option:checked:enabled{background:#413660;color:#e0d7ff;border-color:#aa91ff;font-weight:bold}
QFrame#guide{background:#1a1e29;border:1px solid #2f3545;border-radius:10px}
QFrame#guide QLabel{background:transparent;padding:5px 0}
QPushButton#drop{background:#1a1b2a;border:2px dashed #534d75;border-radius:14px}
QPushButton#drop:hover:enabled,QPushButton#drop:focus:enabled{background:#212139;border-color:#b39dff}
QPushButton#drop[drag="true"],QPushButton#drop[drag="true"]:hover{background:#332d53;border-color:#bca8ff}
QPushButton#drop QLabel{background:transparent}
QLabel#plus{font:26pt "Microsoft YaHei UI";color:#ad98ff}
QLabel#uploadTitle{font:bold 13pt "Microsoft YaHei UI"}
QTabBar::tab:hover{background:#252836;color:white}
QTabBar::tab:selected{background:#2b2842;color:#c9beff;border-color:#aa99ff}
QPushButton#step{text-align:left;padding:4px 10px}
QPushButton#step[state="done"]{color:#75e1be;border-color:#325249}
QPushButton#step[state="working"]{color:#c7baff;background:#342e56;border-color:#9684eb}
QPushButton#step[state="warn"]{color:#ffd28c}
QComboBox:disabled,QLineEdit:disabled,QCheckBox:disabled{color:#858fa3}
QScrollBar:vertical{background:#191c24;width:10px}
QScrollBar::handle:vertical{background:#50576b;border-radius:5px;min-height:24px}
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical{height:0}
"""
def gpu():
    try:
        return subprocess.check_output(["nvidia-smi","--query-gpu=name,memory.total","--format=csv,noheader"],timeout=3,creationflags=subprocess.CREATE_NO_WINDOW).decode().strip()
    except (OSError,subprocess.SubprocessError):
        return "未检测到 NVIDIA 显卡，可使用云端"

class Config(Management,QDialog):
    def __init__(self,parent):
        super().__init__(parent)
        self.setWindowTitle("映绘   /   AI 引擎设置")
        self.resize(min(990,self.screen().availableGeometry().width()-30),min(795,self.screen().availableGeometry().height()-55))
        self.setMinimumSize(680,450)
        self.setStyleSheet("""
        QDialog{background:#151820}
        QTableWidget{alternate-background-color:#252b38;gridline-color:#333b49;selection-color:white}
        QTableWidget::item:selected{background:#453e73;color:#f6f4ff}
        QHeaderView::section{background:#1b202b;color:#c0c7dd;border:none;padding:8px}
        QMenu{background:#242938;border:1px solid #474e66;padding:5px}
        QMenu::item{padding:8px 16px}
        QMenu::item:selected{background:#504684}
        QCheckBox::indicator{width:15px;height:15px;border:1px solid #7f8598;border-radius:4px}
        QCheckBox::indicator:checked{background:#9478fd;border-color:#cbbfff}
        QFrame#card{background:#1e222e;border:1px solid #323845;border-radius:10px}
        QFrame#card QLabel{background:transparent}
        QLineEdit,QComboBox{background:#141923;border-color:#383e51;padding:6px 9px;min-height:21px}
        QComboBox:editable QLineEdit{background:transparent;border:0;padding:0}
        QLineEdit:focus,QComboBox:focus{border-color:#ac98ff}
        QPushButton#mode{border-radius:8px;min-height:27px;font-size:11pt}
        QPushButton#mode:checked{background:#7651dc;border-color:#ae94ff;color:white;font-weight:bold}
        QPushButton#mode:hover:!checked{background:#3b3656}
        QPushButton#test{background:#302c48;border-color:#494264;color:#d1c5ff;padding:5px 12px}
        QScrollBar:vertical{background:#191c24;width:10px}
        QScrollBar::handle:vertical{background:#4b5267;border-radius:5px;min-height:24px}
        QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical{height:0}
        """)
        self.cfg=deepcopy(parent.cfg)
        self.busy=False
        box=QVBoxLayout(self)
        box.setContentsMargins(20,16,20,14)
        box.setSpacing(12)
        self.tabs=QTabWidget()
        box.addWidget(self.tabs,1)
        base=QWidget()
        self.tabs.addTab(base,"生成配置")
        main=QVBoxLayout(base)
        main.setSpacing(9)
        self.advanced=QCheckBox("高级配置")
        self.advanced.setChecked(self.cfg["advanced"])
        self.advanced.toggled.connect(self.toggle_advanced)
        self.stage_rows={}
        self.captions={}
        self.add_model_buttons={}
        self.test_buttons={}
        self.modes={}
        buttons=QHBoxLayout()
        for mode,title in MODES.items():
            b=button(title,lambda m=mode:self.switch(m))
            b.setObjectName("mode")
            b.setCheckable(True)
            b.setAutoExclusive(True)
            self.modes[mode]=b
            buttons.addWidget(b,1)
        main.addLayout(buttons)
        self.tip=label("")
        top=row(self.tip,self.advanced)
        top.setStretch(0,1)
        main.addLayout(top)
        self.scroll=QScrollArea()
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        panel=QWidget()
        self.scroll.setWidget(panel)
        layout=QVBoxLayout(panel)
        layout.setContentsMargins(0,0,5,0)
        layout.setSpacing(12)
        main.addWidget(self.scroll,1)
        self.routes={}
        self.models={}
        self.states={}
        self.fields={}
        self.keys={}
        self.sections={}
        self.gpu_text=None

        def card(title):
            container=QFrame()
            container.setObjectName("card")
            v=QVBoxLayout(container)
            v.setContentsMargins(14,8,14,13)
            v.setSpacing(8)
            v.addWidget(label(title,"heading"))
            layout.addWidget(container)
            return container,v

        _,stages=card("生成环节")
        for stage,title in SLOTS.items():
            route=QComboBox()
            route.setMinimumWidth(144)
            route.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            route.currentIndexChanged.connect(lambda _,s=stage:self.change_service(s))
            model=QComboBox()
            model.setMinimumWidth(120)
            model.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            model.setEditable(True)
            model.setInsertPolicy(QComboBox.NoInsert)
            model.setCompleter(None)
            model.currentTextChanged.connect(lambda value,s=stage:self.model_changed(s,value))
            add=button("＋ 自定义",lambda s=stage:self.edit_model(True,s))
            self.add_model_buttons[stage]=add
            test=QPushButton("测试")
            self.test_buttons[stage]=test
            test.setObjectName("test")
            menu=QMenu(test)
            for key,txt in [("connect","测试连接"),("list","获取可见模型"),("static","兼容性检查 · 不联网"),("trial","实际调用 · 可能收费")]:
                menu.addAction(txt,lambda checked=False,s=stage,l=key:self.test([s],l))
            test.setMenu(menu)
            caption=QLabel(title)
            self.captions[stage]=caption
            caption.setFixedWidth(86)
            h=row(caption,route,model,add,test)
            h.setStretch(2,1)
            block=QWidget()
            block.setStyleSheet("QWidget#stage{background:transparent}")
            block.setObjectName("stage")
            v=QVBoxLayout(block)
            v.setContentsMargins(0,0,0,0)
            v.setSpacing(3)
            v.addLayout(h)
            state=label("尚未测试")
            state.setTextFormat(Qt.PlainText)
            state.setContentsMargins(94,0,0,0)
            v.addWidget(state)
            stages.addWidget(block)
            self.stage_rows[stage]=block
            self.routes[stage]=route
            self.models[stage]=model
            self.states[stage]=state

        for provider,name in SERVICES.items():
            widget,v=card("本地服务" if provider=="local" else name)
            self.sections[provider]=widget
            form=QFormLayout()
            form.setVerticalSpacing(8)
            form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
            def field(title,edit):
                cap=QLabel(title)
                cap.setMinimumWidth(110)
                form.addRow(cap,edit)
            if provider=="local":
                self.hardware=label("")
                v.addWidget(self.hardware)
                self.local_form=form
                for k,title in [("ollama","Ollama 端口"),("comfy","ComfyUI 端口")]:
                    edit=QLineEdit(self.cfg[k])
                    self.fields[k]=edit
                    field(title,edit)
                    edit.textChanged.connect(lambda _,k=k:self.reset_status(k))
                self.local_hint=label("图片和视频使用 workflows 目录下的 ComfyUI 工作流。")
                v.addLayout(form)
                v.addWidget(self.local_hint)
                continue
            if provider=="cloud":
                ws=QLineEdit(self.cfg["workspace"])
                ws.setPlaceholderText("可选 · 留空使用百炼北京默认地址")
                self.fields["workspace"]=ws
                field("工作空间 ID",ws)
                ws.textChanged.connect(lambda:self.address_changed("cloud"))
            if provider in ("custom","gateway"):
                url=QLineEdit(self.cfg[provider+"_url"])
                url.setPlaceholderText("https://example.com/v1" if provider=="custom" else "https://example.com/api/v3")
                self.fields[provider+"_url"]=url
                field("API 基础地址",url)
                url.textChanged.connect(lambda _,p=provider:self.address_changed(p))
                desc=("分镜用 /chat/completions，图片用 /images/edits（多图上传）。"
                      if provider=="custom" else "分镜、图片和视频分别使用方舟兼容的对话、图片生成与视频任务接口。")
                v.addWidget(label(desc+" 填写基础地址，切换地址后请重新输入密钥。"))
            secret=QLineEdit(parent.keys.get(provider,""))
            secret.setEchoMode(QLineEdit.Password)
            secret.setPlaceholderText("本次运行有效" if provider in ("cloud","ark") else "按服务要求填写 · 仅本次运行有效")
            self.keys[provider]=secret
            field("API Key",secret)
            secret.textChanged.connect(lambda _,p=provider:self.reset_status(p))
            v.addLayout(form)
        layout.addStretch()
        for uid in self.cfg["providers"]:
            self.keys[uid]=QLineEdit(parent.keys.get(uid,""))
        self.footer=label("全部测试只读取服务信息与模型列表。单项菜单中的实际调用需要单独确认。")
        self.footer.setTextFormat(Qt.PlainText)
        self.check_all=button("全部测试",lambda:self.test(self.visible_slots()))
        self.apply_button=button("应用设置",self.apply,True)
        box.addWidget(self.footer)
        box.addLayout(row(self.check_all,None,button("取消",self.reject),self.apply_button))
        self.build_pages()
        self.switch(self.cfg["mode"])
        self.refresh_tables()

    def toggle_advanced(self,on):
        self.cfg["advanced"]=on
        self.switch(self.cfg["mode"])

    def visible_slots(self):
        return [s for s in SLOTS if s in STAGES or
                (self.cfg["advanced"] and self.routes[s].currentData())]

    def switch(self,mode):
        self.cfg["mode"]=mode
        adv=self.cfg["advanced"]
        for key,b in self.modes.items():
            b.setChecked(key==mode)
            b.setText(("✓   " if key==mode else "")+MODES[key])
        self.tip.setText("可直接输入模型 ID，或点「＋ 自定义」。本地图片和视频请选工作流。" if not adv else
                         "提示词优化会额外调用模型。动作跟随只对勾选的镜头生效。")
        for s in STAGES:
            self.cfg[s]="local" if mode=="local" else self.cfg[mode+"_"+s]
        self.captions["image"].setText(SLOTS["image"] if adv else STAGES["image"])
        for s,route in self.routes.items():
            self.stage_rows[s].setVisible(s in STAGES or adv)
            route.blockSignals(True)
            route.clear()
            target=selection(self.cfg,s)[0]
            if s not in STAGES:
                pair=self.cfg["slots"].get(mode,{}).get(s)
                if s in ("person","scene","prop"):
                    route.addItem("沿用分镜首帧","")
                    if not pair:
                        target=""
                else:
                    route.addItem("不启用","")
            for key,name in services(self.cfg).items():
                if (mode=="cloud" and key=="local") or (mode=="local" and key!="local"):
                    continue
                if supported(self.cfg,key,s):
                    route.addItem("本地 · "+LOCAL[base_stage(s)] if key=="local" else name,key)
            route.setCurrentIndex(max(0,route.findData(target)))
            route.setEnabled(route.count()>1)
            route.blockSignals(False)
            self.fill_model(s)
            self.status(s)
        self.show_services()
        self.scroll.verticalScrollBar().setValue(0)

    def fill_choices(self):
        for s in SLOTS:
            self.fill_model(s)

    def fill_model(self,s):
        key=self.routes[s].currentData()
        box=self.models[s]
        box.blockSignals(True)
        box.clear()
        local=key=="local" and base_stage(s)!="vision"
        box.setEditable(not local)
        box.setEnabled(bool(key))
        self.add_model_buttons[s].setText("工作流" if local else "＋ 自定义")
        self.add_model_buttons[s].setEnabled(bool(key))
        self.test_buttons[s].setEnabled(bool(key))
        self.routes[s].setToolTip(self.routes[s].currentText())
        if local:
            kind=base_stage(s)
            box.addItem(kind+".json")
            box.addItems([name for name,item in self.cfg["flows"].items() if item["kind"]==kind])
        else:
            box.setCompleter(None)
            box.lineEdit().setPlaceholderText("输入模型 ID 或获取列表" if key else "—")
            if key:
                entries=model_list(self.cfg,key)
                for mid,item in sorted(entries.items(),key=lambda pair:not pair[1].get("star")):
                    if item["kind"] not in ("any",category(s)) and not (s=="opt" and item["kind"]=="vision"):
                        continue
                    box.addItem(mid)
                    box.setItemData(box.count()-1,item.get("name") or mid,Qt.ToolTipRole)
        box.setCurrentText(model_id(self.cfg,s) if key or s in ("person","scene","prop") else "")
        box.blockSignals(False)

    def change_service(self,s,refresh=True):
        key=self.routes[s].currentData()
        if s in STAGES:
            self.cfg[s]=key
            mid=model_id(self.cfg,s)
        elif not key and s in ("person","scene","prop"):
            self.cfg["slots"].setdefault(self.cfg["mode"],{}).pop(s,None)
            mid=None
        elif s=="motion":
            mid=MOTION if key else ""
        else:
            mid=model_id(dict(self.cfg,**{base_stage(s):key}),base_stage(s)) if key else ""
        if mid is not None:
            assign(self.cfg,s,key,mid)
        self.fill_model(s)
        self.status(s)
        if s=="image" and self.cfg["advanced"]:
            for child in ("person","scene","prop"):
                if not self.routes[child].currentData():
                    self.fill_model(child)
        if s=="video" and self.cfg["advanced"] and "motion" not in self.cfg["slots"].get(self.cfg["mode"],{}):
            route=self.routes["motion"]
            route.blockSignals(True)
            route.setCurrentIndex(max(0,route.findData(selection(self.cfg,"motion")[0])))
            route.blockSignals(False)
            self.fill_model("motion")
            self.status("motion")
        if refresh:
            self.show_services()

    def show_services(self):
        active={selection(self.cfg,s)[0] for s in active_slots(self.cfg)}
        for name,widget in self.sections.items():
            widget.setVisible(name in active)
        local_images=any(selection(self.cfg,s)[0]=="local" and base_stage(s)!="vision" for s in active_slots(self.cfg))
        self.local_form.setRowVisible(0,any(selection(self.cfg,s)[0]=="local" and base_stage(s)=="vision" for s in active_slots(self.cfg)))
        self.local_form.setRowVisible(1,local_images)
        self.local_hint.setVisible(local_images)
        if "local" in active:
            if self.gpu_text is None:
                self.gpu_text=gpu()
            self.hardware.setText(self.gpu_text)

    def model_changed(self,s,value):
        key=self.routes[s].currentData()
        if key:
            assign(self.cfg,s,key,value)
            self.status(s)
            if s=="image" and self.cfg["advanced"]:
                for child in ("person","scene","prop"):
                    if not self.routes[child].currentData():
                        self.fill_model(child)


    def address_changed(self,provider):
        self.keys[provider].clear()
        if provider!="cloud":
            self.cfg["catalog"].pop(provider,None)
        for stage in self.visible_slots():
            if selection(self.cfg,stage)[0]==provider:
                self.fill_model(stage)
                self.status(stage)

    def reset_status(self,key):
        for s in self.visible_slots():
            provider=selection(self.cfg,s)[0]
            if provider==key or (provider=="local" and key==("ollama" if base_stage(s)=="vision" else "comfy")):
                self.status(s)

    def status(self,stage,level="idle",message="尚未测试"):
        state=self.states[stage]
        if level=="idle" and not self.routes[stage].currentData():
            message="随首帧配置一起检查" if stage in ("person","scene","prop") else "未启用"
        if level=="idle" and self.routes[stage].currentData() in self.cfg["providers"]:
            message="密钥和地址请在「供应商」中编辑"
        color={"ok":"#66deb1","warn":"#f5bd6c","bad":"#ff909a","idle":"#969fb3","busy":"#c1abff"}[level]
        state.setStyleSheet(f"color:{color};font-size:9pt")
        state.setText("●  "+message[:175])
        state.setToolTip(message)

    def values(self):
        cfg=deepcopy(self.cfg)
        for key,field in self.fields.items():
            cfg[key]=field.text().strip()
        return cfg,{k:w.text().strip() for k,w in self.keys.items()}

    def apply(self):
        cfg,_=self.values()
        try:
            validate(cfg,active_slots(cfg))
            for stage in active_slots(cfg):
                key,mid=selection(cfg,stage)
                if key=="local" and base_stage(stage)!="vision":
                    continue
                if mid not in model_list(cfg,key) and mid not in cfg["catalog"].get(key,{}):
                    remember(self.cfg,key,mid,category(stage))
            for key in ("custom_url","gateway_url"):
                if cfg[key]:
                    try:
                        api_base(cfg[key])
                    except ValueError:
                        if key.split("_")[0] in [selection(cfg,s)[0] for s in active_slots(cfg)]:
                            raise
                        self.fields[key].clear()
        except ValueError as exc:
            self.footer.setText("请检查配置 · "+str(exc))
            return
        self.accept()

    def test(self,stages,level="check"):
        cfg,keys=self.values()
        self.confirm_probe(stages,level,cfg,keys,False)

    def confirm_probe(self,stages,level,cfg,keys,manage):
        if level=="trial":
            s=stages[0]
            key,mid=selection(cfg,s)
            name=services(cfg)[key]
            msg=f"{SLOTS[s]} · {name}\n{address(cfg,key)}\n模型 / 工作流  {mid}\n\n"
            msg+="将真实调用一次，可能收费。仅使用内置测试描述或合成的纸船画面，不使用项目素材。"
            if base_stage(s)=="video":
                msg+="视频测试会提交生成任务并等待完成，实际时长由服务决定。"
            if QMessageBox.question(self,"确认实际调用",msg+"\n继续吗？",QMessageBox.Yes|QMessageBox.No,QMessageBox.No)!=QMessageBox.Yes:
                return
        self.run_checks(stages,level,cfg,keys,manage)

    def run_checks(self,stages,level,cfg,keys,manage):
        if self.busy:
            return
        self.busy=True
        self.check_context=(cfg,manage)
        if not manage:
            for s in stages:
                self.status(s,"busy","检测中…")
        self.tabs.setEnabled(False)
        self.check_all.setEnabled(False)
        self.apply_button.setEnabled(False)
        self.footer.setText("正在实际调用，请等待返回…" if level=="trial" else "正在检查配置与服务…")
        def check(report):
            results={}
            for s in stages:
                try:
                    results[s]=probe(cfg,keys,s,level)
                except Exception as exc:
                    message=str(exc)
                    for secret in keys.values():
                        if secret:
                            message=message.replace(secret,"[隐藏]")
                    results[s]=("bad","未通过 · "+message,[])
            return results
        self.worker=Job(check,keys.values())
        self.worker.finished.connect(self.checked)
        self.worker.start()

    def checked(self):
        self.busy=False
        cfg,manage=self.check_context
        self.tabs.setEnabled(True)
        self.apply_button.setEnabled(True)
        self.check_all.setEnabled(True)
        result=self.worker.result or {}
        secrets=set(self.values()[1].values())
        for s,(level,msg,ids) in result.items():
            key=selection(cfg,s)[0]
            if ids:
                ids=[mid for mid in ids if mid and not any(secret and secret in mid for secret in secrets)]
                existing=model_list(self.cfg,key)
                for mid in ids:
                    if mid not in existing and mid not in self.cfg["catalog"].get(key,{}):
                        remember(self.cfg,key,mid,"vision" if key=="local" else "any")
            if not manage:
                self.status(s,level,msg)
        self.fill_choices()
        self.refresh_tables(key if result and manage else None)
        text="检查完成。模型可见不代表已开通生成权限。"
        if len(result)==1:
            text=next(iter(result.values()))[1]
        self.footer.setText(self.worker.error or text[:210])
        self.footer.setToolTip(text)


    def reject(self):
        if not self.busy:
            super().reject()

class Choice(QWidget):
    """A small, keyboard accessible exclusive choice."""
    currentIndexChanged=Signal(int)
    def __init__(self,choices):
        super().__init__()
        self.values=list(choices)
        self.items=[]
        line=QHBoxLayout(self)
        line.setContentsMargins(0,0,0,0)
        line.setSpacing(6)
        for i,text in enumerate(choices.values()):
            b=QPushButton(text)
            b.setCheckable(True)
            b.setAutoExclusive(True)
            b.setObjectName("option")
            b.toggled.connect(lambda checked,i=i: self.currentIndexChanged.emit(i) if checked else None)
            line.addWidget(b,1)
            self.items.append(b)
        self.items[0].setChecked(True)

    def setCurrentText(self,value):
        self.setCurrentIndex(self.values.index(value))

    def currentText(self):
        return next(v for v,b in zip(self.values,self.items) if b.isChecked())

    def setCurrentIndex(self,i):
        self.items[i].setChecked(True)


from workbench import Workbench

class Studio(Workbench):
    def __init__(self):
        super().__init__(ROOT,Choice)

    def settings(self):
        dlg=Config(self)
        if self.connection_issue:
            dlg.footer.setText("上次连接未通过，请检查服务并点击「全部测试」，确认后应用设置。")
        if self.worker:
            dlg.setWindowTitle("AI 引擎设置  /  只读")
            dlg.scroll.widget().setEnabled(False)
            for i in range(dlg.tabs.count()):
                dlg.tabs.widget(i).setEnabled(False)
            for b in [dlg.apply_button,dlg.check_all,*dlg.modes.values()]:
                b.setEnabled(False)
            dlg.footer.setText("任务进行中，可查看当前配置。请在任务结束后修改。")
        if dlg.exec():
            self.cfg,self.keys=dlg.values()
            save_json(self.config_file,self.cfg)
            self.connection_issue=any("未通过" in w.text() for w in dlg.states.values())
            self.refresh()

    def show_original(self,folder=None):
        if self.worker:
            return
        self.leave_delivery()
        self.stop_play()
        self.preview.media.pause()
        self.save()
        if not self.original:
            self.original=Original(self,ROOT)
            self.pages_stack.addWidget(self.original)
        if folder:
            self.original.open_folder(folder)
        self.pages_stack.setCurrentWidget(self.original)

    def closeEvent(self,event):
        if self.original:
            if self.original.worker:
                event.ignore()
                self.original.pause()
                return
            self.original.save()
        if self.worker:
            event.ignore()
            self.interrupt()
            return
        self.leave_delivery()
        self.player.clear()
        self.save()
        self.stop_play()
        self.preview.clear()
        event.accept()

if __name__=="__main__":
    imported=Path(sys.argv[1]).resolve() if len(sys.argv)>1 else None
    os.chdir(ROOT)
    app=QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet(CSS)
    def error(kind,exc,tb):
        QMessageBox.critical(None,"映绘 · 操作失败",str(exc)[:500])
    sys.excepthook=error
    if "--self-test" in sys.argv:
        import traceback
        from media import captions, run
        test=ROOT/"selftest"
        test.mkdir(exist_ok=True)
        log=test/"result.txt"
        try:
            studio=Studio()
            studio.cfg=load_settings({})
            src=ROOT/"examples/测试片.mp4"
            studio.setAttribute(Qt.WA_DontShowOnScreen)
            studio.show()
            app.processEvents()
            assert studio.pages.count()==4 and studio.main_action.isEnabled() and studio.drop.isVisible()
            studio.grab().save(str(test/"home.png"))
            for b in studio.nav.items[1:]:
                b.click()
                assert studio.pages.currentIndex()==0 and studio.guide.isVisible()
            studio.guide.close_btn.click()
            studio.show_original()
            app.processEvents()
            assert studio.original.tabs.count()==4
            for b in studio.original.nav.items[1:]:
                b.click()
                assert studio.original.guide.isVisible() and studio.original.tabs.currentIndex()==0
            studio.original.grab().save(str(test/"original.png"))
            from original import new_project, shot, Production
            original=test/"novel"
            original.mkdir(exist_ok=True)
            book=new_project("第一章 河岸\n小路把纸船放入河中。\n第二章 归途\n纸船靠岸。")
            book.update(dub=False,ratio="16:9")
            run("-i",src,"-c","copy",original/"clip.mp4")
            for chapter in book["chapters"]:
                scene=shot(chapter["id"])
                scene.update(action=chapter["title"],speech="旁白："+chapter["text"].splitlines()[-1],
                             seconds=2,clip="clip.mp4")
                book["shots"].append(scene)
            movie=Production(original,book,studio.cfg,{}, {},lambda *a:None).run("export")
            studio.original.open_folder(original)
            assert studio.original.shots.count()==2 and studio.original.chapters.count()==2
            studio.original.nav.items[2].click()
            assert studio.original.tabs.currentIndex()==2
            assert studio.original.actions["export"].property("stageState")=="done"
            studio.original.grab().save(str(test/"original-board.png"))
            run("-i",original/movie,"-map","0:v:0","-map","0:a:0","-map","0:s:0","-c","copy","-f","null","-")
            studio.original.back()
            studio.ratio.setCurrentIndex(2)
            studio.quality.setCurrentIndex(1)
            p=scan(src,test,lambda *a:None,studio.preset())
            assert len(p["shots"])==2 and len(p["captions"])==2
            studio.load(test,p)
            app.processEvents()
            assert studio.ratio.currentText()=="16:9" and studio.quality.currentText()=="1080P"
            preview=studio.preview
            assert studio.deck.currentWidget()==preview and preview.strip.count()==2
            assert not preview.screen_area.picture.isNull()
            studio.grab().save(str(test/"preview.png"))
            preview.audio.setMuted(True)
            preview.toggle()
            deadline=time.monotonic()+10
            while time.monotonic()<deadline and preview.media.position()<200:
                app.processEvents()
                time.sleep(.015)
            assert preview.media.hasVideo() and preview.media.hasAudio(),preview.media.errorString()
            assert preview.media.position()>=200 and preview.sink.videoFrame().isValid()
            preview.media.pause()
            preview.select(1)
            app.processEvents()
            assert preview.media.position()>=1900 and preview.strip.currentRow()==1
            from remake import asset,variant
            from asset_tools import detector
            cascade=Path(cv2.data.haarcascades)/"haarcascade_frontalface_default.xml"
            assert cascade.is_file() and not detector(str(cascade)).empty()
            sample_assets={"person":asset("人物","旅人","青色外套",0),
                           "scene":asset("场景","庭院","雨天",0),
                           "item":asset("道具","纸伞","蓝色",1)}
            sample_assets["coat"]=variant(sample_assets["person"],"雨衣")
            studio.p["assets"]=sample_assets
            studio.p["shots"][0]["assets"]=["person","scene"]
            studio.p["shots"][1]["assets"]=["coat","scene","item"]
            studio.nav.setCurrentIndex(1)
            for index,key in enumerate(("person","scene","item")):
                studio.kind.setCurrentIndex(index)
                app.processEvents()
                assert studio.assets.count()==1 and studio.asset_key()==key
                assert not studio.canvas.original.isNull()
                if index==0:
                    assert studio.version.count()==2
                    studio.grab().save(str(test/"assets.png"))
                    studio.choose_version(1)
                    assert studio.asset_key()=="coat"
            studio.nav.setCurrentIndex(0)
            studio.p["assets"]={}
            for shot_data in studio.p["shots"]:
                shot_data["assets"]=[]
            studio.refresh()
            studio.nav.setCurrentIndex(2)
            app.processEvents()
            assert studio.list.count()==2 and not hasattr(studio,"subs")
            assert studio.group()==[0] and studio.text_tabs.count()==4
            studio.list.item(1).setCheckState(Qt.Checked)
            assert studio.group()==[1]
            studio.jump_shot(1)
            studio.seek_to(7)
            studio.text_tabs.setCurrentIndex(2)
            assert studio.current==1 and studio.source_index()==55
            assert not studio.monitor.pixmap().isNull() and studio.editors["video"].toPlainText()
            studio.film_button.click()
            assert studio.film.count()==2
            app.processEvents()
            studio.grab().save(str(test/"board.png"))
            studio.mark_visible(False)
            from prompt_editor import PromptEditor
            from prompt_rules import TEMPLATES,validate_rule
            editor=PromptEditor(studio)
            editor.setAttribute(Qt.WA_DontShowOnScreen)
            editor.show()
            assert len(editor.nodes)==35
            for key,node in editor.nodes.items():
                validate_rule(key,TEMPLATES[key])
                editor.tree.setCurrentItem(node)
                assert editor.preview_box.toPlainText()
            editor.tree.setCurrentItem(editor.nodes["分镜图片"])
            app.processEvents()
            editor.grab().save(str(test/"templates.png"))
            editor.reject()
            from delivery import deliver,OUTPUTS
            import tempfile
            with tempfile.TemporaryDirectory(dir=test) as sample:
                assembled=deliver(test,dict(studio.p,quality="720P"),Path(sample)/"剪映素材",list(OUTPUTS),lambda *args:None,True)
                assert len(list(assembled.rglob("*.mp4")))==4 and not list(assembled.rglob("*.srt"))
                assert (assembled/"08_剧本资料/分镜清单.xlsx").is_file()
                run("-i",assembled/"01_完整成片/带原声.mp4","-map","0:a:0","-f","null","-")
                try:
                    run("-i",assembled/"01_完整成片/带原声.mp4","-map","0:s:0","-f","null","-")
                except RuntimeError:
                    pass
                else:
                    raise ValueError("翻拍意外包含字幕轨")
                studio.auto_cut.setChecked(False)
                studio.nav.setCurrentIndex(3)
                studio.player.audio.setMuted(True)
                studio.display_version(dict(path=str(assembled),version=1,timeline=studio.delivery_id,kind="自测"),True)
                deadline=time.monotonic()+10
                while not studio.player.sink.videoFrame().isValid() and time.monotonic()<deadline:
                    app.processEvents()
                    time.sleep(.01)
                assert studio.player.sink.videoFrame().isValid() and studio.player.media.hasAudio()
                studio.review_tabs.setCurrentIndex(1)
                studio.player.skip(1)
                app.processEvents()
                assert not studio.player.screen.second.isNull()
                studio.grab().save(str(test/"delivery.png"))
                studio.player.clear()
                studio.active_record=None
                studio.nav.setCurrentIndex(0)
                app.processEvents()
            dialog=Config(studio)
            dialog.setAttribute(Qt.WA_DontShowOnScreen)
            dialog.show()
            for mode in MODES:
                dialog.modes[mode].click()
                app.processEvents()
                assert dialog.modes[mode].isChecked() and dialog.values()[0]["mode"]==mode
                dialog.grab().save(str(test/(mode+".png")))
            dialog.modes["cloud"].click()
            dialog.advanced.click()
            dialog.routes["person"].setCurrentIndex(dialog.routes["person"].findData("ark"))
            assert selection(dialog.cfg,"person")[0]=="ark"
            assert len(dialog.stage_rows)==8 and dialog.tabs.count()==4
            for i,page in enumerate(["advanced","providers","library","flows"]):
                dialog.tabs.setCurrentIndex(i)
                app.processEvents()
                dialog.grab().save(str(test/(page+".png")))
            dialog.reject()
            studio.grab().save(str(test/"window.png"))
            run("-i",src,"-c","copy",test/"voice.mp4")
            assert captions(test/"voice.mp4",test,lambda *a:None)[1]=="本地普通话识别"
            p.update(style="马赛克 · 神经绘画",ratio="9:16",quality="720P")
            out=export(test,p,[],lambda *a:None)
            cap=cv2.VideoCapture(str(out))
            assert cap.read()[1].shape[:2]==(1280,720)
            assert int(cap.get(cv2.CAP_PROP_FRAME_COUNT))==96
            cap.release()
            run("-i",out,"-map","0:a:0","-c","copy","-f","null","-")
            assert not out.with_suffix(".srt").exists()
            log.write_text("PASS  V1.3 GUI, original navigation + guidance, step navigation and import guidance, 35 templates + project preview, delivery playback + comparison, shot board + scopes + timeline, asset desk + variants, original video playback + seek, novel import + reopen + export, presets, 3 modes, 8 slots, providers, model library, workflows, FFmpeg, Vosk, ONNX, 2 shots, 96 frames, 720x1280, remake audio without added subtitles, post-production package","utf8")
        except Exception:
            log.write_text(traceback.format_exc(),"utf8")
            sys.exit(1)
        sys.exit(0)
    studio=Studio()
    studio.show()
    if imported and imported.is_file():
        QTimer.singleShot(100,lambda:studio.import_file(str(imported)))
    sys.exit(app.exec())
