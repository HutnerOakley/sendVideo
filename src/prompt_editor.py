"""Remake template editor. Changes stay in memory until the user saves."""
from copy import deepcopy
from difflib import unified_diff
import json
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QWidget,QLabel,QTreeWidget,QTreeWidgetItem,QLineEdit,QPlainTextEdit,
    QVBoxLayout,QHBoxLayout,QFileDialog,QMessageBox,QSizePolicy)
from widgets import label,button,row,combo
from panels import Form,pick
from media import save_json
from routing import selection,active_slots,ASSETS
from prompt_rules import (GROUPS,SLOTS,TEMPLATES,VARIABLES,HELP,template,default_rule,validate_rule,expand,style_values)
from remake import title,visual_description,shot_values,words,render_prompt,chunks,segment_text
from quality import analysis_prompt,sample_count
from production import image_inputs,sheet_prompt,slot

def split_key(tag):
    model,_,key=tag.rpartition("|")
    return model,key

def validate_import(data):
    if not isinstance(data,dict) or not data:
        raise ValueError("需要模板名称与正文组成的 JSON 对象")
    for tag,value in data.items():
        validate_rule(split_key(tag)[1],value)

def preview_text(win,key,model,opts):
    p=win.p
    sample=dict(名称="旅人",描述="银发蓝衣",动作="举伞",起始="握伞站立",结束="举伞停稳",要求="镜头缓慢推进",
                时长=5,资产="青色纸伞",全局="清晨",画风="水墨",对白="等一等",视图="侧面",问题="手掌脱离伞柄",修复="保持手握伞柄")
    text=template(opts,key,model)
    if not p:
        return "示例数据 · 未打开项目\n"+expand(text,sample)
    i=win.current
    s=p["shots"][i]
    prefix=f"项目 · 第 {i+1} 镜  |  本地展开，未调用模型\n"
    if key in GROUPS["01  原片解析"]:
        times=s.get("samples") or [j/(sample_count(s,opts)-1) for j in range(sample_count(s,opts))]
        return prefix+analysis_prompt(opts,model,p,i,times)
    values=shot_values(p,s,key=="分镜图片")
    if SLOTS[key]=="asset" or key=="资产要求优化":
        kind={"人物三视图":"人物","面部特写":"人物","人物表情设定":"人物","道具设定图":"道具","场景设定图":"场景"}.get(key)
        book=p["assets"]
        match=next((book[k] for k in [win.editing_key,*s["assets"],*book] if k in book and
                    (not kind or book[k]["kind"]==kind)),None)
        if not match:
            return "没有对应的项目资产，以下使用示例\n"+expand(text,sample)
        values.update(名称=title(match),描述=visual_description(match),要求=match["replace"],
                      视图="微笑" if key=="人物表情设定" else "侧视图")
        prefix="项目资产 · "+title(match)+"  |  按模板重建的预览，已保存的自定义词保留\n"
        if SLOTS[key]=="asset":
            prefix+=expand(template(opts,"全片视觉风格规范",model),values)+"。"
        return prefix+expand(text,values)
    if key in ("分镜图片","分镜视频","视频负面提示词","图片负面提示词","负面提示词"):
        a,b,c=words(p,s,opts,model,model)
        x=dict(s,still=a,video=b,negative=c)
        prefix+="按模板重建的预览 · 实发内容受锁定、手写词与 AI 优化影响\n"
        if key in ("分镜图片","图片负面提示词","负面提示词"):
            prompt,refs=image_inputs(p,x,opts,"上镜尾帧" if i and s.get("continuity") else "",model)
            return prefix+(sheet_prompt(prompt) if len(refs)>1 and model in opts.get("single",[]) else prompt)
        return prefix+render_prompt(p,x,opts,True,model)
    if key in ("动作时间规划","长镜头分段规划","首尾帧衔接"):
        sizes=chunks(s,opts.get("seconds",5))
        a,b,c=words(p,s,opts,model,model)
        x=dict(s,video=s["video"] or b,negative=s["negative"] or c)
        return prefix+expand(text,values)+"\n\n"+"\n\n".join(segment_text(p,x,opts,model,j,sizes) for j in range(len(sizes)))
    if key=="智能质量修复":
        values.update(问题=s.get("qc") or "示例 · 持握不稳",修复="；".join(x["fix"] for x in s.get("qc_details",[])) or "示例 · 持续握紧伞柄")
    if key=="全片要求优化":
        values["要求"]=p["extra"]
    return prefix+expand(text,values)

class PromptEditor(Form):
    def __init__(self,win):
        super().__init__(win,"AI 提示词模板管理   /   仅 AI 翻拍","保存全部",(1080,795))
        self.win=win
        self.opts=deepcopy(win.opts)
        self.book=self.opts.setdefault("templates",{})
        self.history=self.opts.setdefault("versions",{})
        self.original=deepcopy(self.book)
        self.tag=""
        self.nodes={}
        body=QWidget()
        layout=QHBoxLayout(body)
        layout.setContentsMargins(0,0,0,0)
        left=QVBoxLayout()
        layout.addLayout(left)
        self.find=QLineEdit()
        self.find.setPlaceholderText("搜索模板或用途")
        left.addWidget(self.find)
        self.tree=QTreeWidget()
        self.tree.setFixedWidth(210)
        self.tree.setHeaderHidden(True)
        self.tree.setIndentation(14)
        self.tree.setStyleSheet("QTreeWidget{background:#191e2a;border:1px solid #393e51} QTreeWidget::item{height:28px;padding-left:3px} QTreeWidget::item:selected{background:#514078;color:white}")
        for group,keys in GROUPS.items():
            section=QTreeWidgetItem(self.tree,[group])
            section.setFlags(Qt.ItemIsEnabled)
            section.setForeground(0,QColor("#b2a3ff"))
            for k in keys:
                node=QTreeWidgetItem(section,[k])
                node.setData(0,Qt.UserRole,k)
                self.nodes[k]=node
        self.tree.expandAll()
        left.addWidget(self.tree,1)
        left.addWidget(label("● 自定义    * 待保存"))
        panel=QVBoxLayout()
        layout.addLayout(panel,1)
        self.title=label("","heading")
        self.info=label("")
        panel.addWidget(self.title)
        panel.addWidget(self.info)
        self.model=combo(["通用模板"])
        self.model.setEditable(True)
        mids=[selection(win.cfg,s)[1] for s in active_slots(win.cfg)]
        self.model.addItems(list(dict.fromkeys(m for m in mids+[split_key(t)[0] for t in self.book] if m)))
        self.model.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Fixed)
        self.model.setMinimumContentsLength(14)
        self.model.setSizeAdjustPolicy(self.model.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        panel.addLayout(row(QLabel("适用模型"),self.model,button("使用当前模型",self.use_model)))
        self.chips=QHBoxLayout()
        self.chips.setSpacing(3)
        panel.addLayout(self.chips)
        self.edit=QPlainTextEdit()
        self.edit.setMinimumHeight(126)
        self.edit.setToolTip("点击上方变量即可插入。通用模板用于各模型，专属模板仅匹配对应模型 ID。")
        panel.addWidget(self.edit,1)
        self.status=label("")
        panel.addWidget(self.status)
        self.tabs=combo(["项目预览","对比内置","对比上次保存"])
        panel.addLayout(row(self.tabs,button("刷新预览",self.preview),None,button("历史版本",self.revert),button("恢复默认",self.reset)))
        self.preview_box=QPlainTextEdit()
        self.preview_box.setReadOnly(True)
        self.preview_box.setMinimumHeight(128)
        panel.addWidget(self.preview_box,1)
        panel.addWidget(label("切换模板自动暂存。保存后用于后续新生成的内容。已锁定及手写的提示词保持原样。"))
        self.add(body)
        self.actions.insertWidget(0,button("导入 JSON",self.import_file))
        self.actions.insertWidget(1,button("导出 JSON",self.export_file))
        self.edit.textChanged.connect(self.draft)
        self.tabs.currentIndexChanged.connect(self.preview)
        self.find.textChanged.connect(self.search)
        self.tree.currentItemChanged.connect(self.select)
        self.model.currentTextChanged.connect(self.select)
        self.tree.setCurrentItem(self.nodes["原视频理解"])

    def mid(self):
        m=self.model.currentText().strip()
        return "" if m=="通用模板" else m

    def key(self):
        return split_key(self.tag)[1]

    def role(self):
        key=self.key()
        role=SLOTS[key]
        if key=="智能质量修复":
            return "video"
        if key=="资产补充视图" and self.win.p:
            a=self.win.p["assets"].get(self.win.editing_key)
            if a:
                return ASSETS[a["kind"]]
        if role=="vision":
            return role
        if role=="opt":
            return slot(self.win.cfg)
        if role=="asset":
            return {"场景设定图":"scene","道具设定图":"prop"}.get(key,"person")
        return "video" if key in ("分镜视频","视频负面提示词","长镜头分段规划","动作时间规划") else "image"

    def use_model(self):
        self.model.setCurrentText(selection(self.win.cfg,self.role())[1] or "通用模板")

    def search(self,text):
        for key,node in self.nodes.items():
            node.setHidden(text.strip().lower() not in (key+HELP[key]+node.parent().text(0)).lower())
        for i in range(self.tree.topLevelItemCount()):
            node=self.tree.topLevelItem(i)
            node.setHidden(all(node.child(j).isHidden() for j in range(node.childCount())))
            if text:
                node.setExpanded(True)

    def markers(self):
        prefix=self.mid()+"|" if self.mid() else ""
        for k,node in self.nodes.items():
            tag=prefix+k
            mark=" *" if self.book.get(tag)!=self.original.get(tag) else "  ●" if tag in self.book else ""
            node.setText(0,k+mark)

    def select(self,*_):
        item=self.tree.currentItem()
        key=item.data(0,Qt.UserRole) if item else None
        if not key:
            return
        m=self.mid()
        self.tag=(m+"|" if m else "")+key
        self.markers()
        self.title.setText(key+"     ·     "+item.parent().text(0))
        self.info.setText(HELP[key]+"    |    当前环节  "+selection(self.win.cfg,self.role())[1])
        self.edit.blockSignals(True)
        self.edit.setPlainText(template(self.opts,key,m))
        self.edit.blockSignals(False)
        while self.chips.count():
            old=self.chips.takeAt(0).widget()
            old.hide()
            old.deleteLater()
        for field in VARIABLES[key]:
            b=button(field,lambda v=field:self.edit.insertPlainText("{{"+v+"}}"))
            b.setStyleSheet("QPushButton{padding:4px;color:#c8bcff}")
            b.setToolTip("插入 {{"+field+"}}")
            self.chips.addWidget(b)
        self.preview()

    def draft(self):
        tag=self.tag
        text=self.edit.toPlainText()
        self.book.pop(tag,None)
        if text!=template(self.opts,self.key(),self.mid()):
            self.book[tag]=text
        self.markers()
        self.preview()

    def preview(self,*_):
        key=self.key()
        if not key:
            return
        text=self.edit.toPlainText()
        m=self.mid()
        try:
            validate_rule(key,text)
            mode=self.tabs.currentIndex()
            if mode:
                base=default_rule(key,m) if mode==1 else template({"templates":self.original},key,m)
                view="\n".join(unified_diff(base.splitlines(),text.splitlines(),"原文","当前",lineterm="")) or "内容相同"
            else:
                view=preview_text(self.win,key,m,self.opts)
            limit=self.opts.get("limit",1300)
            origin="自定义" if self.tag in self.book else "模型专用" if default_rule(key,m)!=TEMPLATES[key] else "通用"
            self.status.setText(f"{origin}    ·    正文 {len(text)} 字    ·    分镜上限 {limit} 字，视频最多 1350 字")
            self.status.setStyleSheet("color:#91d6be")
        except ValueError as exc:
            self.status.setText(str(exc))
            self.status.setStyleSheet("color:#ffbd80")
            view="请先修正提示词。"
        self.preview_box.setPlainText(view)

    def reset(self):
        self.book.pop(self.tag,None)
        self.select()

    def revert(self):
        rows=self.history.get(self.tag,[])
        if not rows:
            self.status.setText("此模板尚无历史版本")
            return
        n=pick(self,"恢复历史版本",{i:f"{i+1}  {v[:56]}" for i,v in enumerate(rows)})
        if n is not None:
            self.edit.setPlainText(rows[n])

    def import_file(self):
        path,_=QFileDialog.getOpenFileName(self,"导入提示词","","JSON (*.json)")
        if path:
            try:
                data=json.loads(Path(path).read_text("utf-8-sig"))
                validate_import(data)
            except (ValueError,OSError) as exc:
                QMessageBox.warning(self,"未导入",str(exc))
                return
            self.book.update(data)
            self.select()
            self.status.setText(f"已暂存 {len(data)} 项，保存全部后生效")

    def export_file(self):
        try:
            validate_import({**TEMPLATES,**self.book})
        except ValueError as exc:
            QMessageBox.warning(self,"请检查模板",str(exc))
            return
        path,_=QFileDialog.getSaveFileName(self,"导出提示词","SendVideo-templates.json","JSON (*.json)")
        if path:
            save_json(Path(path),{**TEMPLATES,**self.book})

    def accept(self):
        changed=[t for t in self.original.keys()|self.book.keys() if self.book.get(t)!=self.original.get(t)]
        try:
            for tag in changed:
                if tag in self.book:
                    validate_rule(split_key(tag)[1],self.book[tag])
        except ValueError as exc:
            QMessageBox.warning(self,"请检查模板",tag+" · "+str(exc))
            return
        for tag in changed:
            m,k=split_key(tag)
            self.history.setdefault(tag,[]).append(template({"templates":self.original},k,m))
        super().accept()

