"""Source ranges and generated clips on a shared shot playhead."""
import time
import cv2
import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtGui import QShortcut
from PySide6.QtWidgets import (QWidget,QVBoxLayout,QLabel,QTabBar,QDialog,QSlider,QSizePolicy)
from widgets import button,combo,row
from panels import check
from media import FPS,read_img,put_img,fit,render_filter
from source_preview import Seek,symbol
from remake import inside,source_pos,invalidate,uid

def tabs(names):
    bar=QTabBar()
    bar.setDrawBase(False)
    bar.setExpanding(False)
    for text in names:
        bar.addTab(text)
    return bar

def slider(value):
    w=QSlider(Qt.Horizontal)
    w.setRange(0,100)
    w.setValue(value)
    w.setFixedWidth(66)
    return w

class ShotPlayer:
    def build_player(self,layout):
        self.player_layout=layout
        self.captures={}
        self.position_frame=0
        self.screen_box=QWidget()
        box=QVBoxLayout(self.screen_box)
        box.setContentsMargins(0,0,0,0)
        box.setSpacing(4)
        layout.addWidget(self.screen_box,1)
        self.view=tabs(["原片参考","生成首帧","效果对比","生成视频","滤镜"])
        self.view.currentChanged.connect(self.show_frame)
        box.addLayout(row(self.view,None,button("历史版本",self.history_dialog)))
        self.monitor=self.picture(None,92)
        self.monitor.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Ignored)
        box.addWidget(self.monitor,1)
        self.keys_row=QWidget()
        keys=row(*[button(t,lambda k=k:self.seek_to(round(k*self.playhead.maximum()/2))) for k,t in enumerate(["起始","中间","结尾"])],
                 None,button("截为构图参考",self.capture_reference),button("恢复默认",lambda:self.reference("")))
        keys.setContentsMargins(0,0,0,0)
        self.keys_row.setLayout(keys)
        box.addWidget(self.keys_row)
        self.shot_compare_row=QWidget()
        self.shot_compare=combo(["首帧并排","首帧滑动","视频并排","视频滑动"])
        self.sync_mode=combo(["按比例同步","按秒同步"])
        self.wipe=slider(50)
        line=row(self.shot_compare,self.sync_mode,QLabel("分界"),self.wipe,None)
        line.setContentsMargins(0,0,0,0)
        self.shot_compare_row.setLayout(line)
        box.addWidget(self.shot_compare_row)
        self.shot_compare.currentIndexChanged.connect(self.show_frame)
        self.sync_mode.currentIndexChanged.connect(self.show_frame)
        self.wipe.valueChanged.connect(lambda:self.seek_to(self.position_frame))
        self.clock_label=QLabel()
        self.playhead=Seek(Qt.Horizontal)
        self.playhead.marks=[]
        self.playhead.sliderMoved.connect(self.seek_to)
        self.playhead.sliderPressed.connect(self.stop_play)
        self.playhead.sliderReleased.connect(lambda:self.seek_to(self.playhead.sliderPosition()))
        box.addLayout(row(self.playhead,self.clock_label))
        self.play=button("播放",self.toggle)
        self.loop=check("循环")
        self.chain=check("连播")
        self.speed=combo(["0.5×","1×","2×"])
        self.speed.setCurrentIndex(1)
        self.speed.currentIndexChanged.connect(self.stop_play)
        self.mute_shot=check("原声")
        self.mute_shot.toggled.connect(self.stop_play)
        self.loudness=slider(65)
        self.loudness.valueChanged.connect(lambda v:self.preview.volume.setValue(v))
        full=button("",self.full_preview)
        full.setIcon(symbol("expand"))
        full.setToolTip("全屏查看，Esc 返回")
        self.zoom=combo(["适应","1.5×","2×","3×"])
        self.zoom.currentIndexChanged.connect(lambda:self.seek_to(self.position_frame))
        box.addLayout(row(self.play,button("−1帧",lambda:self.step(-1)),button("+1帧",lambda:self.step(1)),
                          self.loop,self.chain,self.speed,None,self.mute_shot,self.loudness,self.zoom,full))
        sc=QShortcut("Space",self.screen_box)
        sc.setContext(Qt.WidgetWithChildrenShortcut)
        sc.activated.connect(self.toggle)
        self.full_dialog=None

    def full_preview(self):
        if self.full_dialog:
            self.full_dialog.close()
            return
        d=QDialog(self)
        self.full_dialog=d
        QVBoxLayout(d).addWidget(self.screen_box)
        d.setStyleSheet("QTabBar::tab:selected{background:#594389;color:white}")
        d.setWindowState(Qt.WindowFullScreen)
        d.exec()
        self.stop_play()
        self.player_layout.insertWidget(0,self.screen_box,1)
        self.screen_box.show()
        self.full_dialog=None

    def show_frame(self,*_):
        if not self.p or self.loading:
            return
        self.stop_play()
        s=self.shot()
        mode=self.view.currentIndex()
        self.keys_row.setVisible(mode==0)
        self.shot_compare_row.setVisible(mode==2)
        self.wipe.setEnabled(self.shot_compare.currentIndex()%2==1)
        self.sync_mode.setEnabled(self.shot_compare.currentIndex()>=2)
        self.chain.setEnabled(mode in (0,3,4))
        length=sum(b-a for a,b in s["ranges"]) if mode in (0,4) else s["length"]
        self.playhead.setRange(0,length-1)
        self.play.setEnabled(mode!=1 and (mode!=2 or self.shot_compare.currentIndex()>=2))
        self.mute_shot.setEnabled(self.preview.media.hasAudio() and not s.get("silent"))
        self.seek_to(0)

    def read_position(self,path,pos):
        if path not in self.captures:
            self.captures[path]=cv2.VideoCapture(str(path))
        cap=self.captures[path]
        if int(cap.get(cv2.CAP_PROP_POS_FRAMES))!=pos:
            cap.set(cv2.CAP_PROP_POS_FRAMES,pos)
        return cap.read()[1]

    def source_index(self):
        s=self.shot()
        n=sum(b-a for a,b in s["ranges"])
        t=self.position_frame
        if self.view.currentIndex()==3 or (self.view.currentIndex()==2 and not self.sync_mode.currentIndex()):
            t=t*n//s["length"]
        return source_pos(s,t)

    def seek_to(self,pos):
        if not self.p or self.loading:
            return
        self.position_frame=pos=max(0,min(self.playhead.maximum(),pos))
        self.playhead.setValue(pos)
        self.clock_label.setText(f"{pos/FPS:.2f} / {(self.playhead.maximum()+1)/FPS:.2f} s")
        s=self.shot()
        mode=self.view.currentIndex()
        compare=self.shot_compare.currentIndex()
        moving=mode==3 or (mode==2 and compare>=2)
        def source():
            return self.read_position(self.folder/"source.mp4",self.source_index())
        try:
            if mode in (0,4):
                img=source()
                if mode==4 and img is not None:
                    size=(360,640) if self.p["ratio"]=="9:16" else (640,360)
                    img=fit(render_filter(img,self.p["style"]),*size,self.p["crop"])
            else:
                ref=s.get("clip" if moving else "frame")
                if not ref:
                    self.monitor.setText(("暂无视频" if moving else "暂无首帧")+"  ·  "+("可在历史版本中查看上次结果" if s["history"] else "使用右侧生成按钮开始制作"))
                    return
                path=inside(self.folder,ref)
                img=self.read_position(path,pos) if moving else read_img(path)
                if mode==2 and img is not None:
                    left=source() if moving else read_img(inside(self.folder,s.get("reference") or f"{s['source']}_1.jpg"))
                    size=(432,768) if self.p["ratio"]=="9:16" else (768,432)
                    a,b=fit(left,*size),fit(img,*size)
                    if compare%2:
                        line=int(self.wipe.value()*size[0]/100)
                        b[:,:line]=a[:,:line]
                        b[:,line:line+2]=255
                        img=b
                    else:
                        img=np.hstack([a,b])
            if img is None:
                self.monitor.setText("无法读取此帧")
                self.stop_play()
                return
            h,w=img.shape[:2]
            z=(1-1/[1,1.5,2,3][self.zoom.currentIndex()])/2
            x,y=int(w*z),int(h*z)
            self.monitor.show_image(img[y:h-y,x:w-x].copy())
        finally:
            if not self.timer.isActive():
                self.release_caps()

    def step(self,n):
        self.stop_play()
        self.seek_to(self.position_frame+n)

    def capture_reference(self):
        self.stop_play()
        name=uid()+".jpg"
        try:
            put_img(self.folder/name,self.read_position(self.folder/"source.mp4",self.source_index()))
        finally:
            self.release_caps()
        self.reference(name)

    def reference(self,name):
        s=self.shot()
        if not s["locked"] and s.get("reference","")!=name:
            invalidate(s,True,False)
            s.update(reference=name,continuity=0)
            self.changed()
            self.status.setText("构图参考已更新，可在「查看请求」中核对。")

    def toggle(self):
        if self.timer.isActive():
            self.stop_play()
            return
        if not self.play.isEnabled() or (self.view.currentIndex() in (2,3) and not self.shot().get("clip")):
            self.status.setText("请先生成视频")
            return
        if self.position_frame>=self.playhead.maximum():
            self.seek_to(0)
        self.rate=[.5,1,2][self.speed.currentIndex()]
        self.started=time.monotonic()-self.position_frame/(FPS*self.rate)
        if self.mute_shot.isEnabled() and self.mute_shot.isChecked():
            media=self.preview.media
            ratio=sum(b-a for a,b in self.shot()["ranges"])/(self.playhead.maximum()+1)
            media.setPlaybackRate(self.rate*(1 if self.view.currentIndex()==2 and self.sync_mode.currentIndex() else ratio))
            self.preview.volume.setValue(self.loudness.value())
            self.preview.audio.setMuted(False)
            media.setPosition(round(self.source_index()*1000/FPS))
            media.play()
        self.play.setText("暂停")
        self.timer.start(max(8,int(800/FPS/self.rate)))

    def tick(self):
        pos=int((time.monotonic()-self.started)*FPS*self.rate)
        if pos>self.playhead.maximum():
            self.stop_play()
            if self.loop.isChecked():
                self.seek_to(0)
                self.toggle()
            elif self.chain.isEnabled() and self.chain.isChecked() and self.current+1<self.list.count():
                self.list.setCurrentRow(self.current+1)
                self.toggle()
            else:
                self.seek_to(self.playhead.maximum())
        elif pos!=self.position_frame:
            self.seek_to(pos)
            media=self.preview.media
            stamp=round(self.source_index()*1000/FPS)
            if media.isPlaying() and abs(media.position()-stamp)>160:
                media.setPosition(stamp)

    def release_caps(self):
        for cap in self.captures.values():
            cap.release()
        self.captures.clear()

    def stop_play(self,*_):
        if self.timer.isActive():
            self.preview.media.pause()
            self.preview.media.setPlaybackRate(1)
        self.timer.stop()
        self.release_caps()
        self.play.setText("播放")
