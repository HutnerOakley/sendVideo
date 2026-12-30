"""Remake review player. Playback uses the actual rendered file, including its audio."""
from bisect import bisect_right
from pathlib import Path
import cv2

from PySide6.QtCore import Qt,Signal,QRect,QSize,QPoint,QUrl
from PySide6.QtGui import QPainter,QColor,QPixmap,QShortcut
from PySide6.QtMultimedia import QMediaPlayer,QAudioOutput,QVideoSink
from PySide6.QtWidgets import (QWidget,QVBoxLayout,QLabel,QDialog,QScrollArea,QSizePolicy,
                               QFrame,QFileDialog)
from widgets import pix,button,row,combo
from media import FPS
from panels import check
from remake import source_pos,inside
from source_preview import Seek,symbol,stamp
from shot_player import slider

class Screen(QWidget):
    clicked=Signal()
    def __init__(self):
        super().__init__()
        self.primary=QPixmap()
        self.second=QPixmap()
        self.message=""
        self.compare=-1
        self.divider=50
        self.setMinimumHeight(110)
        self.setCursor(Qt.PointingHandCursor)

    def mouseReleaseEvent(self,e):
        if e.button()==Qt.LeftButton:
            self.clicked.emit()

    def paintEvent(self,e):
        q=QPainter(self)
        q.setRenderHint(QPainter.SmoothPixmapTransform)
        q.fillRect(self.rect(),QColor("#090c12"))
        def draw(img,rect):
            if img.isNull():
                q.setPen(QColor("#b9b6d6"))
                q.drawText(rect,Qt.AlignCenter,"新增镜头或无对应参考")
                return
            box=QRect(QPoint(),img.size().scaled(rect.size(),Qt.KeepAspectRatio))
            box.moveCenter(rect.center())
            q.drawPixmap(box,img)
        if self.compare==0:
            left=self.rect()
            left.setWidth(self.width()//2)
            draw(self.second,left)
            draw(self.primary,left.translated(left.width(),0))
        elif self.compare==1:
            draw(self.primary,self.rect())
            x=int(self.width()*self.divider/100)
            q.save()
            q.setClipRect(0,0,x,self.height())
            q.fillRect(self.rect(),QColor("#090c12"))
            draw(self.second,self.rect())
            q.restore()
            q.setPen(QColor("#c6bbff"))
            q.drawLine(x,0,x,self.height())
        elif self.compare==2:
            draw(self.second,self.rect())
        elif not self.primary.isNull():
            draw(self.primary,self.rect())
        if self.message:
            q.fillRect(self.rect(),QColor(9,12,18,150))
            q.setPen(QColor("#ede9ff"))
            q.drawText(self.rect().adjusted(16,0,-16,0),Qt.AlignCenter|Qt.TextWordWrap,self.message)
        q.end()

class Timeline(QWidget):
    seek=Signal(int)
    edit=Signal(int)
    def __init__(self):
        super().__init__()
        self.shots=[]
        self.starts=[]
        self.position=0
        self.wave=[]
        self.duration=1
        self.zoom=1
        self.setFixedHeight(78)
        self.setToolTip("单击定位 · 双击返回分镜编辑 · 红色提示需要核对")

    def load(self,folder,shots,wave):
        self.shots=shots
        self.wave=wave
        self.starts=[]
        self.thumbs=[]
        n=0
        for s in shots:
            self.starts.append(round(n*1000/FPS))
            n+=s["length"]
            path=inside(folder,s.get("frame") or f"{s['source']}_1.jpg")
            self.thumbs.append(QPixmap(str(path)).scaled(132,52,Qt.KeepAspectRatio,Qt.SmoothTransformation))
        self.duration=max(1,round(n*1000/FPS))
        self.position=0
        self.update()

    def index(self,ms):
        return max(0,bisect_right(self.starts,ms)-1)

    def mousePressEvent(self,e):
        self.seek.emit(round(e.position().x()*self.duration/self.width()))

    def mouseDoubleClickEvent(self,e):
        self.edit.emit(self.index(round(e.position().x()*self.duration/self.width())))

    def paintEvent(self,e):
        q=QPainter(self)
        q.fillRect(self.rect(),QColor("#151b26"))
        def x(ms):
            return round(ms*self.width()/self.duration)
        for i,s in enumerate(self.shots):
            start=x(self.starts[i])
            end=x(self.starts[i+1]) if i+1<len(self.shots) else self.width()
            box=QRect(start,0,max(1,end-start-2),50)
            if not box.intersects(e.rect()):
                continue
            q.save()
            q.setClipRect(box)
            active=i==self.index(self.position)
            q.fillRect(box,QColor("#514374" if active else "#252c3c"))
            img=self.thumbs[i]
            q.drawPixmap(start+1,0,img)
            q.fillRect(start,27,max(1,end-start),23,QColor(10,14,25,190))
            q.setPen(QColor("#f6f4ff"))
            q.drawText(start+5,43,f"{s.get('number',i+1):02}    {s['length']/FPS:.1f}s")
            q.setPen(QColor("#f58d86" if s.get("problem") else "#bea5ff" if active else "#5e667c"))
            q.drawRect(box.adjusted(0,0,-1,-1))
            q.restore()
        if self.wave:
            q.setPen(QColor("#6bcbb4"))
            for j,v in enumerate(self.wave):
                h=max(1,round(12*v/32768))
                a=round(j*self.width()/len(self.wave))
                b=round((j+1)*self.width()/len(self.wave))
                q.fillRect(a,64-h,max(1,b-a),2*h,QColor("#60baa9"))
        else:
            q.setPen(QColor("#909cb1"))
            q.drawText(5,69,"暂无音频波形")
        q.setPen(QColor("#fff0b8"))
        q.drawLine(x(self.position),0,x(self.position),78)
        q.end()

class FinalPlayer(QWidget):
    edit=Signal(str)
    def __init__(self):
        super().__init__()
        self.media=QMediaPlayer(self)
        self.sink=QVideoSink(self)
        self.audio=QAudioOutput(self)
        self.media.setVideoSink(self.sink)
        self.media.setAudioOutput(self.audio)
        self.sink.videoFrameChanged.connect(self.frame)
        self.media.positionChanged.connect(self.position)
        self.media.playbackStateChanged.connect(self.state)
        self.media.errorOccurred.connect(self.error)
        self.media.mediaStatusChanged.connect(self.ready)
        self.cap=None
        self.peer=""
        self.path=None
        self.full=None
        self.initial=0
        self.box=QVBoxLayout(self)
        self.box.setContentsMargins(0,0,0,0)
        self.stage=QWidget()
        box=QVBoxLayout(self.stage)
        box.setContentsMargins(0,0,0,0)
        box.setSpacing(4)
        self.box.addWidget(self.stage,1)
        self.compare_row=QWidget()
        self.compare_mode=combo(["左右对比","滑动对比","仅参考","仅成片"])
        self.sync=combo(["分镜比例","分镜等时","全片时间"])
        self.wipe=slider(50)
        self.hold=button("按住看参考",lambda:None)
        self.compare_label=QLabel("左原片 · 右成片")
        self.compare_label.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
        line=row(self.compare_label,self.compare_mode,self.sync,self.wipe,self.hold)
        line.setContentsMargins(0,0,0,0)
        self.compare_row.setLayout(line)
        box.addWidget(self.compare_row)
        self.compare_row.hide()
        self.screen=Screen()
        self.screen.clicked.connect(self.toggle)
        box.addWidget(self.screen,1)
        self.compare_mode.currentIndexChanged.connect(self.compare_frame)
        self.sync.currentIndexChanged.connect(self.compare_frame)
        self.wipe.valueChanged.connect(self.compare_frame)
        self.hold.pressed.connect(self.compare_frame)
        self.hold.released.connect(self.compare_frame)
        self.seek=Seek(Qt.Horizontal)
        self.seek.sliderMoved.connect(self.jump)
        self.seek.sliderPressed.connect(self.media.pause)
        self.seek.sliderReleased.connect(lambda:self.jump(self.seek.sliderPosition()))
        self.clock=QLabel()
        self.current=QLabel()
        box.addLayout(row(self.current,self.seek,self.clock))
        self.play=button("",self.toggle)
        self.play.setIcon(symbol("play"))
        self.play.setToolTip("播放 / 暂停")
        self.speed=combo(["0.5×","1×","1.5×","2×"])
        self.speed.setCurrentIndex(1)
        self.speed.currentIndexChanged.connect(lambda i:self.media.setPlaybackRate((i+1)*.5))
        self.volume=slider(60)
        self.volume.valueChanged.connect(self.set_volume)
        self.set_volume(60)
        self.mute=button("",self.muting)
        self.mute.setIcon(symbol("sound"))
        self.loop=check("循环本镜")
        self.expand=button("",self.fullscreen)
        self.expand.setIcon(symbol("expand"))
        self.expand.setToolTip("全屏预览 · Esc 返回")
        box.addLayout(row(button("上一镜",lambda:self.skip(-1)),self.play,button("下一镜",lambda:self.skip(1)),
                          button("−1帧",lambda:self.step(-1)),button("+1帧",lambda:self.step(1)),self.speed,self.loop,
                          None,self.mute,self.volume,self.expand))
        self.timeline=Timeline()
        self.timeline.seek.connect(self.jump)
        self.timeline.edit.connect(self.edit_index)
        self.track=QScrollArea()
        self.track.setWidget(self.timeline)
        self.track.setFrameShape(QFrame.NoFrame)
        self.track.setFixedHeight(97)
        self.track.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.track.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.track.setStyleSheet("QScrollBar:horizontal{background:#181c27;height:12px} QScrollBar::handle:horizontal{background:#555e78;border-radius:5px;min-width:25px} QScrollBar::add-line:horizontal,QScrollBar::sub-line:horizontal{width:0}")
        self.track.setWidgetResizable(True)
        self.fold=button("收起时间线",self.fold_track)
        self.box.addLayout(row(self.fold,button("−",lambda:self.zoom(-1)),button("＋",lambda:self.zoom(1)),None,
            button("保存画面",self.capture),button("编辑本镜",lambda:self.edit_index(self.timeline.index(self.timeline.position)))))
        self.box.addWidget(self.track)
        sc=QShortcut("Space",self.stage)
        sc.setContext(Qt.WidgetWithChildrenShortcut)
        sc.activated.connect(self.toggle)

    def fold_track(self):
        self.track.setVisible(self.track.isHidden())
        self.fold.setText("展开时间线" if self.track.isHidden() else "收起时间线")

    def zoom(self,delta):
        track=self.timeline
        track.zoom=max(1,min(8,track.zoom+delta))
        track.setMinimumWidth(0 if track.zoom==1 else max(len(track.shots)*72,self.track.viewport().width())*track.zoom)
        self.follow()

    def set_volume(self,v):
        self.audio.setVolume(v/100)

    def muting(self):
        self.audio.setMuted(not self.audio.isMuted())
        self.mute.setIcon(symbol("mute" if self.audio.isMuted() else "sound"))

    def state(self,*_):
        self.play.setIcon(symbol("pause" if self.media.isPlaying() else "play"))

    def error(self,*_):
        if self.path:
            self.screen.message="播放失败，请检查文件或使用外部播放器\n"+self.media.errorString()
            self.screen.update()

    def clear(self):
        self.path=None
        self.media.stop()
        self.media.setSource(QUrl())
        self.release_peer()
        self.screen.primary=QPixmap()
        self.screen.second=QPixmap()
        self.screen.update()

    def release_peer(self):
        if self.cap is not None:
            self.cap.release()
        self.cap=None

    def load(self,folder,path,shots,info,message="",initial=0):
        self.clear()
        self.folder=folder
        self.path=path
        self.peer=""
        self.rate=info.get("fps",FPS)
        self.timeline.load(folder,shots,info.get("waveform",[]))
        self.seek.setRange(0,self.timeline.duration)
        self.seek.marks=self.timeline.starts
        self.screen.message=message
        self.initial=min(initial,max(0,self.timeline.duration-1))
        self.play.setEnabled(bool(path))
        self.loop.setChecked(False)
        self.zoom(0)
        if path:
            self.media.setSource(QUrl.fromLocalFile(str(path)))
        self.position(self.initial or 0)
        self.screen.update()

    def ready(self,status):
        if status==QMediaPlayer.LoadedMedia and self.path and self.initial is not None:
            start,self.initial=self.initial,None
            self.media.setActiveSubtitleTrack(-1)
            self.media.pause()
            self.jump(start)
        elif status==QMediaPlayer.EndOfMedia and self.loop.isChecked() and self.timeline.starts:
            self.jump(self.timeline.starts[-1])
            self.media.play()

    def frame(self,frame):
        if frame.isValid() and self.path:
            self.screen.primary=QPixmap.fromImage(frame.toImage())
            self.compare_frame()

    def compare_to(self,enabled,peer=""):
        self.release_peer()
        self.peer=peer
        self.compare_label.setText("左旧版 · 右当前" if peer else "左原片 · 右成片")
        self.sync.setEnabled(not peer)
        self.compare_row.setVisible(enabled)
        self.compare_frame()

    def compare_frame(self,*_):
        screen=self.screen
        mode=2 if self.hold.isDown() else self.compare_mode.currentIndex()
        screen.compare=-1 if self.compare_row.isHidden() else mode
        self.wipe.setEnabled(mode==1)
        screen.divider=self.wipe.value()
        t=self.timeline
        if screen.compare in (0,1,2) and t.shots:
            i=t.index(t.position)
            s=t.shots[i]
            path=self.peer or self.folder/"source.mp4"
            if self.cap is None:
                self.cap=cv2.VideoCapture(str(path))
            pos=round(t.position*(self.cap.get(cv2.CAP_PROP_FPS) or FPS)/1000)
            if not self.peer and self.sync.currentIndex()!=2:
                offset=(t.position-t.starts[i])*FPS/1000
                if not self.sync.currentIndex():
                    offset*=sum(b-a for a,b in s["ranges"])/s["length"]
                pos=-1 if s.get("silent") else source_pos(s,round(offset))
            screen.second=QPixmap()
            if 0<=pos<self.cap.get(cv2.CAP_PROP_FRAME_COUNT):
                if int(self.cap.get(cv2.CAP_PROP_POS_FRAMES))!=pos:
                    self.cap.set(cv2.CAP_PROP_POS_FRAMES,pos)
                ok,img=self.cap.read()
                if ok:
                    screen.second=pix(img)
        screen.update()

    def follow(self):
        t=self.timeline
        x=int(t.position*t.width()/t.duration)
        self.track.ensureVisible(x,0,48,0)

    def position(self,ms):
        t=self.timeline
        if not t.shots:
            return
        prior=t.index(t.position)
        if self.loop.isChecked() and self.media.isPlaying() and t.index(ms)!=prior:
            self.jump(t.starts[prior])
            return
        t.position=ms
        i=t.index(ms)
        self.current.setText(f"第 {t.shots[i].get('number',i+1):02} 镜")
        self.clock.setText(stamp(ms)+" / "+stamp(t.duration))
        if not self.seek.isSliderDown():
            self.seek.setValue(ms)
        self.follow()
        t.update()
        if not self.path or self.screen.primary.isNull():
            self.screen.primary=t.thumbs[i]
            self.screen.update()

    def jump(self,ms):
        t=self.timeline
        ms=max(0,min(ms,t.duration-1))
        t.position=ms
        self.position(ms)
        if self.path:
            self.media.setPosition(ms)
        self.compare_frame()

    def skip(self,d):
        t=self.timeline
        if t.starts:
            self.jump(t.starts[max(0,min(len(t.starts)-1,t.index(t.position)+d))])

    def step(self,d):
        self.media.pause()
        self.jump(round((round(self.timeline.position*self.rate/1000)+d)*1000/self.rate))

    def edit_index(self,i):
        if i<len(self.timeline.shots):
            self.media.pause()
            self.edit.emit(self.timeline.shots[i]["id"])

    def toggle(self):
        if not self.path:
            return
        if self.media.isPlaying():
            self.media.pause()
        else:
            if self.media.position()>=self.timeline.duration-10:
                self.jump(0)
            self.media.play()

    def capture(self):
        if not self.screen.primary.isNull() and self.path:
            path,_=QFileDialog.getSaveFileName(self,"保存当前画面","成片截图.png","PNG (*.png)")
            if path and not self.screen.primary.save(path,"PNG"):
                raise ValueError("截图保存失败")

    def fullscreen(self):
        if self.full:
            self.full.close()
            return
        dialog=QDialog(self)
        self.full=dialog
        QVBoxLayout(dialog).addWidget(self.stage)
        dialog.setWindowState(Qt.WindowFullScreen)
        dialog.exec()
        self.box.insertWidget(0,self.stage,1)
        self.stage.show()
        self.full=None
        dialog.deleteLater()
