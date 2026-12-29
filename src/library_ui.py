"""Provider, model and workflow editors. All edits stay in the settings dialog until Apply."""
import uuid
from pathlib import Path
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QWidget,QDialog,QHBoxLayout,QVBoxLayout,QFormLayout,QLabel,
    QComboBox,QLineEdit,QCheckBox,QPushButton,QTableWidget,QTableWidgetItem,QHeaderView,
    QFileDialog,QMessageBox,QInputDialog,QMenu)
from routing import (services,protocol,address,PROTOCOLS,SERVICES,SLOTS,KINDS,MODELS,STAGES,
    api_base,base_stage,model_list,selection,assign,category,workflow,forget_provider,supported)

def btn(text,fn):
    b=QPushButton(text)
    b.clicked.connect(lambda checked=False:fn())
    return b

def line(*widgets):
    h=QHBoxLayout()
    for widget in widgets:
        if widget is None:
            h.addStretch()
        else:
            h.addWidget(widget)
    return h

def choice(items):
    box=QComboBox()
    for key,title in items.items():
        box.addItem(title,key)
    return box

def table(labels,stretch):
    t=QTableWidget(0,len(labels))
    t.setHorizontalHeaderLabels(labels)
    t.verticalHeader().hide()
    t.setEditTriggers(QTableWidget.NoEditTriggers)
    t.setSelectionBehavior(QTableWidget.SelectRows)
    t.setSelectionMode(QTableWidget.SingleSelection)
    t.setAlternatingRowColors(True)
    t.verticalHeader().setDefaultSectionSize(40)
    for i in range(len(labels)):
        t.horizontalHeader().setSectionResizeMode(i,QHeaderView.Stretch if i in stretch else QHeaderView.ResizeToContents)
    return t

def populate(t,rows,selected=None):
    t.setRowCount(0)
    target=0
    for i,(key,values) in enumerate(rows):
        t.insertRow(i)
        for col,value in enumerate(values):
            item=QTableWidgetItem(value)
            item.setToolTip(value)
            item.setData(Qt.UserRole,key)
            t.setItem(i,col,item)
        if key==selected:
            target=i
    if t.rowCount():
        t.selectRow(target)

def current(t):
    if t.currentRow()>=0:
        return t.item(t.currentRow(),0).data(Qt.UserRole)

def modal(parent,title,fields,validate):
    d=QDialog(parent)
    d.setWindowTitle(title)
    d.setMinimumWidth(500)
    form=QFormLayout(d)
    form.setSpacing(12)
    for name,widget in fields:
        form.addRow(name,widget)
    def ok():
        try:
            validate()
        except ValueError as e:
            QMessageBox.warning(d,"请检查",str(e))
            return
        d.accept()
    save=btn("确定",ok)
    save.setObjectName("primary")
    form.addRow(line(None,btn("取消",d.reject),save))
    return d.exec()

class Management:
    def build_pages(self):
        self.lib_source=QComboBox()
        self.lib_source.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.lib_source.setMinimumWidth(154)
        self.lib_source.currentIndexChanged.connect(self.list_models)
        self.search=QLineEdit()
        self.search.setPlaceholderText("搜索模型名称或 ID")
        self.search.textChanged.connect(self.list_models)
        self.kind_filter=choice({"":"全部类型",**KINDS})
        self.kind_filter.currentIndexChanged.connect(self.list_models)
        self.stars=QCheckBox("仅收藏")
        self.stars.toggled.connect(self.list_models)
        self.library=table(["收藏","显示名称","模型 ID","类型"],[1,2])
        self.library.cellDoubleClicked.connect(lambda *_:self.edit_model())
        self.accounts=table(["供应商","接口协议","服务地址","密钥"],[0,2])
        self.accounts.cellDoubleClicked.connect(lambda *_:self.edit_account())
        self.flows=table(["工作流","用途","位置"],[0,2])
        def page(title,tip):
            w=QWidget()
            v=QVBoxLayout(w)
            v.setSpacing(12)
            note=QLabel(tip)
            note.setWordWrap(True)
            note.setObjectName("hint")
            v.addWidget(note)
            self.tabs.addTab(w,title)
            return v
        v=page("供应商","可添加多个同协议服务。切换地址或协议会清空对应密钥。密钥仅在本次运行有效。")
        v.addLayout(line(btn("＋ 添加供应商",lambda:self.edit_account(True)),btn("编辑",self.edit_account),
                         btn("删除",self.delete_account),None,btn("测试连接",lambda:self.fetch("connect")),
                         btn("获取模型",lambda:self.fetch("list"))))
        v.addWidget(self.accounts)
        v=page("模型库","从供应商获取可见模型，也可直接添加。未知类型可手动分类。双击编辑显示名称和分类。")
        v.addLayout(line(self.lib_source,btn("刷新模型",lambda:self.fetch("list",True)),None,
                         btn("＋ 添加模型",lambda:self.edit_model(True))))
        v.addLayout(line(self.search,self.kind_filter,self.stars))
        v.addWidget(self.library)
        test=QPushButton("测试模型")
        menu=QMenu(test)
        for action,title in [("check","检查模型可见性"),("static","兼容性检查 · 不联网"),("trial","实际调用 · 可能收费")]:
            menu.addAction(title,lambda checked=False,a=action:self.use_model(False,a))
        test.setMenu(menu)
        v.addLayout(line(btn("☆ 收藏 / 取消",self.star),btn("编辑",self.edit_model),btn("移除",self.remove_model),None,test,
                         btn("用于生成环节",self.use_model)))
        v=page("本地工作流","登记可信的 ComfyUI API 格式 JSON 文件。保留原文件位置，输入需包含 $image 和 $prompt。内置模板始终保留。")
        v.addLayout(line(btn("＋ 图片工作流",lambda:self.add_flow("image")),
                         btn("＋ 视频工作流",lambda:self.add_flow("video")),None,
                         btn("检查节点与权重",self.check_flow)))
        v.addWidget(self.flows)
        v.addLayout(line(btn("更换文件",self.replace_flow),btn("移除登记",self.remove_flow),None,
                         btn("用于生成环节",lambda:self.use_model(True))))
        self.tabs.currentChanged.connect(self.page_changed)

    def page_changed(self,i):
        self.check_all.setVisible(i==0)
        self.refresh_tables()

    def refresh_tables(self,key=None):
        cfg,keys=self.values()
        old=key or self.lib_source.currentData()
        self.lib_source.blockSignals(True)
        self.lib_source.clear()
        rows=[]
        for k,name in services(cfg).items():
            self.lib_source.addItem("本地 Ollama" if k=="local" else name,k)
            proto={"cloud":"百炼","ark":"火山方舟","local":"Ollama / ComfyUI"}.get(k,PROTOCOLS.get(protocol(cfg,k)))
            url={"cloud":cfg["workspace"] or "百炼 · 北京","ark":"方舟 · 北京","local":"本机服务"}.get(k,address(cfg,k))
            rows.append((k,[name,proto,url or "待填写","—" if k=="local" else "已填" if keys.get(k) else "未填"]))
        populate(self.accounts,rows,key or current(self.accounts) or "cloud")
        self.lib_source.setCurrentIndex(max(0,self.lib_source.findData(old or "cloud")))
        self.lib_source.blockSignals(False)
        self.list_models()
        rows=[(s+".json",[s+".json",KINDS[s],"内置 · workflows/"+s+".json"]) for s in ("image","video")]
        rows.extend((n,[n,KINDS[v["kind"]],v["path"]]) for n,v in cfg["flows"].items())
        populate(self.flows,rows,current(self.flows))

    def edit_account(self,new=False):
        k=None if new else current(self.accounts)
        if not new and not k:
            return
        if k=="local":
            a,b=(QLineEdit(self.fields[t].text()) for t in ("ollama","comfy"))
            def valid_ports():
                if any(not w.text().isdecimal() or not 1<=int(w.text())<=65535 for w in (a,b)):
                    raise ValueError("端口应在 1 到 65535 之间")
            if modal(self,"本地服务",[("Ollama 端口",a),("ComfyUI 端口",b)],valid_ports):
                self.fields["ollama"].setText(a.text())
                self.fields["comfy"].setText(b.text())
            return
        cfg,keys=self.values()
        name=QLineEdit(services(cfg).get(k,""))
        proto=choice(PROTOCOLS)
        proto.setCurrentIndex(max(0,proto.findData(protocol(cfg,k))))
        url=QLineEdit(address(cfg,k) if k else "")
        url.setPlaceholderText("HTTPS 基础地址，含协议所需的版本路径")
        secret=QLineEdit(keys.get(k,""))
        secret.setEchoMode(QLineEdit.Password)
        secret.setPlaceholderText("仅本次运行有效")
        url.textChanged.connect(secret.clear)
        proto.currentIndexChanged.connect(secret.clear)
        fields=[]
        custom=k not in SERVICES
        if custom:
            def update_hint():
                url.setPlaceholderText({"custom":"https://example.com/v1","gateway":"https://example.com/api/v3",
                                        "cloud":"https://example.com （百炼根地址）"}[proto.currentData()])
            proto.currentIndexChanged.connect(update_hint)
            update_hint()
            fields.extend([("供应商名称",name),("兼容协议",proto),("API 基础地址",url)])
        elif k in ("custom","gateway"):
            fields.append(("API 基础地址",url))
        elif k=="cloud":
            url.setText(cfg["workspace"])
            secret.setText(keys.get(k,""))
            url.setPlaceholderText("工作空间 ID，可留空")
            fields.append(("工作空间 ID",url))
        fields.append(("API Key",secret))
        auto=QCheckBox("确定后自动获取可见模型（只读请求）")
        auto.setChecked(True)
        fields.append(("",auto))
        def valid():
            if custom:
                if not name.text().strip() or any(name.text().strip()==n for i,n in services(cfg).items() if i!=k):
                    raise ValueError("请填写不重复的供应商名称")
                if proto.currentData()=="custom" and any(cfg[p+"video"]==k for p in ("","cloud_","mixed_")):
                    raise ValueError("该服务已用于视频，请先更换视频供应商。")
            if custom or k in ("custom","gateway"):
                api_base(url.text())
            if k=="cloud" and not all(i.isascii() and (i.isalnum() or i=="-") for i in url.text().strip()):
                raise ValueError("工作空间仅填写 ID")
        if not modal(self,"添加供应商" if new else "编辑 · "+services(cfg)[k],fields,valid):
            return
        if custom:
            if new:
                k="p_"+uuid.uuid4().hex[:12]
                self.keys[k]=QLineEdit()
            if not new and (url.text().strip()!=address(cfg,k) or proto.currentData()!=protocol(cfg,k)):
                self.cfg["catalog"].pop(k,None)
            self.cfg["providers"][k]=dict(name=name.text().strip(),protocol=proto.currentData(),url=api_base(url.text()))
        elif k=="cloud":
            self.fields["workspace"].setText(url.text().strip())
        elif k!="ark":
            self.fields[k+"_url"].setText(api_base(url.text()))
        self.keys[k].setText(secret.text().strip())
        self.switch(self.cfg["mode"])
        self.refresh_tables(k)
        self.footer.setText("已更新。可点「获取模型」或在生成配置中选择此供应商，最后应用设置。")
        if auto.isChecked() and (secret.text().strip() or protocol(self.cfg,k) not in ("cloud","ark")):
            self.fetch("list")

    def delete_account(self):
        k=current(self.accounts)
        if k not in self.cfg["providers"]:
            self.footer.setText("内置协议保留，可通过编辑清空密钥。")
            return
        if QMessageBox.question(self,"删除供应商","移除此供应商和它的模型库？引用它的环节将恢复默认，请重新核对。",QMessageBox.Yes|QMessageBox.No,QMessageBox.No)!=QMessageBox.Yes:
            return
        forget_provider(self.cfg,k)
        self.keys.pop(k).clear()
        self.switch(self.cfg["mode"])
        self.refresh_tables()

    def list_models(self,*args,select=None):
        key=self.lib_source.currentData()
        if not key:
            return
        term=self.search.text().strip().lower()
        kind=self.kind_filter.currentData()
        rows=[]
        for mid,entry in model_list(self.cfg,key).items():
            if self.stars.isChecked() and not entry.get("star"):
                continue
            if kind and entry["kind"]!=kind:
                continue
            name=entry.get("name","")
            if term not in (mid+" "+name).lower():
                continue
            rows.append((mid,["★" if entry.get("star") else "☆",name or "—",mid,KINDS[entry["kind"]]]))
        populate(self.library,rows,select or current(self.library))

    def star(self):
        key=self.lib_source.currentData()
        mid=current(self.library)
        if mid:
            record=model_list(self.cfg,key)[mid]
            record["star"]=not record.get("star")
            self.cfg["catalog"].setdefault(key,{})[mid]=record
            self.list_models()
            self.fill_choices()

    def edit_model(self,new=False,stage=None):
        key=self.routes[stage].currentData() if stage else self.lib_source.currentData()
        if not key:
            return
        if stage and key=="local" and base_stage(stage)!="vision":
            self.tabs.setCurrentIndex(3)
            return
        old="" if new else current(self.library)
        if old is None:
            return
        records=model_list(self.cfg,key)
        record=records.get(old,{})
        mid=QLineEdit(old)
        mid.setPlaceholderText("输入供应商提供的准确模型 ID")
        name=QLineEdit(record.get("name",""))
        name.setPlaceholderText("可选，便于搜索")
        kind=choice(KINDS)
        kind.setCurrentIndex(kind.findData(category(stage) if stage else record.get("kind","any")))
        favorite=QCheckBox("加入收藏")
        favorite.setChecked(record.get("star",False))
        def valid():
            v=mid.text().strip()
            if not v or any(ch.isspace() for ch in v):
                raise ValueError("请填写不含空格的模型 ID")
            if v!=old and v in records and not stage:
                raise ValueError("已存在此 ID，可直接编辑该条目。")
        if not modal(self,("添加模型" if new else "编辑模型")+" · "+services(self.cfg)[key],
                     [("模型 ID",mid),("显示名称",name),("模型类型",kind),("",favorite)],valid):
            return
        val=mid.text().strip()
        entries=self.cfg["catalog"].setdefault(key,{})
        if old and old!=val:
            entries[old]={"hidden":True}
            self.replace_id(key,old,val)
        entries[val]=dict(kind=kind.currentData(),name=name.text().strip(),star=favorite.isChecked())
        if stage:
            self.models[stage].setCurrentText(val)
            self.refresh_tables(key)
        self.fill_choices()
        self.search.clear()
        self.kind_filter.setCurrentIndex(0)
        self.stars.setChecked(False)
        self.list_models(select=val)
        self.footer.setText("已加入模型库，点击「应用设置」保存。")

    def replace_id(self,key,old,val):
        for stage,field in MODELS.get(key,{}).items():
            if self.cfg[field]==old:
                self.cfg[field]=val
        saved=self.cfg["chosen"].get(key,{})
        for s in saved:
            if saved[s]==old:
                saved[s]=val
        for slots in self.cfg["slots"].values():
            for s,pair in slots.items():
                if pair==[key,old]:
                    pair[1]=val
        self.switch(self.cfg["mode"])

    def remove_model(self):
        mid=current(self.library)
        key=self.lib_source.currentData()
        if mid and QMessageBox.question(self,"移除模型","从列表移除 "+mid+"？已填入环节的 ID 仍然有效。")==QMessageBox.Yes:
            self.cfg["catalog"].setdefault(key,{})[mid]={"hidden":True}
            self.list_models()
            self.fill_choices()

    def use_model(self,flow=False,test=None):
        mid=current(self.flows if flow else self.library)
        if not mid:
            return
        key="local" if flow else self.lib_source.currentData()
        kind=self.flow_kind(mid) if flow else model_list(self.cfg,key)[mid]["kind"]
        choices=[s for s in SLOTS if supported(self.cfg,key,s) and
                 (not flow or base_stage(s)==kind) and (flow or key!="local" or base_stage(s)=="vision")]
        choices.sort(key=lambda s:category(s)!=kind)
        title,ok=QInputDialog.getItem(self,"测试模型" if test else "分配模型",
                                     "选择测试用途（不更改生成配置）" if test else "选择环节（需要时自动开启混合或高级配置）",
                                     [SLOTS[s] for s in choices],0,False)
        if not ok:
            return
        s=next(t for t in choices if SLOTS[t]==title)
        if test:
            self.probe_account(key,s,mid,test)
            return
        mode=self.cfg["mode"]
        if (key=="local" and mode=="cloud") or (key!="local" and mode=="local"):
            for t in STAGES:
                self.cfg["mixed_"+t]=self.cfg[t]
            self.switch("mixed")
        if s not in STAGES:
            self.advanced.setChecked(True)
        assign(self.cfg,s,key,mid)
        self.switch(self.cfg["mode"])
        self.tabs.setCurrentIndex(0)
        self.scroll.ensureWidgetVisible(self.models[s])
        self.footer.setText("已分配到「"+SLOTS[s]+"」，请检查其他环节并应用设置。")

    def flow_kind(self,name):
        return self.cfg["flows"][name]["kind"] if name in self.cfg["flows"] else name.split(".")[0]

    def add_flow(self,kind,name=None):
        path,_=QFileDialog.getOpenFileName(self,"选择可信的 ComfyUI API 工作流","","JSON (*.json)")
        if not path:
            return
        if not name:
            name,ok=QInputDialog.getText(self,"登记工作流","工作流名称",text=Path(path).stem)
            name=name.strip()
            if not ok:
                return
            if not name or name in self.cfg["flows"] or name in ("image.json","video.json"):
                self.footer.setText("请使用不重复的工作流名称。")
                return
        entry={"kind":kind,"path":path}
        try:
            workflow(dict(self.cfg,flows={name:entry}),kind,name)
        except ValueError as exc:
            QMessageBox.warning(self,"无法登记",str(exc))
            return
        self.cfg["flows"][name]=entry
        self.refresh_tables()
        self.fill_choices()
        for i in range(self.flows.rowCount()):
            if self.flows.item(i,0).text()==name:
                self.flows.selectRow(i)
        self.footer.setText("工作流已登记，点击「用于生成环节」选择用途。")

    def replace_flow(self):
        name=current(self.flows)
        if name in self.cfg["flows"]:
            self.add_flow(self.flow_kind(name),name)
        else:
            self.footer.setText("内置工作流保留，请登记新文件。")

    def remove_flow(self):
        name=current(self.flows)
        if name not in self.cfg["flows"]:
            self.footer.setText("内置工作流保留。")
            return
        if QMessageBox.question(self,"移除登记","仅取消登记，原文件保留。对应环节将改用内置工作流。")!=QMessageBox.Yes:
            return
        kind=self.flow_kind(name)
        del self.cfg["flows"][name]
        if self.cfg["chosen"].get("local",{}).get(kind)==name:
            del self.cfg["chosen"]["local"][kind]
        for slots in self.cfg["slots"].values():
            for s,pair in slots.items():
                if base_stage(s)==kind and pair==["local",name]:
                    pair[1]=kind+".json"
        self.switch(self.cfg["mode"])
        self.refresh_tables()

    def check_flow(self):
        name=current(self.flows)
        if name:
            self.probe_account("local",self.flow_kind(name),name,"check")

    def fetch(self,level,library=False):
        key=self.lib_source.currentData() if library else current(self.accounts)
        if key:
            self.probe_account(key,"vision","","list" if library else level)

    def probe_account(self,key,s,mid,level):
        cfg,keys=self.values()
        if mid:
            cfg["advanced"]=True
            assign(cfg,s,key,mid)
        else:
            cfg[s]=key
        self.confirm_probe([s],level,cfg,keys,True)

