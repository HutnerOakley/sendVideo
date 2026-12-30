"""Original footage preview. Source time never follows edits to the remake timeline."""
from bisect import bisect_right
from pathlib import Path

import cv2
from PySide6.QtCore import Qt,QUrl,QSize,QPoint,QRect,Signal
from PySide6.QtGui import QPainter,QColor,QPixmap,QIcon,QPolygon,QShortcut,QTransform,QPen
from PySide6.QtMultimedia import QAudioOutput,QMediaPlayer,QVideoSink
from PySide6.QtWidgets import (QWidget,QHBoxLayout,QVBoxLayout,QDialog,QSlider,QLabel,
    QListWidget,QListWidgetItem,QListView,QSizePolicy,QApplication,QLineEdit,QPlainTextEdit)
from widgets import button,row,pix
from media import FPS

def symbol(name):
    canvas=QPixmap(36,36)
    canvas.fill(Qt.transparent)
    q=QPainter(canvas)
    q.setRenderHint(QPainter.Antialiasing)
    q.scale(2,2)
    q.setPen(QPen(QColor("#e9e4ff"),1.4))
    if name=="play":
        q.setBrush(QColor("#e9e4ff"))
        q.drawPolygon(QPolygon([QPoint(5,3),QPoint(14,9),QPoint(5,15)]))
    elif name=="pause":
        for x in (5,11):
            q.fillRect(x,3,3,12,QColor("#e9e4ff"))
    elif name in ("sound","mute"):
        q.drawPolygon(QPolygon([QPoint(x,y) for x,y in [(1,7),(4,7),(9,3),(9,15),(4,11),(1,11)]]))
        if name=="sound":
            for r in (5,8):
                q.drawArc(8-r,9-r,2*r,2*r,-38*16,76*16)
        else:
            q.drawLine(12,7,16,11)
            q.drawLine(12,11,16,7)
    else:
        q.translate(9,9)
        for i in range(4):
            a,b=(7,3) if name=="expand" else (3,7)
            q.drawLine(a,a,a,b)
            q.drawLine(a,a,b,a)
            q.rotate(90)
    q.end()
    return QIcon(canvas)

def stamp(ms):
    m,s=divmod(ms//1000,60)
    return f"{m//60}:{m%60:02}:{s:02}" if m>=60 else f"{m:02}:{s:02}"

def poster(folder,n):
    # Prefer the middle of the first well-exposed shot. Bound work on long videos.
    best=None
    score=-1
    for i in list(range(min(3,n)))+list(range(3,n,max(1,n//6))):
        for j in (1,2,0):
            frame=QPixmap(str(folder/f"{i}_{j}.jpg"))
            if frame.isNull():
                continue
            tiny=frame.scaled(16,10).toImage()
            values=[tiny.pixelColor(x,y).lightness() for x in range(16) for y in range(10)]
            contrast=max(values)-min(values)
            light=sum(values)/len(values)
            if 16<light<240 and contrast>32:
                return frame
            rank=min(light,255-light)+contrast
            if rank>score:
                score,best=rank,frame
    return best or QPixmap()

class Surface(QWidget):
    clicked=Signal()
    def __init__(self):
        super().__init__()
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(122)
        self.setToolTip("点击播放或暂停，也可以按空格键")
        self.picture=QPixmap()
        self.playing=False

    def mouseReleaseEvent(self,e):
        if e.button()==Qt.LeftButton and self.rect().contains(e.position().toPoint()):
            self.clicked.emit()

    def paintEvent(self,e):
        q=QPainter(self)
        q.fillRect(self.rect(),QColor("#090b11"))
        q.setRenderHints(QPainter.Antialiasing|QPainter.SmoothPixmapTransform)
        if not self.picture.isNull():
            box=QRect(QPoint(),self.picture.size().scaled(self.size(),Qt.KeepAspectRatio))
            box.moveCenter(self.rect().center())
            q.drawPixmap(box,self.picture)
        if not self.playing:
            q.translate(self.rect().center())
            q.setPen(QColor(255,255,255,165))
            q.setBrush(QColor(15,14,30,195))
            q.drawEllipse(QPoint(),24,24)
            q.setPen(Qt.NoPen)
            q.setBrush(Qt.white)
            q.drawPolygon(QPolygon([QPoint(-6,-10),QPoint(10,0),QPoint(-6,10)]))
        q.end()

class Seek(QSlider):
    marks=()
    def paintEvent(self,e):
        super().paintEvent(e)
        q=QPainter(self)
        q.setPen(QColor("#d9d1ff"))
        for x in {7+round(t*(self.width()-14)/max(1,self.maximum())) for t in self.marks[1:]}:
            q.drawLine(x,self.height()//2-5,x,self.height()//2+5)
        q.end()

    def mousePressEvent(self,e):
        if e.button()==Qt.LeftButton:
            self.setSliderDown(True)
            self.move_to(e)
        else:
            super().mousePressEvent(e)

    def mouseMoveEvent(self,e):
        if self.isSliderDown():
            self.move_to(e)

    def move_to(self,e):
        self.setSliderPosition(round(self.maximum()*(e.position().x()-7)/max(1,self.width()-14)))

    def mouseReleaseEvent(self,e):
        if e.button()==Qt.LeftButton:
            self.setSliderDown(False)
        else:
            super().mouseReleaseEvent(e)

class SourcePreview(QWidget):
    def __init__(self,choose,remove):
        super().__init__()
        self.setObjectName("preview")
        self.setAttribute(Qt.WA_StyledBackground)
        self.setStyleSheet("""
        QWidget#preview{background:#1c202c;border:1px solid #343849;border-radius:10px}
        QLabel{background:transparent}
        QPushButton{padding:3px 8px;min-height:20px}
        QListWidget{background:#12151e;border:0;padding:2px}
        QListWidget::item{padding:3px}
        QListWidget::item:selected{background:#514280}
        QSlider{background:transparent;min-height:18px}
        QSlider::groove:horizontal{height:4px;border-radius:2px;background:#46495f}
        QSlider::sub-page:horizontal{background:#ae9bff;border-radius:2px}
        QSlider::handle:horizontal{background:#efeaff;width:14px;margin:-5px 0;border-radius:7px}
        """)
        self.layout_row=QHBoxLayout(self)
        self.layout_row.setContentsMargins(8,8,14,8)
        self.layout_row.setSpacing(16)
        self.box=QWidget()
        player=QVBoxLayout(self.box)
        player.setContentsMargins(0,0,0,0)
        player.setSpacing(4)
        self.screen_area=Surface()
        self.screen_area.clicked.connect(self.toggle)
        player.addWidget(self.screen_area,1)
        self.media=QMediaPlayer(self)
        self.audio=QAudioOutput(self)
        self.sink=QVideoSink(self)
        self.media.setAudioOutput(self.audio)
        self.media.setVideoSink(self.sink)
        self.media.setActiveSubtitleTrack(-1)
        self.sink.videoFrameChanged.connect(self.frame)
        self.media.errorOccurred.connect(self.failed)
        self.media.playbackStateChanged.connect(self.state)
        self.media.positionChanged.connect(self.position)
        self.media.durationChanged.connect(self.duration)
        self.media.hasAudioChanged.connect(self.sound)
        self.play=button("",self.toggle)
        self.play.setToolTip("播放 / 暂停（空格）")
        self.play.setAccessibleName("播放或暂停")
        self.clock=QLabel()
        self.clock.setStyleSheet("font-size:9pt")
        self.seek=Seek(Qt.Horizontal)
        self.seek.sliderMoved.connect(self.scrub)
        self.seek.sliderReleased.connect(lambda:self.jump(self.seek.sliderPosition()))
        self.mute=button("",lambda:self.audio.setMuted(not self.audio.isMuted()))
        self.mute.setToolTip("静音 / 恢复原声")
        self.volume=QSlider(Qt.Horizontal)
        self.volume.setFixedWidth(66)
        self.volume.setRange(0,100)
        self.volume.valueChanged.connect(self.volume_changed)
        self.audio.mutedChanged.connect(self.sound)
        self.volume.setValue(65)
        self.expand=button("",self.fullscreen)
        self.expand.setIcon(symbol("expand"))
        self.expand.setToolTip("全屏预览（Esc 退出）")
        controls=row(self.play,self.clock,self.seek,self.mute,self.volume,self.expand)
        controls.setSpacing(7)
        player.addLayout(controls)
        self.layout_row.addWidget(self.box,5)
        meta=QVBoxLayout()
        meta.setSpacing(5)
        self.layout_row.addLayout(meta,3)
        badge=QLabel("  ✓  已导入  ")
        badge.setStyleSheet("background:#173b35;color:#85e6bc;border-radius:5px;font-weight:bold;padding:4px")
        self.replace=button("更换",choose)
        self.remove=button("移除",remove)
        self.remove.setToolTip("仅关闭当前视频，保留项目和原片")
        meta.addLayout(row(badge,None,self.replace,self.remove))
        self.name=QLabel()
        self.name.setTextFormat(Qt.PlainText)
        self.name.setStyleSheet("font-weight:bold;font-size:12pt")
        self.name.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
        self.info=QLabel()
        self.info.setStyleSheet("font-size:9pt;color:#b8c0d4")
        self.info.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
        meta.addStretch()
        meta.addWidget(self.name)
        meta.addWidget(self.info)
        meta.addStretch()
        self.cuts=QLabel()
        self.all=button("查看全部",self.overview)
        self.all.setStyleSheet("background:transparent;color:#c1afff;border:none;padding:1px")
        meta.addLayout(row(self.cuts,None,self.all))
        self.strip=QListWidget()
        self.strip.setViewMode(QListView.IconMode)
        self.strip.setFlow(QListView.LeftToRight)
        self.strip.setMovement(QListView.Static)
        self.strip.setWrapping(False)
        self.strip.setHorizontalScrollMode(QListView.ScrollPerPixel)
        self.strip.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.strip.setFixedHeight(96)
        self.strip.setIconSize(QSize(80,44))
        self.strip.setGridSize(QSize(92,72))
        self.strip.itemClicked.connect(lambda item:self.select(self.strip.row(item)))
        meta.addWidget(self.strip)
        self.full=None
        self.folder=None
        self.show_poster=True
        self.state()
        self.sound()
        QShortcut(Qt.Key_Space,self,activated=self.space)

    def space(self):
        if self.isVisible() and not isinstance(QApplication.focusWidget(),(QLineEdit,QPlainTextEdit)):
            self.toggle()

    def clear(self):
        self.folder=None
        self.media.stop()
        self.media.setSource(QUrl())
        self.screen_area.picture=QPixmap()
        self.strip.clear()

    def open(self,folder,p):
        self.clear()
        self.folder=folder
        original=Path(p["original"])
        self.proxy=folder/"source.mp4"
        source=original if original.is_file() else self.proxy
        info=p.get("source_info")
        if not info or not all(info):
            cap=cv2.VideoCapture(str(source))
            info=[cap.get(k) for k in (cv2.CAP_PROP_FRAME_WIDTH,cv2.CAP_PROP_FRAME_HEIGHT,cv2.CAP_PROP_FPS)]
            cap.release()
        self.filename=original.name
        self.name.setToolTip(str(original))
        self.elide()
        self.description=f"{int(info[0])} × {int(info[1])}   ·   {info[2]:.2f} FPS"
        self.fallback=source==self.proxy
        self.duration(round(p["frames"]*1000/FPS))
        if "source_cuts" in p:
            cuts=list(enumerate(p["source_cuts"]))
        else:
            cuts=sorted({(s["source"],s["a"]) for s in p["shots"] if not s.get("silent")},key=lambda pair:pair[1])
        self.seek.marks=[round(t*1000/FPS) for _,t in cuts]
        self.cuts.setText(f"原片分镜   ·   {len(cuts)} 镜")
        for i,(source_id,t) in enumerate(cuts):
            image=QPixmap(str(folder/f"{source_id}_1.jpg")).scaled(144,82,Qt.KeepAspectRatio,Qt.SmoothTransformation)
            item=QListWidgetItem(QIcon(image),f"{i+1:02}   {stamp(self.seek.marks[i])}",self.strip)
            item.setToolTip(f"跳转至第 {i+1} 镜")
        self.show_poster=True
        self.screen_area.picture=poster(folder,len(cuts))
        self.screen_area.update()
        self.position(0)
        self.media.setSource(QUrl.fromLocalFile(str(source.resolve())))
        self.play.setEnabled(True)
        self.seek.setEnabled(True)
        self.sound()

    def elide(self):
        if hasattr(self,"filename"):
            self.name.setText(self.name.fontMetrics().elidedText(self.filename,Qt.ElideMiddle,max(100,self.name.width()-6)))

    def resizeEvent(self,e):
        super().resizeEvent(e)
        self.elide()

    def failed(self,*_):
        if not self.folder:
            return
        if not self.fallback:
            self.fallback=True
            self.media.setSource(QUrl.fromLocalFile(str(self.proxy.resolve())))
            self.duration(self.seek.maximum())
        else:
            self.play.setEnabled(False)
            self.seek.setEnabled(False)
            self.info.setText("无法播放预览，请检查源文件或更换视频")

    def sound(self,*_):
        enabled=self.media.hasAudio()
        self.volume.setEnabled(enabled)
        self.mute.setEnabled(enabled)
        quiet=self.audio.isMuted() or not self.audio.volume() or not enabled
        self.mute.setIcon(symbol("mute" if quiet else "sound"))
        self.mute.setToolTip(("取消静音" if quiet else "静音") if enabled else "预览无音轨")

    def volume_changed(self,value):
        self.audio.setVolume(value/100)
        self.audio.setMuted(value==0)
        self.sound()

    def state(self,*_):
        active=self.media.isPlaying()
        self.screen_area.playing=active
        self.screen_area.update()
        self.play.setIcon(symbol("pause" if active else "play"))

    def frame(self,frame):
        if self.show_poster or not frame.isValid():
            return
        pic=QPixmap.fromImage(frame.toImage())
        if frame.rotation().value:
            pic=pic.transformed(QTransform().rotate(frame.rotation().value))
        self.screen_area.picture=pic
        self.screen_area.update()

    def duration(self,ms):
        if ms>0 and self.folder:
            self.seek.setRange(0,ms)
            self.info.setText(("无声代理" if self.fallback else self.description)+"   ·   "+stamp(ms))
            self.position(self.media.position())

    def scrub(self,ms):
        self.clock.setText(stamp(ms)+" / "+stamp(self.seek.maximum()))

    def position(self,ms):
        if self.seek.isSliderDown():
            return
        self.scrub(ms)
        self.seek.setValue(ms)
        i=bisect_right(self.seek.marks,ms)-1
        if 0<=i<self.strip.count() and i!=self.strip.currentRow():
            self.strip.setCurrentRow(i)
            self.strip.scrollToItem(self.strip.item(i))

    def jump(self,ms):
        if self.play.isEnabled():
            self.show_poster=False
            if not self.media.isPlaying():
                self.media.pause()
            self.media.setPosition(ms)
            self.position(ms)

    def select(self,i):
        if 0<=i<len(self.seek.marks):
            self.jump(self.seek.marks[i])

    def toggle(self):
        if not self.play.isEnabled():
            return
        if self.media.isPlaying():
            self.media.pause()
        else:
            self.show_poster=False
            if self.media.position()>=self.seek.maximum():
                self.jump(0)
            self.media.play()

    def fullscreen(self):
        if self.full:
            self.full.accept()
            return
        self.full=QDialog(self)
        self.full.setWindowTitle("原片预览")
        box=QVBoxLayout(self.full)
        box.setContentsMargins(0,0,0,0)
        box.addWidget(self.box)
        self.box.show()
        self.expand.setIcon(symbol("restore"))
        QShortcut(Qt.Key_Space,self.full,activated=self.toggle)
        self.full.showFullScreen()
        self.full.finished.connect(self.restore)

    def restore(self,*_):
        self.layout_row.insertWidget(0,self.box,5)
        self.box.show()
        self.expand.setIcon(symbol("expand"))
        self.full.deleteLater()
        self.full=None

    def overview(self):
        self.media.pause()
        d=QDialog(self)
        d.setWindowTitle("原片分镜  ·  选择画面定位到原片")
        d.resize(min(920,self.window().width()-60),min(560,self.window().height()-60))
        grid=QListWidget()
        grid.setViewMode(QListView.IconMode)
        grid.setResizeMode(QListView.Adjust)
        grid.setMovement(QListView.Static)
        grid.setIconSize(QSize(144,82))
        grid.setGridSize(QSize(168,118))
        for i in range(self.strip.count()):
            grid.addItem(self.strip.item(i).clone())
        grid.setCurrentRow(self.strip.currentRow())
        grid.itemClicked.connect(lambda _:d.accept())
        grid.itemActivated.connect(lambda _:d.accept())
        QVBoxLayout(d).addWidget(grid)
        if d.exec():
            self.select(grid.currentRow())
        d.deleteLater()

