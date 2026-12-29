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

class Timeline(QListWidget):
    def resizeEvent(self,event):
        super().resizeEvent(event)
        width=max(30,min(82,self.viewport().width()-82))
        if width!=self.iconSize().width():
            self.setIconSize(QSize(width,48))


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


STEPS={"analysis":"解析角色与动作","assets":"生成素材定稿","frames":"绘制分镜首帧",
       "video":"生成视频","export":"合成导出"}
VIDEO_TYPES=(".mp4",".mov",".mkv",".avi",".webm",".m4v")
AI_INPUTS={"analysis":["vision"],"assets":["image"],"frames":["image"],
           "video":["image","video"],"one":["image","video"],"all":list(STAGES)}

def view_page(content,title,hint,fn):
    page=QStackedWidget()
    empty=QWidget()
    stack=QVBoxLayout(empty)
    stack.addStretch()
    for text,name in [(title,"heading"),(hint,"hint")]:
        line=label(text,name)
        line.setAlignment(Qt.AlignCenter)
        stack.addWidget(line)
    action=button("选择视频",fn)
    stack.addLayout(row(None,action,None))
    stack.addStretch()
    page.addWidget(empty)
    scroll=QScrollArea()
    scroll.setFrameShape(QFrame.NoFrame)
    scroll.setWidgetResizable(True)
    scroll.setWidget(content)
    page.addWidget(scroll)
    return page,action

class Studio(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("映绘  ·  SendVideo   |   漫剧工作台  V0.5")
        screen=self.screen().availableGeometry()
        self.resize(min(1320,screen.width()-32),min(888,screen.height()-64))
        self.setAcceptDrops(True)
        self.p=self.folder=self.worker=None
        self.retry=self.output=None
        self.running=self.phase=""
        self.pausing=False
        self.connection_issue=False
        self.keys={}
        self.config_file=ROOT/"settings.json"
        data=json.loads(self.config_file.read_text("utf8")) if self.config_file.exists() else {}
        self.cfg=load_settings(data)
        self.timer=QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.cap=None
        self.current=-1
        self.loading=False
        self.save_timer=QTimer(self)
        self.save_timer.setSingleShot(True)
        self.save_timer.timeout.connect(self.save)
        shell=QWidget()
        self.pages_stack=QStackedWidget()
        self.pages_stack.addWidget(shell)
        self.setCentralWidget(self.pages_stack)
        self.original=None
        main=QVBoxLayout(shell)
        main.setContentsMargins(14,10,14,9)
        self.open_btn=button("打开项目",self.open_project)
        self.import_btn=button("导入视频",self.choose,True)
        self.settings_btn=button("引擎设置",self.settings)
        self.novel_btn=button("AI 原创",self.show_original)
        badge=label("  ●  AI 翻拍  ")
        badge.setStyleSheet("background:#443779;color:#eeeaff;border-radius:7px;padding:9px;font-weight:bold")
        main.addLayout(row(label("映绘  /  SendVideo","brand"),badge,self.novel_btn,None,self.open_btn,self.import_btn,
                           self.settings_btn,button("使用说明",lambda:os.startfile(ROOT/"使用说明.txt"))))
        self.body=QSplitter()
        self.body.setHandleWidth(10)
        self.body.setChildrenCollapsible(False)
        self.body.setMinimumSize(776,304)
        workspace=QScrollArea()
        workspace.setFrameShape(QFrame.NoFrame)
        workspace.setWidgetResizable(True)
        workspace.setWidget(self.body)
        main.addWidget(workspace,1)
        left=QWidget()
        left.setMinimumWidth(134)
        l=QVBoxLayout(left)
        l.setContentsMargins(0,0,0,0)
        self.info=label("等待导入视频")
        self.list=Timeline()
        self.list.setIconSize(QSize(74,48))
        self.list.currentRowChanged.connect(self.selected)
        l.addWidget(label("分镜时间线","heading"))
        l.addWidget(self.info)
        self.guide=QFrame()
        self.guide.setObjectName("guide")
        guide=QVBoxLayout(self.guide)
        guide.setContentsMargins(9,13,9,13)
        guide.addWidget(label("开始创作","heading"))
        for n,text in enumerate(["选择画风画幅","导入自动切镜","校对镜头台词","翻拍或导出"],1):
            guide.addWidget(label(f"0{n}   {text}"))
        guide.addStretch()
        l.addWidget(self.guide,1)
        l.addWidget(self.list,1)
        self.directory=button("打开项目目录",self.open_dir)
        self.demo=button("体验示例视频",lambda:self.import_file(ROOT/"examples/测试片.mp4"))
        l.addWidget(self.directory)
        l.addWidget(self.demo)
        self.body.addWidget(left)

        self.center=QWidget()
        self.center.setMinimumWidth(370)
        c=QVBoxLayout(self.center)
        c.setContentsMargins(0,0,0,0)
        self.view=combo(["原片关键帧","离线风格预览","上次 AI 分镜图","上次 AI 片段"])
        self.view.currentIndexChanged.connect(self.show_frame)
        self.play=button("播放本镜",self.toggle)
        self.canvas=label("")
        self.canvas.setWordWrap(False)
        c.addLayout(row(label("监看","heading"),None,self.canvas,self.view,self.play))
        self.drop=button("",self.choose)
        self.drop.setObjectName("drop")
        self.drop.setAccessibleName("选择本地视频")
        self.drop.setCursor(Qt.PointingHandCursor)
        self.drop.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Expanding)
        upload=QVBoxLayout(self.drop)
        upload.setSpacing(6)
        upload.addStretch()
        for text,kind in [("＋","plus"),("点击选择视频，或拖放到这里","uploadTitle"),
                          ("MP4    MOV    MKV    AVI    WebM    M4V","hint")]:
            line=QLabel(text)
            line.setObjectName(kind)
            line.setAlignment(Qt.AlignCenter)
            line.setAttribute(Qt.WA_TransparentForMouseEvents)
            upload.addWidget(line)
        upload.addStretch()
        self.monitor=Preview("")
        self.monitor.setAlignment(Qt.AlignCenter)
        self.monitor.setObjectName("monitor")
        self.monitor.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Ignored)
        self.viewport=QStackedWidget()
        self.viewport.addWidget(self.drop)
        self.viewport.addWidget(self.monitor)
        self.viewport.setMinimumHeight(112)
        c.addWidget(self.viewport,5)

        self.tabs=QTabWidget()
        c.addWidget(self.tabs,4)
        tab=QWidget()
        layout=QVBoxLayout(tab)
        layout.setContentsMargins(3,8,3,2)
        self.note=QPlainTextEdit()
        self.note.setPlaceholderText("镜头指令，例如：切至女主近景，缓慢推近，停在她接信的动作。")
        self.prompt=QPlainTextEdit()
        self.prompt.setReadOnly(True)
        self.prompt.setPlaceholderText("合成提示词将显示在这里")
        self.note.textChanged.connect(self.edit)
        layout.addWidget(self.note,2)
        layout.addWidget(self.prompt,3)
        self.motion=QCheckBox("跟随原动作 · 百炼")
        self.motion.toggled.connect(self.edit)
        self.motion.setToolTip("仅支持百炼视频引擎。选中后会在确认生成时上传当前镜头的无声片段。")
        self.add_btn=button("添加关联素材",self.add_asset)
        self.redo_btn=button("重做本镜",self.redo)
        layout.addLayout(row(self.add_btn,self.motion,None,self.redo_btn))
        mat=QWidget()
        matbox=QHBoxLayout(mat)
        matbox.setContentsMargins(3,8,3,2)
        self.assets=QListWidget()
        self.assets.setMaximumWidth(190)
        self.assets.currentRowChanged.connect(self.show_asset)
        matbox.addWidget(self.assets,1)
        right=QVBoxLayout()
        matbox.addLayout(right,2)
        self.refpic=label("解析或手动添加人物、场景、道具")
        self.refpic.setAlignment(Qt.AlignCenter)
        self.orig=label("")
        self.replace=QLineEdit()
        self.replace.setPlaceholderText("新名字与造型，留空沿用原设定")
        self.replace.textEdited.connect(self.replace_asset)
        self.replace.editingFinished.connect(self.show_asset)
        right.addWidget(self.refpic,1)
        right.addWidget(self.orig)
        right.addWidget(self.replace)
        self.asset_actions=[button("导入定稿",self.set_reference),button("重置定稿",self.clear_reference),button("关联 / 取消",self.link)]
        right.addLayout(row(*self.asset_actions))
        self.subs=QTableWidget(0,3)
        self.subs.setHorizontalHeaderLabels(["开始","结束","字幕文字 · 双击修改"])
        self.subs.horizontalHeader().setStretchLastSection(True)
        self.subs.itemChanged.connect(self.change_sub)
        self.pages=[]
        self.empty_buttons=[]
        for widget,title,empty,hint in [
            (tab,"分镜与提示词","还没有分镜","导入后自动切镜，在这里查看和修改每个镜头的指令。"),
            (mat,"素材库","还没有人物、场景或道具","导入后可手动添加，也可让 AI 从分镜中识别。"),
            (self.subs,"字幕校对","还没有字幕","导入时优先读取同名 SRT，没有字幕时尝试识别普通话。")]:
            page,action=view_page(widget,empty,hint,self.choose)
            self.tabs.addTab(page,title)
            self.pages.append(page)
            self.empty_buttons.append(action)
        self.body.addWidget(self.center)

        side=QWidget()
        side.setMinimumWidth(246)
        panel_layout=QVBoxLayout(side)
        panel_layout.setContentsMargins(0,0,0,0)
        self.scroll=QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        panel=QWidget()
        self.scroll.setWidget(panel)
        panel_layout.addWidget(self.scroll)
        controls=QVBoxLayout(panel)
        controls.setContentsMargins(2,0,4,0)
        controls.setSpacing(7)
        self.route=label("")
        self.style=combo(STYLES)
        self.ratio=Choice({"9:16":"9:16  竖屏","16:9":"16:9  横屏"})
        self.quality=Choice({"720P":"720P  高清","1080P":"1080P  全高清"})
        self.crop=QCheckBox("居中裁切（默认完整留边）")
        self.extra=QLineEdit()
        self.extra.setPlaceholderText("补充全片画风或重拍要求")
        self.options=[self.style,self.extra,self.ratio,self.quality,self.crop]
        controls.addWidget(label("01   画面设定","heading"))
        for field in self.options:
            controls.addWidget(field)
        controls.addWidget(label("02   AI 翻拍","heading"))
        controls.addWidget(self.route)
        self.steps={}
        for i,(stage,text) in enumerate(STEPS.items(),1):
            b=button("",lambda k=stage:self.step_clicked(k))
            b.setObjectName("step")
            self.steps[stage]=b
            controls.addWidget(b)
        controls.addWidget(label("03   离线处理","heading"))
        self.filter_btn=button("保留原动作 · 导出滤镜版",self.offline)
        controls.addWidget(self.filter_btn)
        controls.addWidget(label("在本机处理，不替换角色。两种导出均保留原声。"))
        controls.addStretch()
        self.main_action=button("",self.primary,True)
        self.main_action.setMinimumHeight(42)
        panel_layout.addWidget(self.main_action)
        self.body.addWidget(side)
        self.body.setSizes([205,752,295])
        self.style.currentIndexChanged.connect(self.edit)
        self.ratio.currentIndexChanged.connect(self.edit)
        self.quality.currentIndexChanged.connect(self.edit)
        self.extra.textEdited.connect(self.edit)
        self.crop.toggled.connect(self.edit)
        self.status=QLabel("就绪  ·  可以先选画风和画幅，也可以直接导入视频")
        self.status.setObjectName("hint")
        self.status.setTextFormat(Qt.PlainText)
        self.status.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
        self.bar=QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setValue(0)
        self.percent=QLabel("")
        self.stop=button("暂停任务",self.interrupt)
        self.stop.setFixedWidth(106)
        main.addWidget(self.bar)
        footer=row(self.status,self.percent,self.stop)
        footer.setStretch(0,1)
        main.addLayout(footer)
        self.refresh_route()
        self.refresh_ui()

    def preset(self):
        return dict(style=self.style.currentText(),ratio=self.ratio.currentText(),
                    quality=self.quality.currentText(),crop=self.crop.isChecked(),extra=self.extra.text().strip())

    def refresh_ui(self):
        ready=bool(self.p)
        busy=bool(self.worker)
        for widget in [self.novel_btn,self.open_btn,self.import_btn,self.drop,self.demo,*self.options,*self.empty_buttons]:
            widget.setEnabled(not busy)
        self.viewport.setCurrentIndex(int(ready))
        self.guide.setVisible(not ready)
        self.demo.setVisible(not ready)
        self.directory.setVisible(ready)
        self.list.setVisible(ready)
        self.play.setVisible(ready)
        self.view.setVisible(ready)
        for i,page in enumerate(self.pages):
            page.setCurrentIndex(int(ready and (i!=2 or bool(self.p["captions"]))))
        self.empty_buttons[2].setText("导入其他视频" if ready else "选择视频")
        self.note.setReadOnly(busy)
        self.replace.setReadOnly(busy)
        self.subs.setEditTriggers(QTableWidget.NoEditTriggers if busy else QTableWidget.DoubleClicked|QTableWidget.EditKeyPressed)
        for widget in (self.add_btn,self.redo_btn,self.motion):
            widget.setEnabled(ready and not busy)
        for b in self.asset_actions:
            b.setEnabled(bool(self.asset()) and not busy)
        self.stop.setVisible(busy)
        self.stop.setText("正在暂停…" if self.pausing else "暂停任务")
        self.stop.setEnabled(busy and not self.pausing)
        self.settings_btn.setText("查看引擎" if busy else "引擎设置")
        self.filter_btn.setEnabled(not busy)
        self.filter_btn.setText("保留原动作 · 导出滤镜版" if ready else "导入视频后使用滤镜")
        self.canvas.setText(self.ratio.currentText()+"   ·   "+self.quality.currentText())
        self.update_steps()

    def update_steps(self):
        p=self.p
        shots=p["shots"] if p else []
        names={name for s in shots for name in s["assets"]}
        assets=[p["assets"][name] for name in names]
        complete={
            "analysis":sum(bool(s.get("analyzed")) for s in shots),
            "assets":sum(bool(a.get("file") or a["ref"]) for a in assets),
            "frames":sum(bool(s.get("frame")) for s in shots),
            "video":sum(bool(s.get("clip")) for s in shots),
            "export":int(bool(self.output and self.output[1]=="ai"))
        }
        for i,(stage,b) in enumerate(self.steps.items(),1):
            n=complete[stage]
            count=len(assets) if stage=="assets" else 1 if stage=="export" else len(shots)
            state=""
            if self.worker and self.phase==stage:
                state="working"
                text="正在暂停" if self.pausing else "进行中"
            elif self.retry and self.retry[2]==stage:
                state="warn"
                text="已暂停" if self.retry[3] else "未完成"
            elif not p:
                text="待导入"
            elif stage=="assets" and not count and complete["analysis"]==len(shots):
                text="无需生成"
                state="done"
            elif n and n==count:
                text="已完成"
                state="done"
            elif n:
                text=f"{n}/{count}"
            else:
                text="待处理"
            b.setText(("✓" if state=="done" else str(i))+"    "+STEPS[stage]+"     ·    "+text)
            b.setEnabled(not self.worker and bool(p))
            b.setToolTip("请先导入视频" if not p else "任务进行中，请浏览已生成内容" if self.worker else STEPS[stage])
            b.setProperty("state",state)
            b.style().polish(b)
        problem=self.config_issue()
        mode=""
        if self.worker:
            text=("正在暂停…" if self.pausing else ("正在导入" if self.running=="import" else "处理中")+"  "+self.percent.text())
        elif self.retry:
            text="继续任务" if self.retry[3] else "重试未完成的任务"
            mode="warn" if self.retry[3] else "failed"
            if self.connection_issue:
                text="检查引擎连接"
        elif not p:
            text="导入视频开始翻拍"
        elif self.output:
            text="查看成片"
            mode="done"
        elif self.connection_issue:
            text="检查引擎连接"
            mode="failed"
        elif problem:
            text="配置 AI 引擎"
            mode="warn"
        else:
            text="一键 AI 翻拍"
        self.main_action.setText(text)
        self.main_action.setEnabled(not self.worker)
        self.main_action.setToolTip(problem if text=="配置 AI 引擎" else text)
        self.main_action.setProperty("state",mode)
        self.main_action.style().polish(self.main_action)

    def config_issue(self):
        tracking=bool(self.p and any(s.get("motion") for s in self.p["shots"]))
        stages=needed(self.cfg,STAGES,tracking)
        try:
            validate(self.cfg,stages)
        except ValueError as exc:
            return str(exc)
        for stage in stages:
            key=selection(self.cfg,stage)[0]
            if protocol(self.cfg,key) in ("cloud","ark") and not self.keys.get(key):
                return "请填写"+services(self.cfg)[key]+" API Key"
        return ""

    def primary(self):
        if self.worker:
            return
        if self.connection_issue and (self.retry or self.p) and not self.output:
            self.settings()
        elif self.retry:
            stage,target,_,_=self.retry
            if stage=="import":
                self.import_file(target)
            elif stage=="offline":
                self.offline()
            elif stage=="export":
                self.combine()
            else:
                self.ai(stage,target,resume=True)
        elif not self.p:
            self.choose()
        elif self.output:
            path=self.output[0]
            if path.is_file():
                os.startfile(path)
            else:
                self.output=None
                self.update_steps()
                self.status.setText("成片已移动，请重新导出。")
        elif self.config_issue():
            self.status.setText(self.config_issue())
            self.settings()
        else:
            self.ai("all")

    def step_clicked(self,stage):
        if not self.p or self.worker:
            return
        if stage=="export":
            self.combine()
        elif stage=="assets" and not any(s["assets"] for s in self.p["shots"]):
            self.tabs.setCurrentIndex(1)
            self.status.setText("请先解析角色与动作，或在分镜页添加关联素材。")
            QMessageBox.information(self,"还没有素材","先点击「解析角色与动作」，或在分镜页手动添加关联素材。")
        elif stage=="analysis" and all(s.get("analyzed") for s in self.p["shots"]):
            self.tabs.setCurrentIndex(1)
            self.status.setText("分镜解析已完成，可在素材库检查关联。")
        else:
            self.ai(stage)

    def combine(self):
        if not self.p or self.worker:
            return
        clips=[]
        for i,s in enumerate(self.p["shots"]):
            clip=self.folder/s.get("clip","")
            if not clip.is_file():
                self.list.setCurrentRow(i)
                QMessageBox.information(self,"片段未齐",f"第 {i+1} 镜还没有可用视频，请先生成视频。")
                return
            clips.append((clip,s["b"]-s["a"]))
        self.start(lambda report:export(self.folder,self.p,clips,report),self.done_export,"export")

    def refresh_route(self):
        labels=SLOTS if self.cfg["advanced"] else STAGES
        lines=[MODES[self.cfg["mode"]]+(" · 高级配置" if self.cfg["advanced"] else "")]
        details=[]
        for k in active_slots(self.cfg):
            provider,mid=selection(self.cfg,k)
            name=LOCAL[base_stage(k)] if provider=="local" else services(self.cfg)[provider]
            lines.append(labels[k]+"  ·  "+name)
            details.append(labels[k]+" · "+mid)
        self.route.setText("\n".join(lines))
        self.route.setToolTip("\n".join(details))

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
            self.refresh_route()
            self.update_steps()

    def choose(self):
        if self.worker:
            return
        file,_=QFileDialog.getOpenFileName(self,"导入视频","","视频 (*.mp4 *.mov *.mkv *.avi *.webm *.m4v)")
        if file:
            self.import_file(file)

    def highlight_drop(self,active):
        self.drop.setProperty("drag",active)
        self.drop.style().polish(self.drop)
        self.drop.update()

    def dragEnterEvent(self,e):
        if e.mimeData().hasUrls() and not self.worker:
            self.highlight_drop(True)
            e.acceptProposedAction()

    def dragLeaveEvent(self,e):
        self.highlight_drop(False)
        e.accept()

    def dropEvent(self,e):
        self.highlight_drop(False)
        if not self.worker and e.mimeData().hasUrls():
            urls=e.mimeData().urls()
            if len(urls)!=1 or not urls[0].isLocalFile():
                self.status.setText("请一次拖入一个本地视频文件。")
                return
            e.acceptProposedAction()
            self.import_file(urls[0].toLocalFile())

    def import_file(self,file):
        if self.worker:
            return
        if Path(file).suffix.lower() in EXT:
            self.show_original()
            self.original.import_file(Path(file))
            return
        if not Path(file).is_file() or Path(file).suffix.lower() not in VIDEO_TYPES:
            self.status.setText("无法导入 · 请选择 MP4、MOV、MKV、AVI、WebM 或 M4V 视频。")
            return
        options=self.preset()
        dest=ROOT/"projects"/(datetime.now().strftime("%Y%m%d_%H%M%S_")+uuid.uuid4().hex[:5])
        self.start(lambda report:scan(file,dest,report,options),lambda p:self.load(dest,p),"import",file)

    def open_dir(self):
        os.startfile(self.folder)

    def show_original(self,folder=None):
        if self.worker:
            return
        self.stop_play()
        self.save()
        if not self.original:
            self.original=Original(self,ROOT)
            self.pages_stack.addWidget(self.original)
        if folder:
            self.original.open_folder(folder)
        self.pages_stack.setCurrentWidget(self.original)

    def open_project(self):
        file,_=QFileDialog.getOpenFileName(self,"打开项目",str(ROOT/"projects"),"项目 (project.json)")
        if not file:
            return
        try:
            self.save()
            p=json.loads(Path(file).read_text("utf8"))
            if p.get("type")=="novel_original":
                self.show_original(Path(file).parent)
                return
            if not p.get("shots") or not (Path(file).parent/"source.mp4").exists():
                raise ValueError("项目缺少分镜或源画面")
            if not Path(p["original"]).is_file():
                src,_=QFileDialog.getOpenFileName(self,"重新指定原视频以保留音轨")
                if not src:
                    return
                p["original"]=src
            self.load(Path(file).parent,p)
        except Exception as exc:
            QMessageBox.warning(self,"项目无法打开",str(exc))

    def load(self,folder,p):
        self.stop_play()
        self.loading=True
        self.save_timer.stop()
        self.assets.clear()
        self.folder,self.p=folder,p
        self.retry=self.output=None
        self.bar.setValue(0)
        self.percent.clear()
        self.setWindowTitle("映绘  V0.5  /  "+Path(p["original"]).name)
        self.status.setText("已载入项目 · 可先校对字幕，或直接预览离线画风")
        self.status.setToolTip("")
        self.info.setText(f'{len(p["shots"])} 镜  ·  {p["frames"]/FPS:.1f} 秒\n{p["subtitle_source"]}')
        self.list.clear()
        for i,s in enumerate(p["shots"]):
            icon=QIcon(str(folder/f"{i}_1.jpg"))
            self.list.addItem(QListWidgetItem(icon,f'{i+1:02}   {(s["b"]-s["a"])/FPS:.1f}s\n{timecode(round(s["a"]/FPS*1000))[3:8]}'))
        self.style.setCurrentText(p["style"])
        self.ratio.setCurrentText(p["ratio"])
        self.quality.setCurrentText(p["quality"])
        self.extra.setText(p["extra"])
        self.crop.setChecked(p["crop"])
        self.subs.setRowCount(len(p["captions"]))
        for i,(a,b,t) in enumerate(p["captions"]):
            for j,value in enumerate([timecode(a),timecode(b),t]):
                item=QTableWidgetItem(value)
                if j<2:
                    item.setFlags(item.flags() & ~Qt.ItemIsEditable)
                self.subs.setItem(i,j,item)
        self.view.setCurrentIndex(0)
        self.tabs.setCurrentIndex(0)
        self.loading=False
        self.list.setCurrentRow(0)
        self.update_assets()
        self.refresh_ui()
        QTimer.singleShot(0,self.show_frame)

    def selected(self,i):
        if self.loading or i<0:
            return
        self.current=i
        self.loading=True
        self.note.setPlainText(self.p["shots"][i]["note"])
        self.motion.setChecked(self.p["shots"][i].get("motion",False))
        self.loading=False
        self.sync_prompt()
        self.show_frame()
        self.show_asset()

    def sync_prompt(self):
        shot=self.p["shots"][self.current]
        self.prompt.setPlainText(shot.get("optimized") or prompt_for(self.p,shot))

    def invalidate(self,indices,frames=True):
        for i in indices:
            shot=self.p["shots"][i]
            if frames:
                shot.pop("frame",None)
                shot.pop("optimized",None)
                shot.pop("opt_key",None)
            shot.pop("clip",None)
        self.output=None
        self.retry=None

    def edit(self,*args):
        if self.loading or self.worker:
            return
        options=self.preset()
        self.canvas.setText(options["ratio"]+"   ·   "+options["quality"])
        if not self.p:
            self.status.setText("已预选  ·  "+options["style"]+"   /   "+options["ratio"]+"   /   "+options["quality"]+"，导入后自动应用。")
            return
        changes={k for k,v in options.items() if self.p[k]!=v}
        self.p.update(options)
        s=self.p["shots"][self.current]
        if changes:
            self.invalidate(range(len(self.p["shots"])),changes!={"quality"})
            if changes & {"style","extra"}:
                for a in self.p["assets"].values():
                    if not a["ref"]:
                        a.pop("file",None)
        note=self.note.toPlainText().strip()
        if s["note"]!=note:
            s["note"]=note
            self.invalidate([self.current])
        if self.motion.isChecked()!=s.get("motion",False):
            self.invalidate([self.current],False)
        s["motion"]=self.motion.isChecked()
        self.sync_prompt()
        self.save_timer.start(300)
        self.update_steps()
        if changes & {"ratio","crop","style"}:
            if self.view.currentIndex()!=1:
                self.view.setCurrentIndex(1)
                return
        if not self.timer.isActive() and self.view.currentIndex()!=0:
            self.show_frame()

    def save(self):
        self.save_timer.stop()
        if self.p and not self.worker:
            save_json(self.folder/"project.json",self.p)

    def change_sub(self,item):
        if self.loading or self.worker or item.column()!=2:
            return
        self.p["captions"][item.row()][2]=item.text()
        for i,s in enumerate(self.p["shots"]):
            dialog=" ".join(t for a,b,t in self.p["captions"] if a*FPS<s["b"]*1000 and b*FPS>s["a"]*1000)
            if s["dialog"]!=dialog:
                s["dialog"]=dialog
                self.invalidate([i])
        self.edit()

    def update_assets(self):
        self.assets.clear()
        for name,a in self.p["assets"].items():
            item=QListWidgetItem(a["kind"]+" · "+name)
            item.setData(Qt.UserRole,name)
            self.assets.addItem(item)
        self.assets.setCurrentRow(0)
        self.show_asset()

    def asset(self):
        it=self.assets.currentItem()
        if it:
            return self.p["assets"][it.data(Qt.UserRole)]

    def show_asset(self,*args):
        a=self.asset()
        self.replace.setEnabled(bool(a))
        for b in self.asset_actions:
            b.setEnabled(bool(a) and not self.worker)
        self.replace.setText(a["replace"] if a else "")
        if not a:
            self.orig.clear()
            self.refpic.setText("请先 AI 解析或手动添加素材")
            return
        name=self.assets.currentItem().data(Qt.UserRole)
        used=name in self.p["shots"][self.current]["assets"]
        self.orig.setText(("已关联本镜 · " if used else "未关联本镜 · ")+a["desc"][:68])
        path=self.folder/(a["ref"] or a.get("file") or f'{a["shot"]}_1.jpg')
        self.refpic.setPixmap(QPixmap(str(path)).scaled(220,96,Qt.KeepAspectRatio,Qt.SmoothTransformation))

    def add_asset(self):
        kind,ok=QInputDialog.getItem(self,"添加素材","素材类别",["人物","场景","道具"],0,False)
        if not ok:
            return
        name,ok=QInputDialog.getText(self,"添加素材","原片中的名称或外形描述")
        name=name.strip()
        if not ok or not name:
            return
        self.p["assets"].setdefault(name,dict(kind=kind,desc=name,replace="",shot=self.current,ref="",revision=0))
        names=self.p["shots"][self.current]["assets"]
        if name not in names:
            names.append(name)
            self.invalidate([self.current])
        self.update_assets()
        self.assets.setCurrentRow(list(self.p["assets"]).index(name))
        self.tabs.setCurrentIndex(1)
        self.edit()

    def link(self):
        if self.asset():
            name=self.assets.currentItem().data(Qt.UserRole)
            names=self.p["shots"][self.current]["assets"]
            names.remove(name) if name in names else names.append(name)
            self.invalidate([self.current])
            self.edit()
            self.show_asset()

    def invalidate_asset(self):
        name=self.assets.currentItem().data(Qt.UserRole)
        self.invalidate(i for i,s in enumerate(self.p["shots"]) if name in s["assets"])

    def replace_asset(self,text):
        if a:=self.asset():
            self.invalidate_asset()
            a["replace"]=text.strip()
            a.pop("file",None)
            self.edit()

    def set_reference(self):
        if a:=self.asset():
            path,_=QFileDialog.getOpenFileName(self,"选择定稿图","","图片 (*.jpg *.png *.jpeg *.webp)")
            if path:
                file="ref_"+uuid.uuid4().hex[:12]+".jpg"
                put_img(self.folder/file,read_img(path))
                self.invalidate_asset()
                a["ref"]=file
                self.edit()
                self.show_asset()

    def clear_reference(self):
        if a:=self.asset():
            self.invalidate_asset()
            a["revision"]+=1
            a["ref"]=""
            a.pop("file",None)
            self.edit()
            self.show_asset()

    def stop_play(self):
        self.timer.stop()
        self.play.setText("播放本镜")
        if self.cap is not None:
            self.cap.release()
            self.cap=None

    def display(self,im):
        if self.view.currentIndex()==1:
            im=render_filter(im,self.p["style"])
            w,h=(640,360) if self.p["ratio"]=="16:9" else (360,640)
            im=fit(im,w,h,self.p["crop"])
        self.monitor.show_image(im)

    def show_frame(self,*args):
        self.stop_play()
        if self.loading or not self.p:
            return
        s=self.p["shots"][self.current]
        index=self.view.currentIndex()
        path=self.folder/(s.get("frame" if index==2 else "clip","") if index>=2 else f"{self.current}_1.jpg")
        self.play.setEnabled(index!=2 and path.is_file())
        if not path.is_file():
            self.monitor.setText("当前镜头尚未生成，请先运行对应步骤")
            return
        if index==3:
            cap=cv2.VideoCapture(str(path))
            ok,im=cap.read()
            cap.release()
            if ok:
                self.display(im)
        else:
            self.display(read_img(path))

    def toggle(self):
        if self.timer.isActive():
            self.stop_play()
            return
        s=self.p["shots"][self.current]
        ai=self.view.currentIndex()==3
        path=self.folder/(s.get("clip","") if ai else "source.mp4")
        if not path.is_file():
            return
        self.cap=cv2.VideoCapture(str(path))
        if not ai:
            self.cap.set(cv2.CAP_PROP_POS_FRAMES,s["a"])
        self.left=int(self.cap.get(cv2.CAP_PROP_FRAME_COUNT)) if ai else s["b"]-s["a"]
        self.timer.start(round(1000/(self.cap.get(cv2.CAP_PROP_FPS) or 24)))
        self.play.setText("停止")

    def tick(self):
        ok,img=self.cap.read()
        if self.left<=0 or not ok:
            self.stop_play()
        else:
            self.display(img)
            self.left-=1

    def start(self,fn,finish,stage,target=None,working=None):
        if self.worker:
            return
        self.stop_play()
        self.save()
        self.status.setToolTip("")
        self.bar.setValue(0)
        self.percent.setText("0%")
        self.pausing=False
        self.running,self.target=stage,target
        self.phase={"all":"analysis","offline":"offline","one":"frames"}.get(stage,stage)
        self.retry=None
        self.output=None
        self.working=working
        self.status.setText("正在准备任务…")
        self.on_done=finish
        self.worker=Job(fn,self.keys.values())
        self.worker.progress.connect(self.progress)
        self.worker.finished.connect(self.finished)
        self.refresh_ui()
        self.worker.start()

    def interrupt(self):
        if not self.worker:
            return
        self.pausing=True
        self.worker.requestInterruption()
        self.status.setText("将在下一检查点暂停，已提交的生成请求可能仍会计费")
        self.refresh_ui()

    def refresh_snapshot(self,project):
        self.p=project
        chosen=self.assets.currentRow()
        self.update_assets()
        if 0<=chosen<self.assets.count():
            self.assets.setCurrentRow(chosen)
        self.loading=True
        self.note.setPlainText(project["shots"][self.current]["note"])
        self.loading=False
        self.sync_prompt()
        if not self.timer.isActive() and self.view.currentIndex()>=2:
            self.show_frame()

    def progress(self,t,n,phase,snapshot):
        if not self.worker:
            return
        if snapshot is not None:
            self.refresh_snapshot(snapshot)
        if phase:
            self.phase=phase
        if not self.pausing:
            self.status.setText(t)
        n=max(self.bar.value(),min(n,99))
        self.bar.setValue(n)
        self.percent.setText(f"{n}%")
        self.update_steps()

    def finished(self):
        job,self.worker=self.worker,None
        self.pausing=False
        if self.working is not None:
            self.refresh_snapshot(self.working)
            self.working=None
            self.save()
        if job.error:
            self.retry=(self.running,self.target,self.phase,job.paused)
            self.connection_issue=job.connection_error
            self.status.setText("导入已暂停 · 继续时重新导入" if job.paused and self.running=="import" else
                                "已暂停 · 点击继续任务" if job.paused else "任务未完成 · 已保留项目进度")
        else:
            self.bar.setValue(100)
            self.percent.setText("100%")
            self.status.setText("完成  ·  已自动保存")
        self.refresh_ui()
        if job.error:
            if not job.paused:
                QMessageBox.warning(self,"任务未完成",job.error[:800])
        else:
            self.on_done(job.result)
        self.running=self.phase=""
        self.update_steps()

    def done_export(self,path):
        self.output=(path,"filter" if self.running=="offline" else "ai")
        self.update_steps()
        self.status.setText("导出成功  ·  "+str(path))
        self.status.setToolTip(str(path))
        if QMessageBox.question(self,"导出成功",f"已生成 {path.name}\n打开项目文件夹？")==QMessageBox.Yes:
            self.open_dir()

    def offline(self):
        if not self.p:
            self.choose()
            return
        self.start(lambda r:export(self.folder,self.p,[],r),self.done_export,"offline")

    def redo(self):
        self.ai("one",self.current)

    def ai(self,stage,target=None,resume=False):
        if self.worker or not self.p:
            return
        p,folder=deepcopy(self.p),self.folder
        shots=[p["shots"][target]] if stage=="one" else p["shots"]
        tracking="video" in AI_INPUTS[stage] and any(s.get("motion") for s in shots)
        stages=needed(self.cfg,AI_INPUTS[stage],tracking)
        try:
            validate(self.cfg,stages)
            engine=Engines(self.cfg,self.keys)
        except ValueError as e:
            QMessageBox.warning(self,"引擎设置",str(e))
            return
        providers=list(dict.fromkeys(selection(self.cfg,k)[0] for k in stages))
        providers=[k for k in providers if k!="local"]
        names=services(self.cfg)
        missing=[names[k] for k in providers if protocol(self.cfg,k) in ("cloud","ark") and not self.keys.get(k)]
        if missing:
            QMessageBox.information(self,"需要个人密钥","请在引擎设置中填写 "+"、".join(missing)+" 的 API Key。")
            self.settings()
            return
        msg="本次将调用已选模型，复用已完成的镜头。"
        if stage=="one":
            msg=f"将处理第 {target+1} 镜的首帧与视频。"
        if tracking:
            msg+="\n已勾选跟随原动作的镜头会上传去除声音的原片片段至百炼临时存储，并调用 "+model_id(self.cfg,"motion")+"，可能按输入和输出时长收费。"
        if providers:
            destinations=[names[k]+(" ("+address(self.cfg,k)+")" if address(self.cfg,k) else "") for k in providers]
            msg+="\n所选服务将接收对应的图片、提示词或对白文字，可能产生费用。\n"+"、".join(destinations)+"。"
            if "video" in stages and self.cfg["video"]=="cloud" and self.cfg["cloud_vid"]=="wan2.6-i2v-flash" and (not tracking or model_id(self.cfg,"motion")==MOTION):
                seconds=sum(max(2,(s["b"]-s["a"]+23)//24) for s in shots if not s.get("motion"))
                edits=sum(max(2,(s["b"]-s["a"])/24) for s in shots if s.get("motion"))
                cost=seconds*(.15 if p["quality"]=="720P" else .25)+edits*(1.2 if p["quality"]=="720P" else 2)
                msg+=f"\n全部重新生成时，仅视频步骤约 {cost:.2f} 元，另计图片和解析，实际以服务商为准。"
        if QMessageBox.question(self,"确认生成",msg+"\n继续吗？",QMessageBox.Yes|QMessageBox.No,QMessageBox.No)!=QMessageBox.Yes:
            return
        def task(report):
            last=0
            def advance(t,n,phase="analysis"):
                nonlocal last
                now=time.monotonic()
                snapshot=None
                if phase!="export" and now-last>=0.5:
                    snapshot=deepcopy(p)
                    last=now
                if stage=="all":
                    a,b={"analysis":(0,18),"assets":(18,32),"frames":(32,52),"video":(52,90),"export":(90,100)}[phase]
                elif stage=="analysis" or stage=="assets":
                    a,b=0,100
                elif stage=="frames":
                    a,b=(0,35) if phase=="assets" else (35,100)
                else:
                    a,b={"assets":(0,20),"frames":(20,50),"video":(50,100)}[phase]
                report(t,a+(b-a)*n//100,phase,snapshot)
            if stage in ("analysis","all"):
                analyze(p,folder,engine,advance)
                if stage=="analysis":
                    return
            if stage=="one" and not resume:
                p["shots"][target]["revision"]+=1
            clips=generate(p,folder,engine,advance,stage,target)
            if stage=="all":
                report("正在准备合成",90,"export",deepcopy(p))
                return export(folder,p,clips,lambda text,value:advance(text,value,"export"))
        def finish(path):
            self.sync_prompt()
            if stage in ("analysis","assets"):
                self.tabs.setCurrentIndex(1)
            elif stage=="frames":
                self.view.setCurrentIndex(2)
            else:
                self.view.setCurrentIndex(3)
                if path:
                    self.done_export(path)
            self.show_frame()
        self.start(task,finish,stage,target,p)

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
        self.save()
        self.stop_play()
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
            assert studio.tabs.isEnabled() and studio.main_action.isEnabled()
            studio.grab().save(str(test/"home.png"))
            studio.show_original()
            app.processEvents()
            assert studio.original.tabs.count()==4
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
            run("-i",original/movie,"-map","0:v:0","-map","0:a:0","-map","0:s:0","-c","copy","-f","null","-")
            studio.original.back()
            for i in range(3):
                studio.tabs.setCurrentIndex(i)
                assert studio.empty_buttons[i].isVisible()
            studio.ratio.items[1].click()
            studio.quality.items[1].click()
            p=scan(src,test,lambda *a:None,studio.preset())
            assert len(p["shots"])==2 and len(p["captions"])==2
            studio.load(test,p)
            app.processEvents()
            assert studio.ratio.currentText()=="16:9" and studio.quality.currentText()=="1080P"
            assert studio.steps["analysis"].isEnabled()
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
            run("-i",out,"-map","0:a:0","-map","0:s:0","-c","copy","-f","null","-")
            log.write_text("PASS  V0.5 GUI, novel import + reopen + export, presets, 3 modes, 8 slots, providers, model library, workflows, FFmpeg, Vosk, ONNX, 2 shots, 96 frames, 720x1280, audio + subtitles","utf8")
        except Exception:
            log.write_text(traceback.format_exc(),"utf8")
            sys.exit(1)
        sys.exit(0)
    studio=Studio()
    studio.show()
    if imported and imported.is_file():
        QTimer.singleShot(100,lambda:studio.import_file(str(imported)))
    sys.exit(app.exec())
