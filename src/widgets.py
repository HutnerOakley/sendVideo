from PySide6.QtCore import Qt, QThread, Signal, QSize
from PySide6.QtGui import QPixmap, QImage
from PySide6.QtWidgets import QLabel, QPushButton, QComboBox, QHBoxLayout

def label(t,name="hint"):
    v=QLabel(t)
    v.setObjectName(name)
    v.setWordWrap(True)
    return v

def button(t,fn,primary=False):
    b=QPushButton(t)
    if primary:
        b.setObjectName("primary")
    b.clicked.connect(lambda checked=False: fn())
    return b

def combo(items):
    v=QComboBox()
    v.addItems(list(items))
    return v

def row(*items):
    h=QHBoxLayout()
    for obj in items:
        if obj is None:
            h.addStretch()
        else:
            h.addWidget(obj)
    return h

def pix(img):
    h,w=img.shape[:2]
    return QPixmap.fromImage(QImage(img.data,w,h,img.strides[0],QImage.Format_BGR888).copy())

class Job(QThread):
    progress=Signal(str,int,str,object)
    def __init__(self,fn,key):
        super().__init__()
        self.fn,self.key=fn,key
        self.error=""
        self.paused=self.connection_error=False
        self.result=None

    def run(self):
        def report(t,n,phase="",snapshot=None):
            if self.isInterruptionRequested():
                self.paused=True
                raise InterruptedError("任务已暂停，已完成的镜头保存在项目中。")
            self.progress.emit(t,n,phase,snapshot)
        try:
            self.result=self.fn(report)
        except Exception as exc:
            self.connection_error=isinstance(exc,ConnectionError)
            msg=str(exc) or type(exc).__name__
            for secret in self.key:
                if secret:
                    msg=msg.replace(secret,"[隐藏]")
            self.error=msg

class Preview(QLabel):
    original=None
    def show_image(self,image):
        self.original=pix(image)
        self.fit_image()

    def setText(self,text):
        self.original=None
        super().setText(text)

    def fit_image(self):
        if self.original is not None:
            self.setPixmap(self.original.scaled(self.size()-QSize(8,8),Qt.KeepAspectRatio,Qt.SmoothTransformation))

    def resizeEvent(self,event):
        super().resizeEvent(event)
        self.fit_image()
