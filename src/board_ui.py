"""Shot navigation, batch scopes and manual review for the remake workspace."""
from pathlib import Path
import shutil

from PySide6.QtCore import Qt,QSize,QTimer
from PySide6.QtGui import QPixmap,QPainter,QColor,QIcon,QShortcut
from PySide6.QtWidgets import (QWidget,QLabel,QListWidget,QListWidgetItem,QListView,QSplitter,
    QVBoxLayout,QLineEdit,QAbstractItemView,QStackedWidget,QDialog,QApplication,QFileDialog,QSizePolicy)

from widgets import button,combo,label,row
from flow_ui import check_step
from panels import area,check,scroll,confirm
from asset_ui import options_menu,strip
from media import FPS,put_img,read_img
from remake import (KINDS,inside,uid,title,words,pinned,invalidate,shot_state,chunks,sync_links)
from routing import selection
from shot_player import ShotPlayer,tabs
from shot_details import ShotDetails

FILTERS=["全部状态","未生成","待确认首帧","待生成视频","待确认视频","已完成","待更新","失败","质检异常","已锁定","缺少提示词","缺少首帧","缺少视频","异常"]
KEYS=["note","still","video","negative"]
CSS="""
QSplitter::handle{background:#33394b}
QPushButton{padding:3px 7px}
QPushButton:checked{background:#493c71;color:#eee7ff;border-color:#977afa}
QTabBar::tab{padding:6px 9px}
QTabBar::tab:selected{background:#352e54;color:#e4daff;border-bottom:2px solid #b29bff}
QComboBox,QLineEdit,QPlainTextEdit{padding:5px}
QListWidget{background:#191e29;padding:2px}
QListWidget::indicator:unchecked,QCheckBox::indicator:unchecked{width:12px;height:12px;border:1px solid #818aa3;border-radius:3px;background:#202532}
QListWidget::item{padding:5px;border:1px solid transparent}
QListWidget::item:hover{background:#2b3040}
QListWidget::item:selected{background:#393455;border-color:#9e88f2}
QSlider::groove:horizontal{height:4px;background:#434a61;border-radius:2px}
QSlider::sub-page:horizontal{background:#ab99ff}
QSlider::handle:horizontal{background:#e5ddff;width:12px;margin:-5px 0;border-radius:6px}
QSlider{min-height:18px}
"""

def matches(p,i,query,state):
    s=p["shots"][i]
    names=" ".join(title(p["assets"][k]) for k in s["assets"])
    if query and query.lower() not in f"{i+1:02} {names} {s['action']} {s['note']}".lower():
        return False
    return {"全部状态":True,"已锁定":s["locked"],"缺少提示词":not (s["still"] and s["video"]),
            "缺少首帧":not s.get("frame"),"缺少视频":not s.get("clip"),
            "异常":shot_state(s) in ("失败","质检异常","待更新")}.get(state,shot_state(s)==state)

def color(s):
    return QColor({"已完成":"#81e1be","失败":"#ff958d","待更新":"#f1bf74","质检异常":"#ff958d",
                  "待确认首帧":"#ccbbff","待确认视频":"#a4ddff"}.get(shot_state(s),"#d6dbe9"))

def column(parent):
    box=QVBoxLayout(parent)
    box.setContentsMargins(3,0,3,0)
    box.setSpacing(5)
    return box

class Board(ShotPlayer,ShotDetails):
    def board(self):
        page=QWidget()
        self.pages.addWidget(page)
        page.setStyleSheet(CSS)
        layout=column(page)
        self.checked_ids=set()
        self.thumb_cache={}
        self.stats={}
        self.all_shots=button("全片分镜总览",self.contact_sheet,True)
        top=row(self.all_shots)
        self.total_time=QLabel()
        top.addWidget(self.total_time)
        top.addStretch()
        for text,kind in [("提示词","缺少提示词"),("首帧","缺少首帧"),("视频","缺少视频"),("异常","异常")]:
            b=button(text,lambda k=kind:self.set_filter(k))
            b.setToolTip("点击筛选 · "+kind)
            self.stats[text]=b
            top.addWidget(b)
        self.open_list=button("镜头列表",lambda:self.switch_shot_side(True))
        self.open_side=button("设置与生成",self.switch_shot_side,True)
        top.addWidget(self.open_list)
        top.addWidget(self.open_side)
        layout.addLayout(top)
        self.splitter=QSplitter()
        self.splitter.setChildrenCollapsible(False)
        layout.addWidget(self.splitter,1)
        self.left_shots=QWidget()
        self.left_shots.setMinimumWidth(209)
        self.splitter.addWidget(self.left_shots)
        left=column(self.left_shots)
        self.find_shot=QLineEdit()
        self.find_shot.setPlaceholderText("搜索镜号、人物、场景、道具")
        self.find_shot.setClearButtonEnabled(True)
        self.find_shot.textChanged.connect(self.filter_shots)
        left.addWidget(self.find_shot)
        self.shot_filter=combo(FILTERS)
        self.shot_filter.currentIndexChanged.connect(self.filter_shots)
        self.detail_shots=check("详细",True)
        self.detail_shots.toggled.connect(self.populate_shots)
        left.addLayout(row(self.shot_filter,None,self.detail_shots))
        self.list=QListWidget()
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setDragDropMode(QAbstractItemView.InternalMove)
        self.list.model().rowsMoved.connect(lambda *args:self.moved(self.list))
        self.list.currentRowChanged.connect(self.selected)
        self.list.itemChanged.connect(self.mark_shot)
        self.list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self.shot_context)
        left.addWidget(self.list,1)
        self.mark_count=QLabel()
        left.addLayout(row(button("勾选可见",lambda:self.mark_visible(True)),button("清空",lambda:self.mark_visible(False)),None,self.mark_count))
        middle=QWidget()
        mid=column(middle)
        self.middle_scroll=scroll(middle)
        self.middle_scroll.setMinimumWidth(350)
        self.splitter.addWidget(self.middle_scroll)
        self.build_player(mid)
        self.text_tabs=tabs(["镜头描述","图片提示词","视频提示词","负面提示词"])
        self.text_tabs.currentChanged.connect(self.text_tab)
        mid.addLayout(row(self.text_tabs,None,button("查看请求",self.request_preview)))
        self.texts=QStackedWidget()
        self.texts.setFixedHeight(78)
        self.editors={}
        for key in KEYS:
            w=area("",78)
            w.textChanged.connect(lambda k=key:self.edit_text(k))
            self.editors[key]=w
            self.texts.addWidget(w)
        self.note=self.editors["note"]
        self.note.setPlaceholderText("补充本镜要求，例如让旅人缓慢抬头。留空沿用解析结果。")
        mid.addWidget(self.texts)
        self.prompt_lock=button("锁定",self.pin_text)
        self.optimize_shot=button("AI 优化",self.optimize_text)
        self.reset_text=button("恢复自动",self.reset_prompt)
        self.text_hint=QLabel()
        self.text_hint.setTextFormat(Qt.PlainText)
        self.text_hint.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
        self.text_hint.setStyleSheet("color:#b8b3d3;font-size:9pt")
        mid.addWidget(self.text_hint)
        mid.addLayout(row(self.optimize_shot,self.prompt_lock,self.reset_text,button("复制",self.copy_text),button("保存",self.save_text)))
        side=QWidget()
        self.side_shots=scroll(side)
        self.side_shots.setMinimumWidth(260)
        self.splitter.addWidget(self.side_shots)
        self.splitter.setSizes([248,720,307])
        self.splitter.setStretchFactor(1,1)
        right=column(side)
        self.info=label("","heading")
        self.lock_shot=button("锁镜",self.toggle_shot_lock)
        right.addLayout(row(self.info,None,self.lock_shot))
        self.issue=label("")
        self.issue.setTextFormat(Qt.PlainText)
        right.addWidget(self.issue)
        right.addLayout(row(label("本镜素材","heading"),None,button("＋ 关联",self.links)))
        self.linked=QListWidget()
        self.linked.setFixedHeight(152)
        self.linked.setIconSize(QSize(54,38))
        self.linked.itemClicked.connect(self.local_asset)
        self.linked.itemActivated.connect(self.local_asset)
        right.addWidget(self.linked)
        right.addLayout(row(button("站位布局",self.stage_positions),button("导演参数",self.advanced),button("衔接",self.continuity)))
        right.addLayout(row(label("生成与审核","heading"),None))
        self.variants=combo(["1 个方案","2 个方案","4 个方案"])
        self.frame_lock=button("锁首帧",self.toggle_frame_lock)
        right.addLayout(row(self.variants,self.frame_lock,button("上传",self.upload_frame)))
        self.draw_frame=button("生成首帧",lambda:self.make_current("frames"))
        self.redo_btn=button("生成视频",lambda:self.make_current("video"))
        self.accept_frame=button("确认首帧",lambda:self.approve_shots("frame",[self.current]),True)
        self.accept_clip=button("确认视频",lambda:self.approve_shots("clip",[self.current]),True)
        right.addLayout(row(self.draw_frame,self.accept_frame))
        right.addLayout(row(self.redo_btn,self.accept_clip))
        right.addLayout(row(button("候选与历史",self.history_dialog),button("片段",self.parts),button("下载",self.download_shot)))
        self.render_info=label("")
        right.addWidget(self.render_info)
        right.addStretch()
        self.film=strip(88)
        self.film.setViewMode(QListView.ListMode)
        self.film.setFlow(QListView.LeftToRight)
        self.film.setWrapping(False)
        self.film.setMovement(QListView.Free)
        self.film.setGridSize(QSize(174,62))
        self.film.setDragDropMode(QAbstractItemView.InternalMove)
        self.film.model().rowsMoved.connect(lambda *args:self.moved(self.film))
        self.film.itemClicked.connect(lambda item:self.jump_shot(self.film.row(item)))
        self.film.hide()
        layout.addWidget(self.film)
        self.shot_menu=options_menu("镜头操作",{**{k:lambda k=k:self.arrange(k) for k in ["新增","复制","拆分","合并","删除"]},
            "重新解析本镜":lambda:self.execute("analyze",[self.current],redo=True),"参考图区域修复":self.mask_editor,
            "AI 分析修改范围":self.plan,"AI 设计镜头及过渡":self.director,"修改拍摄要求":self.batch_note,
            "相邻镜头对照":self.continuity,"快捷键":self.board_help})
        self.range_box=combo(["当前镜","已勾选","筛选结果","全片未完成","全片"])
        self.range_box.currentIndexChanged.connect(self.range_changed)
        self.confirmed_only=check("仅已确认首帧",True)
        self.confirmed_only.setToolTip("仅限制分步生成视频。取消后可自动补首帧。")
        self.batch_btn=options_menu("批量操作",{
            "AI 优化提示词":lambda:self.batch_shots("prompts"),"确认首帧":lambda:self.approve_shots("frame",self.group()),
            "确认视频":lambda:self.approve_shots("clip",self.group()),"试拍":lambda:self.batch_shots("trial"),
            "AI 质检":lambda:self.batch_shots("audit"),"修复质检异常":lambda:self.batch_shots("fix"),
            "重试失败镜头":self.retry_failed})
        self.film_button=button("时间线",self.toggle_film)
        self.film_button.setCheckable(True)
        layout.addLayout(row(self.shot_menu,self.film_button,None,self.range_box,self.confirmed_only,self.batch_btn,
                 button("补首帧",lambda:self.batch_shots("frames")),button("补视频",lambda:self.batch_shots("video")),
                 button("去导出 →",self.to_delivery,True)))
        for key,fn in [("Ctrl+Up",lambda:self.step_shot(-1)),("Ctrl+Down",lambda:self.step_shot(1)),
                       ("Ctrl+G",self.contact_sheet),("Ctrl+S",self.save_text),("Ctrl+Return",self.toggle)]:
            sc=QShortcut(key,page)
            sc.setContext(Qt.WidgetWithChildrenShortcut)
            sc.activated.connect(fn)

    def switch_shot_side(self,left=False):
        panel=self.left_shots if left else self.side_shots
        show=panel.isHidden()
        if show and self.width()<1190:
            (self.side_shots if left else self.left_shots).hide()
        panel.setVisible(show)
        if not show and self.width()>=930:
            self.left_shots.show()

    def adapt_board(self):
        narrow=self.width()<1190
        small=self.width()<930
        if getattr(self,"board_width",None)!=(narrow,small):
            self.board_width=(narrow,small)
            self.left_shots.setVisible(not small)
            self.side_shots.setVisible(not narrow)
            self.open_list.setVisible(narrow)
            self.open_side.setVisible(narrow)
        self.middle_scroll.widget().setMinimumHeight(438)
        self.confirmed_only.setText("仅确认" if small else "仅已确认首帧")

    def board_help(self):
        from PySide6.QtWidgets import QMessageBox
        QMessageBox.information(self,"分镜快捷键","Ctrl + ↑ / ↓   上一镜、下一镜\nCtrl + G   全片总览\nCtrl + Enter   播放或暂停\nCtrl + S   保存\n拖动左侧卡片可调整顺序，右键打开镜头操作。")

    def shot(self):
        return self.p["shots"][self.current]

    def shot_context(self,pos):
        item=self.list.itemAt(pos)
        if item:
            self.list.setCurrentItem(item)
            self.shot_menu.menu().exec(self.list.viewport().mapToGlobal(pos))

    def thumb(self,s,detail=False):
        names=[f"{s['source']}_1.jpg"]
        if s.get("frame"):
            names=(names if detail else [])+[s["frame"]]
        key=tuple(names)
        if key not in self.thumb_cache:
            canvas=QPixmap(160,90*len(names))
            canvas.fill(QColor("#0d1018"))
            q=QPainter(canvas)
            for i,name in enumerate(names):
                pic=QPixmap(str(inside(self.folder,name))).scaled(160,90,Qt.KeepAspectRatio,Qt.SmoothTransformation)
                q.drawPixmap((160-pic.width())//2,90*i+(90-pic.height())//2,pic)
            q.end()
            if len(self.thumb_cache)>700:
                self.thumb_cache.clear()
            self.thumb_cache[key]=QIcon(canvas)
        return self.thumb_cache[key]

    def shot_item(self,i):
        s=self.p["shots"][i]
        detail=self.detail_shots.isChecked()
        item=self.list.item(i)
        names=[self.p["assets"][k] for k in s["assets"]]
        t=f"{i+1:02}   {s['length']/FPS:.2f}s"+("  锁" if s["locked"] else "")+"\n"+shot_state(s)
        if detail:
            t+="\n"+(s["action"] or "待解析")[:8]+"\n"+"  ".join(f"{k[0]}{sum(a['kind']==k for a in names)}" for k in KINDS)
        item.setText(t)
        item.setForeground(color(s))
        item.setData(Qt.UserRole,s["id"])
        item.setCheckState(Qt.Checked if s["id"] in self.checked_ids else Qt.Unchecked)
        item.setToolTip(s["action"]+"\n"+" / ".join(map(title,names))+"\n"+s.get("qc",""))
        item.setIcon(self.thumb(s,detail))
        item.setFlags(item.flags() & ~Qt.ItemIsDropEnabled)
        if s["locked"]:
            item.setFlags(item.flags() & ~Qt.ItemIsDragEnabled)

    def populate_shots(self,*_):
        if not self.p:
            return
        loading=self.loading
        self.loading=True
        self.checked_ids.intersection_update(s["id"] for s in self.p["shots"])
        self.list.clear()
        self.list.setIconSize(QSize(72,82 if self.detail_shots.isChecked() else 42))
        for i in range(len(self.p["shots"])):
            self.list.addItem(QListWidgetItem())
            self.shot_item(i)
        self.list.setCurrentRow(self.current)
        self.loading=loading
        self.filter_shots()
        self.update_stats()
        self.populate_film()

    def update_stats(self):
        shots=self.p["shots"]
        n=len(shots)
        self.total_time.setText(f"{n} 镜   ·   {sum(s['length'] for s in shots)/FPS:.1f} 秒")
        stats=[sum(bool(s["still"] and s["video"]) for s in shots),sum(bool(s.get("frame")) for s in shots),
               sum(bool(s.get("clip")) for s in shots),sum(shot_state(s) in ("质检异常","失败","待更新") for s in shots)]
        for (k,b),v in zip(self.stats.items(),stats):
            b.setText(f"{k}  {v}"+(f"/{n}" if k!="异常" else ""))
            b.setStyleSheet("color:#ffba8e" if k=="异常" and v else "")

    def set_filter(self,state):
        self.find_shot.clear()
        self.shot_filter.setCurrentText(state)
        if self.left_shots.isHidden():
            self.switch_shot_side(True)

    def filter_shots(self,*_):
        if not self.p or self.list.count()!=len(self.p["shots"]):
            return
        query=self.find_shot.text().strip()
        for i in range(self.list.count()):
            self.list.item(i).setHidden(not matches(self.p,i,query,self.shot_filter.currentText()))
        if not self.loading and self.list.item(self.current).isHidden():
            first=next((i for i in range(self.list.count()) if not self.list.item(i).isHidden()),None)
            if first is not None:
                self.list.setCurrentRow(first)
            else:
                self.status.setText("没有匹配的分镜。清除搜索或切换状态可恢复列表。")
        self.list.setDragEnabled(not query and not self.shot_filter.currentIndex())
        self.range_changed()

    def mark_shot(self,item):
        if not self.loading and not self.worker:
            key=item.data(Qt.UserRole)
            if item.checkState()==Qt.Checked:
                self.checked_ids.add(key)
            else:
                self.checked_ids.discard(key)
            self.range_box.setCurrentIndex(1 if self.checked_ids else 0)
            self.range_changed()

    def mark_visible(self,value):
        self.loading=True
        for i in range(self.list.count()):
            item=self.list.item(i)
            if not value or not item.isHidden():
                item.setCheckState(Qt.Checked if value else Qt.Unchecked)
                (self.checked_ids.add if value else self.checked_ids.discard)(item.data(Qt.UserRole))
        self.loading=False
        self.range_box.setCurrentIndex(1 if self.checked_ids else 0)
        self.range_changed()

    def range_changed(self,*_):
        if self.p:
            self.mark_count.setText(f"勾选 {len(self.checked_ids)}")
            self.range_box.setToolTip(f"批量范围共 {len(self.group())} 镜，生成时跳过已锁定或无需更新的镜头。")

    def group(self):
        scope=self.range_box.currentIndex()
        return [i for i,s in enumerate(self.p["shots"]) if
                (i==self.current if scope==0 else s["id"] in self.checked_ids if scope==1 else
                 not self.list.item(i).isHidden() if scope==2 else not s.get("clip") if scope==3 else True)]

    def selected_rows(self):
        return self.group() if self.pages.currentIndex()==2 else [self.current]

    def jump_shot(self,i):
        if self.list.item(i).isHidden():
            self.set_filter("全部状态")
        self.list.setCurrentRow(i)
        self.list.scrollToItem(self.list.item(i))

    def step_shot(self,d):
        for i in range(self.current+d,self.list.count() if d>0 else -1,d):
            if not self.list.item(i).isHidden():
                self.jump_shot(i)
                break

    def toggle_film(self):
        self.film.setVisible(self.film_button.isChecked())
        self.populate_film()

    def populate_film(self):
        self.film.clear()
        if self.film.isHidden():
            return
        for i,s in enumerate(self.p["shots"]):
            item=QListWidgetItem(self.thumb(s),f"{i+1:02}  ·  {s['length']/FPS:.2f}s",self.film)
            item.setData(Qt.UserRole,s["id"])
            item.setFlags(item.flags() & ~Qt.ItemIsDropEnabled)
            if s["locked"]:
                item.setFlags(item.flags() & ~Qt.ItemIsDragEnabled)
            item.setToolTip(shot_state(s))
            item.setForeground(color(s))
        self.film.setCurrentRow(self.current)

    def moved(self,widget):
        if self.loading:
            return
        lookup={s["id"]:s for s in self.p["shots"]}
        key=self.shot()["id"]
        order=[widget.item(i).data(Qt.UserRole) for i in range(widget.count())]
        if set(order)==set(lookup):
            self.p["shots"]=[lookup[k] for k in order]
            self.current=order.index(key)
            QTimer.singleShot(0,self.changed)

    def contact_sheet(self):
        self.stop_play()
        d=QDialog(self)
        d.setWindowTitle("全片分镜总览")
        d.resize(min(1120,self.width()),min(760,self.height()))
        d.setStyleSheet(CSS)
        layout=QVBoxLayout(d)
        query=QLineEdit()
        query.setPlaceholderText("搜索镜号、人物、场景、道具")
        state=combo(FILTERS)
        display=combo(["首帧优先","原片与首帧"])
        counter=QLabel()
        layout.addLayout(row(label("全片分镜总览","heading"),counter,None,query,state,display))
        grid=QListWidget()
        grid.setViewMode(QListView.IconMode)
        grid.setResizeMode(QListView.Adjust)
        grid.setMovement(QListView.Static)
        grid.setSpacing(5)
        layout.addWidget(grid,1)
        def refresh(*_):
            grid.clear()
            pair=bool(display.currentIndex())
            grid.setIconSize(QSize(160,180 if pair else 90))
            grid.setGridSize(QSize(192,269 if pair else 184))
            for i,s in enumerate(self.p["shots"]):
                if not matches(self.p,i,query.text().strip(),state.currentText()):
                    continue
                names=" / ".join(self.p["assets"][k]["name"] for k in s["assets"])
                text=f"{i+1:02}   ·   {s['length']/FPS:.2f}s   ·   {shot_state(s)}"
                text+="\n"+(names[:13] or "未关联素材")+"\n"+("已锁定" if s["locked"] else "原片参考" if not s.get("frame") else "已生成首帧")
                item=QListWidgetItem(self.thumb(s,pair),text,grid)
                item.setForeground(color(s))
                item.setToolTip(s["action"]+"\n"+names+"\n"+s.get("qc",""))
                item.setData(Qt.UserRole,i)
                if i==self.current:
                    grid.setCurrentItem(item)
            counter.setText(f"{grid.count()} / {len(self.p['shots'])} 镜")
        def jump(item):
            if item:
                self.jump_shot(item.data(Qt.UserRole))
                d.accept()
        def select_grid():
            self.checked_ids={self.p["shots"][grid.item(i).data(Qt.UserRole)]["id"] for i in range(grid.count())}
            self.range_box.setCurrentIndex(1)
            self.populate_shots()
            d.accept()
        for signal in (state.currentIndexChanged,display.currentIndexChanged,query.textChanged):
            signal.connect(refresh)
        grid.itemDoubleClicked.connect(jump)
        layout.addLayout(row(QLabel("双击卡片进入编辑。缺少首帧时显示原片。"),None,button("勾选列表全部",select_grid),
                button("返回",d.reject),button("编辑本镜",lambda:jump(grid.currentItem()),True)))
        refresh()
        d.exec()

    def selected(self,i):
        if self.loading or not self.p or not 0<=i<len(self.p["shots"]):
            return
        self.stop_play()
        self.current=i
        self.loading=True
        s=self.shot()
        self.info.setText(f"第 {i+1:02} 镜   ·   {s['length']/FPS:.2f} 秒")
        if not self.film.isHidden():
            self.film.setCurrentRow(i)
            self.film.scrollToItem(self.film.item(i))
        self.linked.clear()
        for kind in KINDS:
            links=[k for k in s["assets"] if self.p["assets"][k]["kind"]==kind]
            if not links:
                item=QListWidgetItem(kind+"   ＋ 添加关联",self.linked)
                item.setForeground(QColor("#9eabc3"))
            for k in links:
                a=self.p["assets"][k]
                ref=a["file"] or a["ref"] or f"{a['source']}_1.jpg"
                icon=QIcon(QPixmap(str(inside(self.folder,ref))).scaled(100,68,Qt.KeepAspectRatio,Qt.SmoothTransformation))
                item=QListWidgetItem(icon,kind+"   "+title(a),self.linked)
                item.setData(Qt.UserRole,k)
                item.setToolTip("点此查看或修改本镜设定\n"+a["desc"])
        self.note.setPlainText(s["note"])
        self.fill_prompts()
        self.loading=False
        self.text_tab()
        self.range_changed()
        self.shot_buttons()
        self.show_frame()

    def shot_buttons(self):
        s=self.shot()
        locked=s["locked"]
        frame=bool(s.get("frame"))
        clip=bool(s.get("clip"))
        self.lock_shot.setText("解锁本镜" if locked else "锁定本镜")
        self.frame_lock.setText("解锁首帧" if s.get("frame_lock") else "锁首帧")
        self.frame_lock.setEnabled(frame and not locked)
        self.draw_frame.setEnabled(not locked and not s.get("frame_lock"))
        self.draw_frame.setText("重绘首帧" if frame else "生成首帧")
        self.redo_btn.setText("重做视频" if clip else "生成视频")
        self.redo_btn.setEnabled(not locked and frame and bool(s.get("approved_frame")))
        self.redo_btn.setToolTip("先确认首帧，再生成本镜视频")
        for key,btn,t in [("frame",self.accept_frame,"首帧"),("clip",self.accept_clip,"视频")]:
            ok=s.get("approved_"+key)
            btn.setEnabled(bool(s.get(key)) and not ok and not locked)
            btn.setText(("✓ " if ok else "确认")+t)
        detail=s.get("failure") or s.get("qc") or f"{len(chunks(s,self.opts.get('seconds',5)))} 段"
        self.issue.setText(shot_state(s)+"   ·   "+str(detail)[:34]+"\n"+(s["action"] or "待解析")[:55]+
                          ("\n已指定构图参考" if s.get("reference") else "")+
                          ("\n首帧已锁定，修改不会重绘" if s.get("frame_lock") else ""))
        self.issue.setToolTip(s["action"]+"\n原对白  "+s["dialog"]+"\n"+str(detail))
        self.render_info.setText(self.metadata_text(s))

    def fill_prompts(self,exclude=None):
        s=self.shot()
        for key,value in zip(KEYS[1:],self.defaults(s)):
            if key!=exclude:
                self.editors[key].setPlainText(s[key] or value)

    def defaults(self,s):
        role="motion" if s["motion"] else "video"
        return words(self.p,s,self.opts,selection(self.cfg,"image")[1],selection(self.cfg,role)[1])

    def text_tab(self,*_):
        if not self.p:
            return
        i=self.text_tabs.currentIndex()
        self.texts.setCurrentIndex(i)
        s=self.shot()
        key=KEYS[i]
        locked=i and pinned(s,key)
        self.editors[key].setReadOnly(bool(s["locked"] or locked))
        self.prompt_lock.setVisible(i>0)
        self.prompt_lock.setText("解锁" if locked else "锁定")
        self.prompt_lock.setEnabled(not s["locked"])
        self.reset_text.setText("清空" if not i else "恢复自动")
        self.reset_text.setEnabled(not (locked or s["locked"]))
        self.optimize_shot.setEnabled(not (locked or s["locked"]))
        text=["原动作  "+s["action"]+"  ·  原对白  "+s["dialog"]+"  ·  "+s.get("suggestion",""),
              "静态构图与起始姿态","动作、运镜与结束状态","首帧和视频共同避免的内容"][i]
        self.text_hint.setText(text)
        self.text_hint.setToolTip(text)

    def edit_text(self,key):
        if self.loading or not self.p or self.worker:
            return
        s=self.shot()
        if s["locked"] or key!="note" and pinned(s,key):
            return
        value=self.editors[key].toPlainText()
        if s[key]==value:
            return
        invalidate(s,key!="video",key=="note")
        s[key]=value
        if key=="video":
            s["manual_video"]=bool(value)
        self.loading=True
        if key=="note":
            self.fill_prompts()
        self.shot_item(self.current)
        for i in sync_links(self.p):
            self.shot_item(i)
        self.loading=False
        self.retry=None
        self.resume.hide()
        self.output=None
        self.p["output"]=""
        self.save_timer.start(350)
        self.update_stats()
        self.populate_film()
        self.shot_buttons()
        if self.view.currentIndex() in (1,2,3):
            self.show_frame()
        self.status.setText("已记录修改  ·  "+("仅更新视频，保留首帧" if key=="video" or s.get("frame_lock") else "首帧与视频待更新，旧结果在历史版本中"))

    def save_text(self):
        self.save()
        self.status.setText("本镜已保存")
        self.filter_shots()

    def copy_text(self):
        QApplication.clipboard().setText(self.editors[KEYS[self.text_tabs.currentIndex()]].toPlainText())
        self.status.setText("已复制本页内容")

    def reset_prompt(self):
        key=KEYS[self.text_tabs.currentIndex()]
        if key=="note":
            self.note.clear()
        else:
            self.editors[key].clear()
            self.loading=True
            self.fill_prompts()
            self.loading=False

    def pin_text(self):
        key=KEYS[self.text_tabs.currentIndex()]
        s=self.shot()
        pins=set(KEYS[1:] if s["frozen"] else s.get("pins",[]))
        if key in pins:
            pins.remove(key)
        else:
            s[key]=self.editors[key].toPlainText() or self.defaults(s)[KEYS.index(key)-1]
            pins.add(key)
        s.update(frozen=False,pins=sorted(pins))
        self.text_tab()
        self.save()
        self.update_stats()

    def optimize_text(self):
        key=KEYS[self.text_tabs.currentIndex()]
        if key in ("still","video"):
            return self.execute("prompts",[self.current],request=key)
        from production import Run,slot
        if not self.art_permission([slot(self.cfg)],1,"优化本镜文字，应用前可核对。",False):
            return
        s=self.shot()
        data=dict(要求=self.editors[key].toPlainText(),动作=s["action"],画风=self.p["style"],
                  目标="仅输出需避免的画面问题" if key=="negative" else "优化本镜拍摄指令")
        def work(r):
            return Run(self.folder,self.p,self.cfg,self.keys,self.opts,r).chat("提示词优化",data,'{"text":"优化结果"}',s["id"])
        def finish(value):
            text=str(value.get("text","")).strip()
            if text and confirm(self,text+"\n应用到本镜？"):
                self.editors[key].setPlainText(text)
        self.start(work,finish,"AI 优化")

    def toggle_shot_lock(self):
        self.shot()["locked"]=not self.shot()["locked"]
        self.save()
        self.refresh()

    def toggle_frame_lock(self):
        s=self.shot()
        s["frame_lock"]=not s.get("frame_lock")
        if s["frame_lock"]:
            s["approved_frame"]=True
        self.save()
        self.refresh()

    def approve_shots(self,kind,indices):
        items=[self.p["shots"][i] for i in indices]
        items=[s for s in items if s.get(kind) and not s["locked"] and not s.get("approved_"+kind)]
        if not items:
            self.status.setText("范围内没有可确认的结果")
            return
        if len(items)>1 and not confirm(self,f"确认 {len(items)} 镜的"+("首帧" if kind=="frame" else "视频")+"？"):
            return
        for s in items:
            s["approved_"+kind]=True
        self.save()
        self.refresh()

    def upload_frame(self):
        s=self.shot()
        if s["locked"] or s.get("frame_lock"):
            self.status.setText("请先解锁本镜和首帧")
            return
        path,_=QFileDialog.getOpenFileName(self,"上传首帧","","图片 (*.jpg *.jpeg *.png *.webp)")
        if path:
            name=uid()+".jpg"
            put_img(self.folder/name,read_img(Path(path)))
            invalidate(s,True,False)
            s.update(frame=name,frame_info=dict(model="本机上传"),approved_frame=True,continuity=0)
            self.changed()
            self.view.setCurrentIndex(1)

    def download_shot(self):
        s=self.shot()
        name=s.get("clip" if self.view.currentIndex()==3 else "frame")
        if name:
            self.download_result(name)
        else:
            self.status.setText("请先切换到已有首帧或视频的页面")

    def download_result(self,name):
        path=inside(self.folder,name)
        dest,_=QFileDialog.getSaveFileName(self,"另存本镜结果",f"镜头_{self.current+1:03}"+path.suffix)
        if dest and Path(dest).resolve()!=path:
            shutil.copyfile(path,dest)

    def make_current(self,stage):
        s=self.shot()
        n=[1,2,4][self.variants.currentIndex()]
        if stage=="frames" and s.get("continuity")==2:
            n=1
        self.execute(stage,[self.current],request=str(n),redo=bool(s.get("frame" if stage=="frames" else "clip")))

    def batch_shots(self,stage):
        rows=[]
        for i in self.group():
            s=self.p["shots"][i]
            if s["locked"] or (stage=="frames" and s.get("frame")) or (stage=="video" and
                  (s.get("clip") or self.confirmed_only.isChecked() and not s.get("approved_frame"))):
                continue
            if stage=="audit" and not s.get("clip") or stage=="fix" and s.get("qc") in (None,"通过"):
                continue
            if stage=="prompts" and all(pinned(s,x) for x in ("still","video")):
                continue
            rows.append(i)
        if not rows:
            self.status.setText("范围内没有符合条件的镜头。请检查勾选、锁定和首帧确认状态。")
            return
        self.execute(stage,rows)

    def retry_failed(self):
        lookup={"解析":"analyze","编写提示词":"prompts","优化":"prompts","首帧":"frames","视频":"video","质检":"audit"}
        for label_text,stage in lookup.items():
            rows=[i for i in self.group() if self.p["shots"][i].get("failure")==label_text and not self.p["shots"][i]["locked"]]
            if rows:
                return self.execute(stage,rows)
        self.status.setText("当前范围没有失败镜头")

    def to_delivery(self):
        missing=[str(i+1) for i,s in enumerate(self.p["shots"]) if not s.get("clip")]
        review=sum(not s.get("approved_clip") or s.get("qc") not in (None,"通过") for s in self.p["shots"] if s.get("clip"))
        msg=("缺视频的镜号  "+", ".join(missing[:25])+"。仍可导出已有资料。\n" if missing else "")
        if review:
            msg+=f"{review} 镜尚未确认或有质检异常。\n"
        if not msg or check_step(self,"分镜检查",msg.strip(),"进入成片导出","返回分镜制作"):
            self.nav.setCurrentIndex(3)

