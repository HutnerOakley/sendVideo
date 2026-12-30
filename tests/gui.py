import os,sys,json,time,faulthandler
from pathlib import Path
os.environ["QT_QPA_PLATFORM"]="offscreen"
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
from app import *
import app as ui
import tempfile
faulthandler.dump_traceback_later(90,exit=True)
q=QApplication([])
q.setStyle("Fusion")
q.setStyleSheet(CSS)
temp=tempfile.TemporaryDirectory(dir=ROOT/"work")
ui.ROOT=Path(temp.name)
s=Studio()
dialog=Config(s)
dialog.modes["cloud"].click()
dialog.keys["cloud"].setText("test-token")
assert "test-token" not in str(dialog.values()[0])
assert dialog.values()[0]["vision"]=="cloud"
s.show()
q.processEvents()
s.import_file(str(ROOT/"examples/测试片.mp4"))
def wait():
    while s.worker:
        q.processEvents()
        time.sleep(.01)
    q.processEvents()
wait()
assert s.list.count()==2
s.list.setCurrentRow(1)
s.note.setPlainText("测试第二镜")
assert not hasattr(s,"subs")
s.style.setCurrentRow(1)
s.view.setCurrentIndex(1)
s.ratio.setCurrentIndex(1)
q.processEvents()
s.grab().save("work/gui.png")
s.save()
project=json.loads((s.folder/"project.json").read_text("utf8"))
assert project["shots"][1]["note"]=="测试第二镜"
assert "第二镜" in project["shots"][1]["dialog"]
s.load(s.folder,project)

s.offline()
wait()
assert (s.output/"01_完整成片/带原声.mp4").is_file()
# Exercise the asynchronous media load before closing and releasing the temporary export.
deadline=time.monotonic()+12
while not s.player.sink.videoFrame().isValid() and time.monotonic()<deadline:
    q.processEvents()
    time.sleep(.01)
assert s.player.sink.videoFrame().isValid() and s.player.media.hasVideo()
s.close()
q.processEvents()
temp.cleanup()
faulthandler.cancel_dump_traceback_later()
print("ok")
