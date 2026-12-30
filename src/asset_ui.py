"""Visual review of remake assets, grouped by identity and version."""
from collections import defaultdict
from copy import deepcopy
from pathlib import Path
import json
import os
import shutil
import tempfile

from PySide6.QtCore import Qt,QSize
from PySide6.QtGui import QIcon,QPixmap,QColor,QShortcut
from PySide6.QtWidgets import (QWidget,QHBoxLayout,QVBoxLayout,QFormLayout,QSplitter,QLabel,
    QLineEdit,QListWidget,QListWidgetItem,QListView,QSizePolicy,QDialog,QMessageBox,QFileDialog,
    QInputDialog,QTabBar,QScrollArea,QComboBox,QPushButton,QMenu,QStackedWidget)
from widgets import label,button,combo,row
from flow_ui import check_step
from panels import Form,area,check,confirm,checked,get_checked,scroll
from media import put_img,read_img,save_json
from remake import (KINDS,uid,inside,title,asset,remember,invalidate,rebind,
                    asset_prompt,visual_description)
from production import Run,slot
from routing import ASSETS,selection,services,validate,address
from asset_tools import (needs,DETAILS,MAIN,VIEWS,EXAMPLES,checks,assign,state,clarity,references,
                         suggestions,version_advice,review,tasks,draw_tasks)

def strip(height=96):
    w=QListWidget()
    w.setFixedHeight(height)
    w.setViewMode(QListView.IconMode)
    w.setFlow(QListView.LeftToRight)
    w.setWrapping(False)
    w.setMovement(QListView.Static)
    w.setHorizontalScrollMode(QListView.ScrollPerPixel)
    w.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    w.setIconSize(QSize(94,height-52))
    w.setGridSize(QSize(108,height-22))
    return w

def image_item(w,path,text,data):
    thumb=QPixmap(str(path))
    if not thumb.isNull():
        thumb=thumb.scaled(170,98,Qt.KeepAspectRatio,Qt.SmoothTransformation)
    item=QListWidgetItem(QIcon(thumb),text,w)
    item.setData(Qt.UserRole,data)
    item.setToolTip(text)
    return item

def options_menu(text,actions):
    btn=QPushButton(text)
    m=QMenu(btn)
    for name,fn in actions.items():
        m.addAction(name,lambda checked=False,f=fn:f())
    btn.setMenu(m)
    return btn

class Gallery(QScrollArea):
    def __init__(self):
        super().__init__()
        self.setAlignment(Qt.AlignCenter)
        self.pic=QLabel()
        self.setWidget(self.pic)
        self.setMinimumSize(110,100)
        self.setStyleSheet("QScrollArea,QLabel{background:#0c1019;border:0;color:#b7c0d8}")
        self.original=QPixmap()
        self.factor=1

    def display(self,path,hint="还没有图片"):
        self.original=QPixmap(str(path)) if path and path.is_file() else QPixmap()
        self.factor=1
        if self.original.isNull():
            self.pic.setText(hint)
            self.pic.adjustSize()
        else:
            self.scale()

    def scale(self,amount=1):
        if self.original.isNull():
            return
        self.factor=min(6,max(1,self.factor*amount))
        size=(self.maximumViewportSize()-QSize(8,8))*self.factor
        self.pic.setPixmap(self.original.scaled(size,Qt.KeepAspectRatio,Qt.SmoothTransformation))
        self.pic.adjustSize()

    def resizeEvent(self,e):
        super().resizeEvent(e)
        self.scale()

class AssetDesk:
    def library_page(self):
        page=QWidget()
        self.pages.addWidget(page)
        layout=QVBoxLayout(page)
        layout.setContentsMargins(0,4,0,0)
        page.setStyleSheet("""
        QPushButton{padding:5px 7px} QListWidget::item{padding:4px}
        QLineEdit,QComboBox,QPlainTextEdit{padding:5px}
        QTabBar::tab{padding:7px} QSplitter::handle{background:#34384a}
        QPushButton:checked{background:#493c71;color:#e7dbff;border-color:#977afa}
        """)
        self.kind=QTabBar()
        self.kind.setExpanding(False)
        self.kind.setStyleSheet("QTabBar::tab{padding:6px 10px;margin-right:4px;border:1px solid #3c4255;background:#222733;border-radius:6px} QTabBar::tab:selected{background:#493b76;color:#f2ecff;border-color:#9d8dea}")
        self.kind.setDrawBase(False)
        for k in KINDS:
            self.kind.addTab(k)
        self.kind.currentChanged.connect(self.category)
        self.summary=label("")
        self.summary.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Preferred)
        self.side_btn=button("收起设置",self.toggle_side)
        layout.addLayout(row(self.kind,self.summary,button("查看剧本",self.script_editor),
            button("继续解析",lambda:self.execute("analyze")),self.side_btn))
        split=QSplitter(Qt.Horizontal)
        split.setChildrenCollapsible(False)
        split.setHandleWidth(3)
        layout.addWidget(split,1)
        left=QWidget()
        self.left_art=left
        left.setMinimumWidth(195)
        split.addWidget(left)
        box=QVBoxLayout(left)
        box.setContentsMargins(0,2,6,0)
        self.search=QLineEdit()
        self.search.setPlaceholderText("搜索名称、描述或标签")
        self.search.textChanged.connect(self.assets_changed)
        self.favorite=check("收藏")
        self.favorite.toggled.connect(self.assets_changed)
        box.addLayout(row(self.search,self.favorite))
        self.filter_state=combo(["全部状态","未生成","待选方案","待确认","已确认","已锁定","待更新","生成失败","沿用原片","仅描述"])
        self.order=combo(["重要优先","出现次数","首次出场","生成状态"])
        for w in (self.filter_state,self.order):
            w.currentIndexChanged.connect(self.assets_changed)
        box.addLayout(row(self.filter_state,self.order))
        self.assets=QListWidget()
        self.assets.setIconSize(QSize(72,68))
        self.assets.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.assets.setVerticalScrollMode(QListView.ScrollPerPixel)
        self.assets.currentItemChanged.connect(self.choose_group)
        self.assets.itemDoubleClicked.connect(lambda *_:self.edit_asset())
        self.assets.itemChanged.connect(self.mark_asset)
        self.assets.setContextMenuPolicy(Qt.CustomContextMenu)
        self.assets.customContextMenuRequested.connect(self.context_asset)
        box.addWidget(self.assets,1)
        self.add_btn=button("＋ 人物",self.add_asset)
        box.addLayout(row(self.add_btn,button("个人库",self.personal)))
        self.center=QStackedWidget()
        split.addWidget(self.center)
        empty=QWidget()
        base=QVBoxLayout(empty)
        base.addStretch()
        self.empty_msg=label("","heading")
        self.empty_msg.setAlignment(Qt.AlignCenter)
        base.addWidget(self.empty_msg)
        self.empty_action=button("解析原片",self.empty_click,True)
        base.addWidget(self.empty_action,0,Qt.AlignCenter)
        base.addLayout(row(None,button("手动添加",self.add_asset),button("从个人库导入",self.personal),None))
        base.addStretch()
        self.center.addWidget(empty)
        mid=QWidget()
        self.art_scroll=scroll(mid)
        self.art_scroll.setMinimumWidth(236)
        self.art_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.center.addWidget(self.art_scroll)
        body=QVBoxLayout(mid)
        body.setContentsMargins(6,2,6,0)
        self.art_name=QLabel()
        self.art_name.setStyleSheet("font-size:12pt;font-weight:bold")
        self.art_name.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Preferred)
        self.version=QComboBox()
        self.version.setMinimumContentsLength(7)
        self.version.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.version.activated.connect(self.choose_version)
        self.star=button("☆",lambda:self.manage_asset("收藏"))
        self.star.setToolTip("收藏或取消收藏")
        self.more_art=options_menu("管理",{**{op:lambda op=op:self.manage_asset(op) for op in ["合并","拆分","服装库","删除"]},
             "保存到个人库":lambda:self.library(self.asset_key()),"导出此版本":lambda:self.export_art(True)})
        body.addLayout(row(self.art_name,self.star,self.version,button("＋ 版本",lambda:self.manage_asset("新版本")),self.more_art))
        self.tabs=QTabBar()
        self.tabs.setDrawBase(False)
        self.tabs.setUsesScrollButtons(True)
        self.tabs.currentChanged.connect(self.gallery)
        body.addWidget(self.tabs)
        self.origin_hint=label("原片参考  ·  尚未生成定稿")
        self.origin_hint.setAlignment(Qt.AlignCenter)
        self.origin_hint.setStyleSheet("color:#baa9fd;background:#242239;border-radius:5px;padding:4px")
        body.addWidget(self.origin_hint)
        self.canvas=Gallery()
        self.compare_canvas=Gallery()
        self.compare_canvas.hide()
        views=QHBoxLayout()
        views.addWidget(self.compare_canvas)
        views.addWidget(self.canvas)
        body.addLayout(views,1)
        self.photos=strip()
        self.photos.currentRowChanged.connect(self.show_photo)
        body.addWidget(self.photos)
        self.compare=button("对比",self.compare_view)
        self.compare.setCheckable(True)
        self.compare.setToolTip("左侧为原片，右侧为当前选图")
        self.photo_action=button("设为定稿",self.adopt_photo,True)
        body.addLayout(row(button("－",lambda:self.canvas.scale(.8)),button("＋",lambda:self.canvas.scale(1.25)),
            button("全屏",self.enlarge),self.compare,button("下载",self.download),None,self.photo_action))
        self.link_info=QLabel()
        self.link_info.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Preferred)
        self.assign_btn=button("关联分镜",self.assign_shots)
        body.addLayout(row(self.link_info,button("补充视图",self.more_views),self.assign_btn))
        self.shots_bar=strip(90)
        self.shots_bar.itemClicked.connect(self.show_shot)
        body.addWidget(self.shots_bar)
        side=QWidget()
        self.right=QWidget()
        right_box=QVBoxLayout(self.right)
        right_box.setContentsMargins(5,0,0,0)
        self.properties_scroll=scroll(side)
        right_box.addWidget(self.properties_scroll,1)
        self.right.setMinimumWidth(254)
        self.right.setMaximumWidth(460)
        split.addWidget(self.right)
        split.setSizes([245,675,330])
        split.setStretchFactor(1,1)
        panel=QVBoxLayout(side)
        panel.setContentsMargins(2,0,2,3)
        panel.setSpacing(4)
        self.art_state=label("","heading")
        panel.addWidget(self.art_state)
        self.fields={}
        self.field_names={}
        fields=QFormLayout()
        fields.setVerticalSpacing(3)
        fields.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        panel.addLayout(fields)
        for key,t in [("name","名称"),("version","造型"),("owner","归属"),("d0","身份"),("d1","服装"),("d2","发型")]:
            self.fields[key]=QLineEdit()
            self.fields[key].setMinimumWidth(64)
            self.field_names[key]=QLabel(t)
            fields.addRow(self.field_names[key],self.fields[key])
        self.fields["desc"]=area("",54)
        self.fields["replace"]=area("",56)
        self.fields["replace"].setPlaceholderText("只写需要改变的地方，留空沿用描述")
        self.important=check("重要资产")
        panel.addLayout(row(QLabel("原片描述"),None,self.important))
        panel.addWidget(self.fields["desc"])
        panel.addWidget(QLabel("希望如何修改？"))
        panel.addWidget(self.fields["replace"])
        panel.addLayout(row(button("示例",self.example_art),button("AI 优化",self.optimize_art),button("清空",self.fields["replace"].clear)))
        self.advanced_btn=button("展开绘图提示词与标签",self.show_art_prompt)
        self.advanced_btn.setCheckable(True)
        panel.addWidget(self.advanced_btn)
        self.details=QWidget()
        extra=QVBoxLayout(self.details)
        extra.setContentsMargins(0,0,0,0)
        self.fields["prompt"]=area("",112)
        self.fields["tags"]=QLineEdit()
        self.fields["tags"].setPlaceholderText("标签，多个用空格分隔")
        extra.addWidget(self.fields["prompt"])
        extra.addWidget(button("按当前设定重建提示词",self.rebuild))
        extra.addWidget(self.fields["tags"])
        self.details.hide()
        panel.addWidget(self.details)
        self.scope=combo(["全部关联分镜","指定分镜并新建版本","只创建新版本"])
        right_box.addLayout(row(QLabel("应用到"),self.scope))
        self.save_art=button("保存设置",self.commit_art)
        self.upload_art=button("上传定稿",self.upload_picture)
        right_box.addLayout(row(self.save_art,button("撤销",self.discard_draft),self.upload_art))
        self.count_art=combo(["1 个方案","2 个方案","4 个方案"])
        self.draw_btn=button("生成定稿",self.generate_one)
        right_box.addLayout(row(self.count_art,self.draw_btn))
        self.lock_art=button("锁定",self.toggle_lock)
        self.ok_art=button("确认定稿",self.confirm_art,True)
        right_box.addLayout(row(self.lock_art,self.ok_art))
        self.hint_art=label("")
        panel.addWidget(self.hint_art)
        panel.addStretch()
        self.marked=set()
        self.editing_key=None
        self.drafts={}
        self.art_map={}
        self.loading_art=False
        self.check_all=check("全选列表")
        self.check_all.clicked.connect(self.mark_all)
        self.resume_art=button("继续 / 重试",self.continue_art)
        layout.addLayout(row(button("← 导入",lambda:self.nav.setCurrentIndex(0)),self.check_all,
            button("批量生成",self.batch_art),self.resume_art,button("批量确认",self.approve),
            button("导出资产",self.export_art),None,button("资产检查",self.check_art),
            button("进入分镜 →",lambda:self.allow_board() and self.nav.setCurrentIndex(2),True)))
        for w in [*self.fields.values(),self.important]:
            (w.toggled if w is self.important else w.textChanged).connect(self.draft_changed)
        for key,step in [("Ctrl+Down",1),("Ctrl+Up",-1)]:
            sc=QShortcut(key,page)
            sc.setContext(Qt.WidgetWithChildrenShortcut)
            sc.activated.connect(lambda step=step:self.assets.setCurrentRow(max(0,min(self.assets.count()-1,self.assets.currentRow()+step))))

    def toggle_side(self):
        closed=not self.right.isHidden()
        self.right.setVisible(not closed)
        self.adapt_art()

    def reset_art(self):
        self.editing_key=None
        self.side_btn.setText("展开设置" if self.width()<970 else "收起设置")
        self.marked.clear()
        self.drafts.clear()
        self.search.clear()
        self.favorite.setChecked(False)
        self.filter_state.setCurrentIndex(0)
        self.kind.setCurrentIndex(0)

    def category(self,*_):
        self.marked.clear()
        self.editing_key=None
        self.assets_changed()

    def adapt_art(self):
        compact=self.width()<970
        self.left_art.setVisible(not compact or self.right.isHidden())
        opened=not self.right.isHidden()
        self.side_btn.setText(("显示列表" if compact else "收起设置") if opened else "展开设置")

    def mark_all(self,value):
        for i in range(self.assets.count()):
            self.assets.item(i).setCheckState(Qt.Checked if value else Qt.Unchecked)

    def mark_asset(self,item):
        k=item.data(Qt.UserRole)
        if item.checkState()==Qt.Checked:
            self.marked.add(k)
        else:
            self.marked.discard(k)
        self.check_all.setChecked(bool(self.assets.count()) and len(self.marked)==self.assets.count())

    def context_asset(self,pos):
        item=self.assets.itemAt(pos)
        if item:
            self.assets.setCurrentItem(item)
            self.more_art.menu().exec(self.assets.viewport().mapToGlobal(pos))

    def empty_click(self):
        if not self.p["redesign"]:
            self.page(2)
        elif self.next_index==0:
            self.analysis_action()[1]()
        else:
            self.search.clear()
            self.favorite.setChecked(False)
            self.filter_state.setCurrentIndex(0)
            if not self.assets.count():
                self.add_asset()

    def assets_changed(self,*_):
        if self.loading or not self.p:
            return
        p=self.p
        book=p["assets"]
        self.resume_art.setVisible(bool(p.get("art_queue")))
        self.art_map=defaultdict(list)
        for i,s in enumerate(p["shots"]):
            for k in s["assets"]:
                self.art_map[k].append(i)
        required=[a for a in book.values() if needs(p,a)]
        progress=lambda field:sum(bool(a[field] and a["file"]) for a in required)
        self.summary.setText(f"应绘 {len(required)}   ·   已生成 {progress('file')}   ·   已确认 {progress('confirmed')}   /   {len(p['shots'])} 镜")
        self.summary.setToolTip("按需绘制的版本统计，沿用原片和仅描述不计入。")
        for i,kind in enumerate(KINDS):
            group=[a for a in book.values() if a["kind"]==kind]
            ids={a["identity"] for a in group}
            n=sum(all(b["confirmed"] and b["file"] for b in group if b["identity"]==v) for v in ids)
            self.kind.setTabText(i,kind+f"  {n}/{len(ids)}" if kind in p["redesign"] else f"{kind}  {len(ids)} · 沿用")
            self.kind.setTabToolTip(i,"全部版本已确认的身份数 / 身份总数")
        kind=KINDS[self.kind.currentIndex()]
        self.add_btn.setText("＋ "+kind)
        query=self.search.text().strip().lower()
        groups=defaultdict(list)
        for k,a in book.items():
            if a["kind"]==kind:
                groups[a["identity"]].append(k)
        def matches(k):
            a=book[k]
            return (not self.favorite.isChecked() or a.get("favorite")) and query in (title(a)+a["desc"]+visual_description(a)+a["owner"]+a["tags"]).lower() and (
                not self.filter_state.currentIndex() or self.filter_state.currentText()==state(p,a)
                or self.filter_state.currentText()=="已锁定" and a["locked"])
        items=[]
        for keys in groups.values():
            options=[k for k in keys if matches(k)]
            if not options:
                continue
            k=self.editing_key if self.editing_key in options else options[0]
            rows=set(i for v in keys for i in self.art_map[v])
            a=book[k]
            rank=[not a["important"],-len(rows),min(rows,default=10**8),state(p,a)][self.order.currentIndex()]
            items.append((rank,k,keys,len(rows)))
        self.assets.blockSignals(True)
        self.assets.clear()
        self.marked.intersection_update(k for _,k,_,_ in items)
        current=0
        for i,(_,k,keys,n) in enumerate(sorted(items,key=lambda item:item[0])):
            a=book[k]
            if k==self.editing_key:
                current=i
            status=state(p,a)
            path=a["face"] or a["file"] or a["ref"]
            if kind not in p["redesign"] or not path:
                path=f"{a['source']}_1.jpg"
            path=inside(self.folder,path)
            icon=QPixmap(str(path))
            if kind=="人物" and not (a["file"] or a["ref"]) and path.is_file():
                _,rect=clarity(str(path),True)
                if rect:
                    x,y,w,h=rect
                    icon=icon.copy(int(x*icon.width()),int(y*icon.height()),int(w*icon.width()),int(h*icon.height()))
            badge="★ " if a.get("favorite") else ""
            role=a.get("details",{}).get("身份","")[:4]
            text=badge+a["name"][:10]+(" · "+role if role else "")+f"\n{n} 镜 · {len(keys)} 版\n"+status+("  锁" if a["locked"] else "")
            item=QListWidgetItem(QIcon(icon.scaled(80,72,Qt.KeepAspectRatio,Qt.SmoothTransformation)),text,self.assets)
            item.setSizeHint(QSize(180,82))
            item.setData(Qt.UserRole,k)
            item.setData(Qt.UserRole+1,keys)
            item.setToolTip(title(a)+"\n"+a["desc"]+"\n勾选当前版本，右键管理。Ctrl + ↑ / ↓ 切换")
            item.setForeground(QColor({"已确认":"#85dfbc","生成失败":"#ff9c9c","待确认":"#ffc483","待更新":"#f4dc92"}.get(status,"#e4e4f0")))
            item.setCheckState(Qt.Checked if k in self.marked else Qt.Unchecked)
        self.assets.setCurrentRow(current)
        self.assets.blockSignals(False)
        self.check_all.setChecked(bool(items) and len(self.marked)==len(items))
        self.choose_group(self.assets.currentItem())


    def asset_key(self):
        if not self.p or self.editing_key not in self.p["assets"]:
            raise ValueError("请先选择素材")
        return self.editing_key

    def edit_asset(self):
        if self.editing_key:
            if self.right.isHidden():
                self.toggle_side()
            self.fields["name"].setFocus()
            self.fields["name"].selectAll()

    def choose_group(self,item,*_):
        self.center.setCurrentIndex(int(bool(item)))
        self.right.setVisible(bool(item) and self.side_btn.text()!="展开设置")
        self.adapt_art()
        self.side_btn.setEnabled(bool(item))
        if not item:
            self.side_btn.setText("收起设置")
            self.editing_key=None
            if self.p:
                if not self.p["redesign"]:
                    self.empty_msg.setText("沿用原片素材，无需重新绘制")
                    self.empty_action.setText("查看分镜")
                elif self.next_index==0:
                    self.empty_msg.setText("尚未完成素材提取\n解析原片，识别人物、场景和道具")
                    self.empty_action.setText(self.analysis_action()[0])
                else:
                    self.empty_msg.setText("未找到匹配资产\n可切换分类、清除筛选或手动添加")
                    self.empty_action.setText("清除筛选 / 添加")
            return
        k=item.data(Qt.UserRole)
        book=self.p["assets"]
        self.version.clear()
        for v in item.data(Qt.UserRole+1):
            self.version.addItem(book[v]["version"]+" · "+state(self.p,book[v]),v)
        self.version.setCurrentIndex(self.version.findData(k))
        self.show_art(k)

    def choose_version(self,i):
        old=self.asset_key()
        self.editing_key=self.version.itemData(i)
        if old in self.marked:
            self.marked.discard(old)
            self.marked.add(self.editing_key)
        self.filter_state.setCurrentIndex(0)
        self.search.clear()
        self.favorite.setChecked(False)
        self.assets_changed()

    def show_art(self,k):
        self.editing_key=k
        self.properties_scroll.verticalScrollBar().setValue(0)
        a=self.p["assets"][k]
        kind=a["kind"]
        self.loading_art=True
        self.art_name.setText(a["name"])
        self.art_name.setToolTip(title(a))
        self.star.setText("★" if a.get("favorite") else "☆")
        self.art_state.setText(kind+"设定    ·    "+state(self.p,a)+("    已锁定" if a["locked"] else ""))
        self.art_state.setStyleSheet("color:"+{"已确认":"#83e1bb","待确认":"#f8cb90","生成失败":"#ff9494"}.get(state(self.p,a),"#cac2ef"))
        self.field_names["version"].setText({"人物":"造型","场景":"版本","道具":"状态"}[kind])
        self.field_names["owner"].setText({"人物":"站位","场景":"方位","道具":"归属"}[kind])
        for i,text in enumerate(DETAILS[kind]):
            self.field_names["d"+str(i)].setText(text)
        draft=self.drafts.get(k,a)
        for key,w in self.fields.items():
            if key.startswith("d") and key[1:].isdigit():
                val=draft.get("details",{}).get(DETAILS[kind][int(key[1])],"")
            elif key=="prompt":
                val=draft[key] or self.auto_text(draft)
            else:
                val=draft[key]
            if isinstance(w,QLineEdit):
                w.setText(val)
            else:
                w.setPlainText(val)
        self.important.setChecked(draft["important"])
        self.scope.setCurrentIndex(0)
        self.loading_art=False
        self.save_art.setText("保存修改 *" if k in self.drafts else "保存设置")
        self.upload_art.setToolTip("在面部特写标签可单独上传头像，其他标签上传主图。上传后将确认并锁定。")
        edit=not a["locked"]
        self.lock_art.setText("解锁" if not edit else "锁定")
        self.lock_art.setEnabled(not edit or bool(a["file"]))
        self.ok_art.setEnabled(bool(a["file"]))
        self.ok_art.setText("取消确认" if a["confirmed"] else "确认定稿")
        self.draw_btn.setText("重新生成" if a["file"] else "生成定稿")
        for b in (self.upload_art,self.draw_btn,self.count_art):
            b.setEnabled(edit and kind in self.p["redesign"])
        self.hint_art.setText(a.get("error") or ("当前方式沿用原片。可在第一步调整翻拍方式。" if kind not in self.p["redesign"] else
            "当前定稿已锁定，修改前请解锁或新建版本。" if not edit else "设定修改需保存。重绘结果先进入候选，原定稿会保留。"))
        self.origins=references(self.folder,self.p,k)
        self.tabs.blockSignals(True)
        while self.tabs.count():
            self.tabs.removeTab(0)
        self.sections=[MAIN[kind]]+(["面部特写","表情"] if kind=="人物" else [])+["多角度","原片参考","候选","历史"]
        for section in self.sections:
            self.tabs.addTab(section)
        self.tabs.setCurrentIndex(self.sections.index("候选") if any(c["file"] for c in a.get("candidates",[])) and not a["file"] else 0)
        self.tabs.blockSignals(False)
        self.gallery()
        self.shots_bar.clear()
        indices=self.art_map[k]
        self.link_info.setText(f"关联 {len(indices)} 镜   ·   点击预览")
        self.assign_btn.setText("关联与持握" if kind=="道具" else "关联分镜")
        for i in indices:
            s=self.p["shots"][i]
            item=image_item(self.shots_bar,self.folder/f"{s['source']}_1.jpg",f"{i+1:02}  "+("锁" if s["locked"] else ""),i)
            item.setToolTip(s["action"]+"\n"+s.get("holders",{}).get(k,""))
        self.shots_bar.setVisible(bool(indices))

    def gallery(self,*_):
        if not self.editing_key or self.loading_art:
            return
        a=self.p["assets"][self.editing_key]
        section=self.sections[self.tabs.currentIndex()]
        self.upload_art.setText("上传头像" if section=="面部特写" else "上传定稿")
        if a["file"] and a["kind"]=="人物":
            self.draw_btn.setText("补绘特写" if section=="面部特写" and not a["face"] else "重新生成")
        images=[]
        if section=="原片参考":
            images=[(v,("主参考 " if v==a["ref"] else "推荐 " if i==0 else "")+"源镜 "+str(int(v.split("_")[0])+1)+" · "+"首中尾"[int(v[-5])],None)
                    for i,v in enumerate(self.origins)]
            if a["ref"] and a["ref"] not in self.origins:
                images.insert(0,(a["ref"],"上传参考",None))
        elif section=="候选":
            images=[(v["file"],f"方案 {j+1}",v) for j,v in enumerate(a.get("candidates",[])) if v["file"]]
        elif section=="历史":
            images=[(b["file"],f"历史 {i+1}",b) for i,b in reversed(list(enumerate(a["history"]))) if b.get("file")]
        elif section in ("多角度","表情"):
            for i,v in enumerate(a["views"]):
                name=a.get("view_names",{}).get(v,f"视图 {i+1}")
                if (name in VIEWS["人物"][6:])==(section=="表情"):
                    images.append((v,name,None))
        elif section=="面部特写":
            if a["face"]:
                images=[(a["face"],section,None)]
        elif a["file"] and a["kind"] in self.p["redesign"]:
            images=[(a["file"],section,None)]
        elif self.origins:
            images=[(a["ref"] or self.origins[0],"原片参考",None)]
        self.photos.blockSignals(True)
        self.photos.clear()
        for path,name,data in images:
            image_item(self.photos,inside(self.folder,path),name,(path,name,data))
        origin=bool(images and images[0][1]=="原片参考")
        self.origin_hint.setVisible(origin)
        if origin:
            self.origin_hint.setText("沿用原片" if a["kind"] not in self.p["redesign"] else "原片参考  ·  尚未生成定稿")
        self.photos.setVisible(len(images)>1)
        self.photos.blockSignals(False)
        self.photos.setCurrentRow(0)
        if not images:
            self.show_photo()

    def show_photo(self,*_):
        item=self.photos.currentItem()
        section=self.sections[self.tabs.currentIndex()]
        self.photo_path=None
        self.photo_data=None
        if item:
            self.photo_path,name,self.photo_data=item.data(Qt.UserRole)
        self.canvas.display(inside(self.folder,self.photo_path) if self.photo_path else None,
            "暂无"+section+("，可点击下方「补充视图」" if section in ("表情","多角度") else ""))
        text={"原片参考":"设为主参考","候选":"采用方案","历史":"恢复定稿"}.get(section)
        self.photo_action.setVisible(bool(text and item))
        self.photo_action.setEnabled(not self.p["assets"][self.asset_key()]["locked"])
        self.photo_action.setText(text or "")
        self.compare_view()

    def compare_view(self):
        self.compare_canvas.setVisible(self.compare.isChecked())
        if self.compare.isChecked():
            a=self.p["assets"][self.asset_key()]
            self.compare_canvas.display(self.folder/f"{a['source']}_1.jpg")

    def show_shot(self,item):
        s=self.p["shots"][item.data(Qt.UserRole)]
        self.compare.setChecked(True)
        self.compare_canvas.show()
        self.compare_canvas.display(self.folder/f"{s['source']}_1.jpg")
        self.status.setText(s["action"]+"   "+s.get("holders",{}).get(self.asset_key(),""))

    def enlarge(self):
        dlg=QDialog(self)
        box=QVBoxLayout(dlg)
        w=Gallery()
        box.addWidget(w,1)
        box.addLayout(row(None,button("缩小",lambda:w.scale(.8)),button("放大",lambda:w.scale(1.25)),button("退出全屏",dlg.reject),None))
        w.display(inside(self.folder,self.photo_path) if self.photo_path else None)
        dlg.setWindowState(Qt.WindowFullScreen)
        dlg.exec()
        dlg.deleteLater()

    def download(self):
        if not self.photo_path:
            return
        path,_=QFileDialog.getSaveFileName(self,"保存图片","素材.png","PNG (*.png)")
        if path:
            put_img(Path(path).with_suffix(".png"),read_img(inside(self.folder,self.photo_path)))

    def show_art_prompt(self):
        self.details.setVisible(self.advanced_btn.isChecked())
        self.advanced_btn.setText(("收起" if self.advanced_btn.isChecked() else "展开")+"绘图提示词与标签")

    def auto_text(self,a):
        return asset_prompt(self.p,a,self.opts,selection(self.cfg,ASSETS[a["kind"]])[1])

    def read_art(self):
        a=deepcopy(self.p["assets"][self.asset_key()])
        data={k:(w.text() if isinstance(w,QLineEdit) else w.toPlainText()).strip() for k,w in self.fields.items()}
        details={t:data.pop("d"+str(i)) for i,t in enumerate(DETAILS[a["kind"]])}
        a.update(data,details={k:v for k,v in details.items() if v},important=self.important.isChecked())
        return a

    def draft_changed(self,*_):
        if self.loading_art or not self.editing_key or not self.p:
            return
        k=self.asset_key()
        a=self.read_art()
        old=self.drafts.get(k,self.p["assets"][k])
        if self.sender()!=self.fields["prompt"] and (not old["prompt"] or old["prompt"]==self.auto_text(old)):
            a["prompt"]=self.auto_text(a)
            self.loading_art=True
            self.fields["prompt"].setPlainText(a["prompt"])
            self.loading_art=False
        self.drafts[k]=a
        self.save_art.setText("保存修改 *")
        self.status.setText("设定尚未保存。点击「保存修改」应用，或「撤销」恢复。")

    def rebuild(self):
        self.fields["prompt"].setPlainText(self.auto_text(self.read_art()))

    def example_art(self):
        a=self.p["assets"][self.asset_key()]
        text,ok=QInputDialog.getItem(self,"参考示例","填入后可以继续编辑",EXAMPLES[a["kind"]],0,False)
        if ok:
            self.fields["replace"].setPlainText(text)

    def optimize_art(self):
        a=self.read_art()
        key=self.asset_key()
        if not self.art_permission([slot(self.cfg)],1,"只发送资产文字与全片要求，优化后可预览。",False):
            return
        def work(report):
            run=Run(self.folder,self.p,self.cfg,self.keys,self.opts,report)
            result=run.chat("资产要求优化",dict(类型=a["kind"],名称=title(a),描述=a["desc"],细节=a["details"],
                   要求=a["replace"],画风=self.p["style"],全局=self.p["extra"]),'{"suggestion":"新设定"}',key)
            if not isinstance(result.get("suggestion"),str) or not result["suggestion"].strip():
                raise ValueError("没有收到有效建议")
            return result["suggestion"]
        def finish(text):
            value,ok=QInputDialog.getMultiLineText(self,"确认优化建议","应用到编辑区，保存后生效",text)
            if ok and value.strip() and key==self.editing_key:
                self.fields["replace"].setPlainText(value.strip())
                self.rebuild()
        self.start(work,finish,"优化资产")

    def commit_art(self):
        k=self.asset_key()
        a=self.p["assets"][k]
        new=self.read_art()
        if not new["name"] or not new["version"]:
            raise ValueError("请填写名称和版本")
        change=any(new[x]!=a.get(x,{}) for x in ("name","version","desc","owner","replace","details")) or new["prompt"]!=(a["prompt"] or self.auto_text(a))
        new["custom_prompt"]=bool(new["prompt"] and new["prompt"]!=self.auto_text(new))
        scope=self.scope.currentIndex()
        indices=None
        if change or scope:
            if not scope and a["locked"]:
                raise ValueError("请先解锁，或创建新的版本")
            if scope==1:
                indices=self.pick_shots(self.art_map[k],"选择应用范围")
                if not indices:
                    return
            remember(new)
            new.update(file="",face="",views=[],view_names={},candidates=[],confirmed=False,locked=False,revision=a["revision"]+1,error="")
        if scope and new["version"]==a["version"]:
            val,ok=QInputDialog.getText(self,"新建版本","为新版本命名")
            if not ok or not val.strip():
                return
            new["version"]=val.strip()
            if not new["custom_prompt"]:
                new["prompt"]=self.auto_text(new)
        return self.apply_asset(k,new,[0,2,3][scope],change or bool(scope),indices)

    def discard_draft(self):
        k=self.asset_key()
        self.drafts.pop(k,None)
        self.guide.hide()
        self.show_art(k)

    def ready(self,keys):
        if any(k in self.drafts for k in keys):
            waiting="、".join(title(self.p["assets"][k]) for k in keys if k in self.drafts and k in self.p["assets"])
            self.status.setText("请先保存或撤销修改 · "+waiting)
            return False
        return True

    def upload_picture(self):
        k=self.asset_key()
        if not self.ready([k]):
            return
        name,_=QFileDialog.getOpenFileName(self,"上传定稿","","图片 (*.jpg *.jpeg *.png *.webp)")
        if not name:
            return
        new=deepcopy(self.p["assets"][k])
        remember(new)
        file=uid()+".png"
        put_img(self.folder/file,read_img(Path(name)))
        if self.sections[self.tabs.currentIndex()]=="面部特写":
            if not new["file"]:
                new.update(ref=file,face=file,confirmed=False,locked=False,error="")
            else:
                new.update(face=file,confirmed=True,locked=True,error="")
        else:
            new.update(file=file,ref=file,face="",views=[],view_names={},confirmed=True,locked=True,error="")
        if not self.apply_asset(k,new,0):
            (self.folder/file).unlink(missing_ok=True)

    def adopt_photo(self):
        k=self.asset_key()
        if not self.ready([k]):
            return
        a=deepcopy(self.p["assets"][k])
        if a["locked"] or not self.photo_path or not inside(self.folder,self.photo_path).is_file():
            return
        remember(a)
        section=self.sections[self.tabs.currentIndex()]
        if section=="原片参考":
            a.update(ref=self.photo_path,file="",face="",confirmed=False,views=[],view_names={},candidates=[])
        elif section=="候选":
            a.update(file=self.photo_path,face=self.photo_data["face"],prompt=self.photo_data["prompt"],confirmed=True,views=[],view_names={})
            a["candidates"]=[v for v in a["candidates"] if v["id"]!=self.photo_data["id"]]
        else:
            a.update(self.photo_data)
            a["confirmed"]=True
        a.update(error="",revision=a["revision"]+1)
        self.apply_asset(k,a,0)

    def toggle_lock(self):
        a=self.p["assets"][self.asset_key()]
        if self.ready([self.asset_key()]) and (a["locked"] or a["file"]):
            a["locked"]=not a["locked"]
            self.save()
            self.assets_changed()

    def confirm_art(self):
        k=self.asset_key()
        a=self.p["assets"][k]
        if self.ready([k]) and a["file"] and inside(self.folder,a["file"]).is_file():
            a["confirmed"]=not a["confirmed"]
            self.save()
            self.assets_changed()


    def pick_shots(self,indices,title_text):
        d=Form(self,title_text,"应用",(800,620))
        w=self.shot_picker(indices,[])
        d.add(w)
        return get_checked(w) if d.exec() else []

    def shot_picker(self,indices,selected):
        w=QListWidget()
        w.setIconSize(QSize(110,66))
        w.setMinimumHeight(300)
        for i in indices:
            s=self.p["shots"][i]
            names=" / ".join(title(self.p["assets"][k]) for k in s["assets"])
            text=f"{i+1:02}  "+("已锁定  " if s["locked"] else "")+s["action"][:34]+"\n"+names
            item=image_item(w,self.folder/f"{s['source']}_1.jpg",text,i)
            item.setCheckState(Qt.Checked if i in selected else Qt.Unchecked)
            if s["locked"]:
                item.setFlags(Qt.NoItemFlags)
        return w

    def assign_shots(self):
        k=self.asset_key()
        a=self.p["assets"][k]
        p=self.p
        d=Form(self,"关联分镜  /  "+title(a),"预览修改",(820,700))
        d.add(label("勾选分镜使用当前版本，取消勾选解除关联。会替换同一身份的其他版本，已锁定镜头保持原样。"))
        rows=set(self.art_map[k])
        w=self.shot_picker(range(len(p["shots"])),rows)
        d.add(w)
        holders={}
        if a["kind"]=="道具":
            d.add(label("逐镜指定持有人与持握方式，可手输。留空沿用基础归属。"))
            names=["","无人持有 · 放置于地面"]+list(dict.fromkeys(v["name"] for v in p["assets"].values() if v["kind"]=="人物"))
            for i,s in enumerate(p["shots"]):
                if not s["locked"]:
                    h=combo(names)
                    h.setEditable(True)
                    h.setCurrentText(s.get("holders",{}).get(k,""))
                    holders[i]=h
                    d.add(f"第 {i+1} 镜",h)
        if not d.exec():
            return
        selected=set(get_checked(w))
        changed={i for i in rows|selected if not p["shots"][i]["locked"] and
                 (i not in rows or i not in selected or i in holders and holders[i].currentText().strip()!=p["shots"][i].get("holders",{}).get(k,""))}
        if not changed or not self.impact(changed):
            return
        rebind(p,k,None,changed-selected)
        for i in selected&changed:
            assign(p,k,[i])
            if i in holders:
                h=p["shots"][i].setdefault("holders",{})
                value=holders[i].currentText().strip()
                if value:
                    h[k]=value
                else:
                    h.pop(k,None)
                invalidate(p["shots"][i])
        self.changed()

    def impact(self,indices):
        shots=[self.p["shots"][i] for i in indices]
        return confirm(self,"影响镜号  "+", ".join(str(i+1) for i in sorted(indices))+
            f"\n共 {len(shots)} 镜，需更新 {sum(bool(s.get('frame')) for s in shots)} 张首帧、{sum(bool(s.get('clip')) for s in shots)} 段视频。"
            "\n旧结果保留在历史，本次不调用模型。继续吗？")

    def add_asset(self):
        kind=KINDS[self.kind.currentIndex()]
        text,ok=QInputDialog.getText(self,"新增"+kind,"名称")
        if ok and text.strip():
            k=uid()
            self.p["assets"][k]=asset(kind,text.strip(),"",self.shot()["source"])
            self.focus_art(k)
            self.changed()
            self.fields["desc"].setFocus()

    def focus_art(self,k):
        self.search.clear()
        self.favorite.setChecked(False)
        self.filter_state.setCurrentIndex(0)
        self.kind.setCurrentIndex(KINDS.index(self.p["assets"][k]["kind"]))
        self.editing_key=k

    def personal(self):
        root=self.root/"projects"/"_library"
        if not root.exists() or not list(root.glob("*.json")):
            QMessageBox.information(self,"个人库","先从管理菜单将定稿保存到个人库。")
            return
        d=Form(self,"个人库 · 跨项目复用","添加到当前项目",(720,620))
        kind=combo(["全部",*KINDS])
        query=QLineEdit()
        query.setPlaceholderText("搜索名称、描述、标签")
        d.add(row(kind,query))
        items=QListWidget()
        items.setMinimumHeight(330)
        items.setIconSize(QSize(128,80))
        d.add(items)
        book={f.stem:json.loads(f.read_text("utf8")) for f in root.glob("*.json")}
        def update(*_):
            items.clear()
            for k,a in book.items():
                if kind.currentIndex() and kind.currentText()!=a["kind"]:
                    continue
                if query.text().lower() not in (title(a)+a["desc"]+a.get("tags","")).lower():
                    continue
                image_item(items,root/(k+".jpg"),a["kind"]+" · "+title(a)+"\n"+a["desc"][:48],k)
            items.setCurrentRow(0)
        query.textChanged.connect(update)
        kind.currentIndexChanged.connect(update)
        update()
        if d.exec() and items.currentItem():
            key=items.currentItem().data(Qt.UserRole)
            a=book[key]
            v=asset(a["kind"],a["name"],a["desc"],self.shot()["source"])
            for field in ("version","owner","replace","prompt","tags","details"):
                if field in a:
                    v[field]=a[field]
            for suffix,field in [("","file"),("_face","face")]:
                path=root/(key+suffix+".jpg")
                if path.is_file():
                    name=uid()+".jpg"
                    shutil.copyfile(path,self.folder/name)
                    v[field]=name
            if not v["file"]:
                raise ValueError("个人库定稿文件丢失")
            v.update(ref=v["file"],locked=True,confirmed=True)
            k=uid()
            self.p["assets"][k]=v
            self.focus_art(k)
            self.changed()
            self.status.setText("已添加到资产列表，请点击关联分镜。")

    def export_art(self,single=False):
        keys=[self.asset_key()] if single else self.group_art()
        if not keys:
            return
        target=QFileDialog.getExistingDirectory(self,"选择图片导出目录")
        if not target:
            return
        dest=Path(target)/("视觉资产_"+uid())
        with tempfile.TemporaryDirectory(dir=target) as tmp:
            stage=Path(tmp)/"export"
            for i,k in enumerate(keys,1):
                a=self.p["assets"][k]
                folder=stage/a["kind"]/f"{i:03}"
                folder.mkdir(parents=True)
                save_json(folder/"设定.json",{field:a.get(field) for field in ("name","version","desc","replace","details","prompt","owner","tags")})
                for name,v in [(MAIN[a["kind"]],a["file"]),("面部特写",a["face"]),("参考",a["ref"]),
                               *[(f"视图{j+1}",v) for j,v in enumerate(a["views"])]]:
                    if v:
                        put_img(folder/(name+".png"),read_img(inside(self.folder,v)))
            stage.rename(dest)
        self.status.setText("资产已导出至 "+str(dest))
        os.startfile(dest)

    def group_art(self):
        if self.marked:
            return [k for k in self.p["assets"] if k in self.marked]
        return list(self.p["assets"])

    def approve(self):
        keys=self.group_art()
        valid=[k for k in keys if self.p["assets"][k]["file"] and self.p["assets"][k]["kind"] in self.p["redesign"]
               and inside(self.folder,self.p["assets"][k]["file"]).is_file() and not self.p["assets"][k].get("error")]
        if not valid or not self.ready(valid):
            self.status.setText("没有可以确认的定稿，或存在未保存的修改。")
            return
        if confirm(self,("勾选范围" if self.marked else "全部分类")+"共 "+str(len(keys))+f" 个版本，将确认 {len(valid)} 个已有定稿，跳过 {len(keys)-len(valid)} 个。继续吗？"):
            for k in valid:
                self.p["assets"][k]["confirmed"]=True
            self.save()
            self.assets_changed()

    def art_permission(self,roles,count,text,pictures=True):
        roles=list(dict.fromkeys(roles))
        providers={selection(self.cfg,r)[0] for r in roles}
        try:
            from probes import check as probe
            validate(self.cfg,roles)
            for r in roles:
                probe(self.cfg,self.keys,r,"static")
            if any(k in ("ark","cloud") and not self.keys.get(k) for k in providers):
                raise ValueError("请先配置模型密钥")
        except ValueError as exc:
            QMessageBox.warning(self,"引擎设置",str(exc))
            self.settings()
            return False
        names=services(self.cfg)
        targets="\n".join(names[k]+"  "+address(self.cfg,k) for k in sorted(providers))
        warning="云端将收到相关图片和文字，可能计费。" if pictures else "云端将收到相关文字，可能计费。"
        return confirm(self,text+f"\n预计请求 {count} 次，重试另计。\n"+targets+"\n"+warning+"继续吗？")

    def generate_one(self):
        k=self.asset_key()
        if not self.ready([k]):
            return
        a=self.p["assets"][k]
        if a["file"] and a["kind"]=="人物" and not a["face"] and self.tabs.currentIndex()==1:
            return self.schedule(tasks(self.p,[k],main=False))
        self.schedule(tasks(self.p,[k],[1,2,4][self.count_art.currentIndex()],skip=False))

    def more_views(self):
        k=self.asset_key()
        a=self.p["assets"][k]
        if not a["file"] or a["locked"]:
            QMessageBox.information(self,"补充视图","先生成定稿或解除锁定。")
            return
        options=VIEWS[a["kind"]]
        recommended=suggestions(self.p,k)
        d=Form(self,"补充视图 · "+title(a),"预览费用",(520,585))
        d.add(label("按分镜动作和情绪推荐。仅勾选需要的图片。最近两张补充图会参与首帧生成。"))
        w=checked({v:v+("  ·  推荐" if v in recommended else "") for v in options},recommended)
        w.setMinimumHeight(260)
        d.add(w)
        custom=QLineEdit()
        d.add("其他视图",custom)
        if d.exec():
            jobs=tasks(self.p,[k],main=False,face=False,views=get_checked(w),skip=False)
            if custom.text().strip():
                jobs.append(dict(key=k,part="view",view=custom.text().strip(),token=""))
            self.schedule(jobs)

    def batch_art(self,missing=False):
        d=Form(self,"自动补全" if missing else "批量生成资产","核对数量与费用",(550,590))
        keys=list(self.p["assets"]) if missing else self.group_art()
        d.add(label(("勾选的版本" if self.marked and not missing else "全片所有分类与版本")+f" · {len(keys)} 项。锁定与沿用原片自动跳过。"))
        groups={kind:check(kind+" · "+MAIN[kind],kind in self.p["redesign"]) for kind in KINDS}
        for kind,w in groups.items():
            w.setEnabled(kind in self.p["redesign"])
            d.add(w)
        face=check("人物面部特写","人物" in self.p["redesign"])
        d.add(face)
        supplement=check("按分镜推荐补充视图（表情、角度、道具细节）")
        d.add(supplement)
        skip=check("跳过已有图片，补齐缺失项",True)
        important=check("仅重要资产",self.p["policy"]=="重要资产" and not self.marked)
        d.add(skip)
        d.add(important)
        count=combo(["1","2","4"])
        d.add("每项主图方案数",count)
        d.add(label("多方案及已有定稿重绘都先进入候选。新资产多方案需先选定主图，再补充视图。"))
        if d.exec():
            jobs=[]
            for k in keys:
                a=self.p["assets"][k]
                jobs.extend(tasks(self.p,[k],int(count.currentText()),groups[a["kind"]].isChecked(),
                            face.isChecked(),suggestions(self.p,k) if supplement.isChecked() else (),skip.isChecked(),important.isChecked()))
            self.schedule(jobs)

    def continue_art(self):
        self.schedule(self.p.get("art_queue",[]),True)

    def schedule(self,jobs,resume=False):
        if not jobs:
            self.status.setText("没有待绘制项，请检查生成范围、定稿、锁定和翻拍方式。")
            return
        p=self.p
        if not resume and p.get("art_queue") and not confirm(self,"还有未完成的绘制任务。用本次计划替换剩余任务吗？已完成的图片将保留。"):
            return
        keys={j["key"] for j in jobs}
        if not self.ready(keys):
            return
        if any(k not in p["assets"] or p["assets"][k]["locked"] or p["assets"][k]["kind"] not in p["redesign"] for k in keys):
            self.status.setText("资产已变动，请重新选择生成范围。")
            return
        roles=[]
        totals=defaultdict(int)
        price=0
        known=True
        for job in jobs:
            a=p["assets"][job["key"]]
            role=ASSETS[a["kind"]]
            roles.append(role)
            rate=self.opts.get("prices",{}).get(selection(self.cfg,role)[1],self.opts.get("picture",0))
            price+=rate
            known=known and bool(rate)
            totals[{"face":"人物特写","main":MAIN[a["kind"]],"view":"补充图"}[job["part"]]]+=1
        text="   ".join(f"{t} {n} 张" for t,n in totals.items())
        total=f"参考费用 ¥{price:.3f}" if known else "价格未填全，暂无法估算"
        affected_rows={i for job in jobs if not job["token"] for i in self.art_map[job["key"]] if not p["shots"][i]["locked"]}
        info=f"{text}\n共 {len(jobs)} 张 · {total}。新定稿及补图将更新 {len(affected_rows)} 镜，候选暂不替换。"
        if not self.art_permission(roles,len(jobs),info):
            return
        p["art_queue"]=jobs
        def finish(_):
            self.output=None if not p["output"] else self.output
            self.assets_changed()
            if self.editing_key in keys and any(j["token"] and j["key"]==self.editing_key for j in jobs):
                self.tabs.setCurrentIndex(self.sections.index("候选"))
            self.status.setText("绘制完成，可在候选中采用方案，或逐项确认定稿。")
        self.retry=None
        self.start(lambda report:draw_tasks(Run(self.folder,p,self.cfg,self.keys,self.opts,report),jobs),finish,"绘制资产")

    def check_art(self):
        errors,notes=checks(self.folder,self.p)
        d=Form(self,"资产检查","返回工作台",(710,585))
        text=area("\n".join(["必须处理"]+errors if errors else ["基础文件和引用正常"])+
                  "\n\n"+"\n".join(notes or ["没有待核对项"]),280)
        text.setReadOnly(True)
        d.add(text)
        plans=version_advice(self.p)
        action=[]
        def choose(fn):
            action.append(fn)
            d.accept()
        d.add(row(button("自动补全",lambda:choose(lambda:self.batch_art(True))),
            button(f"版本建议 {len(plans)}",lambda:choose(lambda:self.advice([],plans))),
            button("AI 视觉复核",lambda:choose(self.audit_art))))
        d.exec()
        if action:
            action[0]()

    def audit_art(self):
        indices=[i for i,s in enumerate(self.p["shots"]) if s["assets"]]
        if not indices:
            self.status.setText("先将资产关联到分镜")
            return
        if self.art_permission(["vision"],len(indices),"逐镜检查身份、服装、场景、道具与持有人。结果需人工确认。"):
            self.start(lambda r:review(Run(self.folder,self.p,self.cfg,self.keys,self.opts,r),indices),
                       lambda result:self.advice(*result),"资产复核")

    def advice(self,issues,plans):
        d=Form(self,"一致性与版本建议","应用勾选项",(680,580))
        note=area("\n".join(issues or ["无额外异常。请结合原片核对推荐版本。"]),154)
        note.setReadOnly(True)
        d.add(note)
        book=self.p["assets"]
        w=checked({j:f"第 {i+1} 镜   {title(book[old])} → {title(book[new])}" for j,(i,old,new) in enumerate(plans)},[])
        w.setMinimumHeight(150)
        d.add(w)
        if d.exec() and get_checked(w):
            todo=[plans[j] for j in get_checked(w)]
            if self.impact({i for i,_,_ in todo}):
                for i,old,new in todo:
                    if old in self.p["shots"][i]["assets"]:
                        assign(self.p,new,[i])
                self.changed()

    def allow_board(self):
        if not self.ready(self.p["assets"]):
            return False
        errors,notes=checks(self.folder,self.p)
        if errors:
            dialog=QMessageBox(QMessageBox.Warning,"请先处理资产错误","\n".join(errors[:10]),parent=self)
            dialog.addButton("返回检查",QMessageBox.RejectRole)
            dialog.exec()
            return False
        return not notes or check_step(self,"资产检查",f"有 {len(notes)} 项需要核对\n"+"\n".join(notes[:6])+
            "\n\n可在「资产检查」中补全，也可以先查看分镜。","继续进入分镜","返回确认素材")

