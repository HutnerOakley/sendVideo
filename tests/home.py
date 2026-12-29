"""Desktop interaction regression tests. No external model calls."""
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from threading import Event
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
import app as ui
from PySide6.QtCore import Qt,QPoint,QMimeData,QUrl
from PySide6.QtGui import QDragEnterEvent,QDropEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication,QMessageBox,QTableWidget
from media import ROOT,scan
from routing import load_settings

def pump(until,timeout=30):
    end=time.monotonic()+timeout
    while not until():
        QApplication.processEvents()
        if time.monotonic()>end:
            raise TimeoutError("UI timeout")
        time.sleep(.01)
    QApplication.processEvents()

class Home(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.q=QApplication([])
        cls.q.setStyle("Fusion")
        cls.q.setStyleSheet(ui.CSS)
        cls.temp=tempfile.TemporaryDirectory(dir=ROOT/"work")
        cls.base=Path(cls.temp.name)
        cls.src=ROOT/"examples/测试片.mp4"
        shutil.copytree(ROOT/"examples",cls.base/"examples")
        cls.project=scan(cls.src,cls.base/"sample",lambda *args:None)
        cls.errors=[]
        cls.hook=sys.excepthook
        sys.excepthook=lambda *args: cls.errors.append(str(args[1]))

    @classmethod
    def tearDownClass(cls):
        sys.excepthook=cls.hook
        cls.temp.cleanup()

    def setUp(self):
        for p in [patch.object(ui,"ROOT",self.base),patch.object(QMessageBox,"warning"),
                  patch.object(QMessageBox,"information"),
                  patch.object(QMessageBox,"question",side_effect=lambda parent,title,*args:QMessageBox.Yes if title=="确认生成" else QMessageBox.No)]:
            p.start()
            self.addCleanup(p.stop)
        self.s=ui.Studio()
        self.s.setAttribute(Qt.WA_DontShowOnScreen)
        self.s.show()
        self.q.processEvents()

    def tearDown(self):
        if self.s.worker:
            self.s.interrupt()
            self.wait()
        self.s.close()
        self.assertFalse(self.errors)

    def wait(self):
        pump(lambda:self.s.worker is None)

    def load(self):
        d=self.base/self._testMethodName
        shutil.copytree(self.base/"sample",d)
        self.s.load(d,ui.deepcopy(self.project))
        self.q.processEvents()

    def test_empty_and_preset(self):
        s=self.s
        self.assertTrue(s.tabs.isEnabled())
        self.assertTrue(s.main_action.isEnabled())
        with patch.object(ui.QFileDialog,"getOpenFileName",return_value=("","")) as dialog:
            QTest.mouseClick(s.drop,Qt.LeftButton)
            s.main_action.click()
            for i in range(3):
                tab=s.tabs.tabBar()
                QTest.mouseClick(tab,Qt.LeftButton,pos=tab.tabRect(i).center())
                self.assertEqual(s.tabs.currentIndex(),i)
                self.assertTrue(s.empty_buttons[i].isVisible())
                s.empty_buttons[i].click()
            self.assertEqual(dialog.call_count,5)
        s.style.setCurrentIndex(2)
        s.ratio.items[1].click()
        s.quality.items[1].click()
        s.crop.click()
        s.extra.setText("暖色清晨")
        expected=s.preset()
        s.demo.click()
        self.assertFalse(s.drop.isEnabled())
        self.wait()
        self.assertEqual(expected,s.preset())
        on_disk=json.loads((s.folder/"project.json").read_text("utf8"))
        for k,v in expected.items():
            self.assertEqual(v,on_disk[k])
        self.assertEqual(s.list.count(),2)
        s.ratio.items[0].click()
        self.assertEqual(s.view.currentIndex(),1)
        self.assertLess(s.monitor.pixmap().width(),s.monitor.pixmap().height())
        self.load()
        self.assertEqual(s.extra.text(),"")
        self.assertEqual(s.quality.currentText(),"720P")
        self.assertFalse(s.crop.isChecked())

    def test_drag_and_config(self):
        s=self.s
        s.import_file(ROOT/"使用说明.txt")
        self.assertIn("无法导入",s.status.text())
        m=QMimeData()
        m.setUrls([QUrl.fromLocalFile(str(self.src))])
        args=(QPoint(10,10),Qt.CopyAction,m,Qt.LeftButton,Qt.NoModifier)
        s.dragEnterEvent(QDragEnterEvent(*args))
        self.assertTrue(s.drop.property("drag"))
        s.dropEvent(QDropEvent(*args))
        self.wait()
        self.assertFalse(s.drop.property("drag"))
        self.assertTrue(s.p)
        s.cfg=load_settings(dict(vision="cloud",image="cloud",video="ark"))
        s.refresh_ui()
        self.assertIn("配置",s.main_action.text())
        with patch.object(s,"settings") as settings:
            s.main_action.click()
            settings.assert_called_once()

    def test_layout(self):
        s=self.s
        print("Qt scale",s.devicePixelRatioF())
        for size in [(1254,756),(1024,580),(878,468),(820,440)]:
            s.resize(*size)
            self.q.processEvents()
            for w in [s.stop if s.stop.isVisible() else s.status,s.main_action,s.demo,s.drop]:
                y=w.mapTo(s,QPoint(0,w.height())).y()
                self.assertLessEqual(y,s.height())
            self.assertTrue(s.main_action.isVisible())
            self.assertEqual(s.scroll.horizontalScrollBar().maximum(),0)
        self.load()
        s.grab()
        self.assertLessEqual(s.monitor.pixmap().width(),s.monitor.width())
        s.resize(1260,760)
        self.q.processEvents()
        s.resize(820,440)
        self.q.processEvents()
        self.assertLessEqual(s.monitor.pixmap().height(),s.monitor.height())
        self.assertEqual(s.list.horizontalScrollBar().maximum(),0)

    def test_read_only_and_retry(self):
        self.load()
        s=self.s
        wait=Event()
        def block(r):
            r("测试中",35,"video")
            wait.wait(4)
            r("完成",94,"video")
        s.start(block,lambda x:None,"video")
        pump(lambda:s.bar.value()==35)
        self.assertTrue(s.stop.isVisible())
        self.assertTrue(s.tabs.isEnabled())
        self.assertTrue(s.settings_btn.isEnabled())
        self.assertTrue(s.note.isReadOnly())
        self.assertFalse(s.style.isEnabled())
        self.assertFalse(s.main_action.isEnabled())
        self.assertFalse(s.import_btn.isEnabled())
        self.assertEqual(s.subs.editTriggers(),QTableWidget.NoEditTriggers)
        self.assertIn("进行中",s.steps["video"].text())
        s.list.setCurrentRow(1)
        for i in [1,2,0]:
            s.tabs.setCurrentIndex(i)
            self.assertEqual(i,s.tabs.currentIndex())
        def inspect(dialog):
            self.assertFalse(dialog.apply_button.isEnabled())
            self.assertFalse(dialog.scroll.widget().isEnabled())
            return 0
        with patch.object(ui.Config,"exec",inspect):
            s.settings_btn.click()
        s.grab().save(str(ROOT/"work/busy03.png"))
        s.stop.click()
        wait.set()
        self.wait()
        self.assertIn("继续",s.main_action.text())
        self.assertTrue(s.extra.isEnabled())
        with patch.object(s,"ai") as ai:
            s.main_action.click()
            ai.assert_called_once_with("video",None,resume=True)
        def fail(report):
            raise ValueError("测试失败")
        s.start(fail,lambda x:None,"frames")
        self.wait()
        self.assertIn("重试",s.main_action.text())
        def offline(report):
            raise ConnectionError("测试连接异常")
        s.start(offline,lambda x:None,"analysis")
        self.wait()
        self.assertIn("连接",s.main_action.text())

    def test_all_and_redo(self):
        self.load()
        s=self.s
        events=[]
        s.bar.valueChanged.connect(events.append)
        frame=(s.folder/"0_1.jpg").read_bytes()
        blocked=Event()
        proceed=Event()
        def picture(*args):
            if blocked.is_set():
                proceed.wait(3)
            return frame
        with patch.object(ui.Engines,"describe",return_value=dict(action="转身",note="中景",assets=[dict(name="角色甲",kind="人物",desc="长发")])), \
                patch.object(ui.Engines,"picture",side_effect=picture), \
                patch.object(ui.Engines,"video",return_value=self.src.read_bytes()) as video:
            s.main_action.click()
            self.wait()
            self.assertIsNotNone(s.output)
            self.assertTrue(s.output[0].exists())
            self.assertEqual(events,sorted(events))
            self.assertEqual(events[-1],100)
            for b in s.steps.values():
                self.assertIn("已完成",b.text())
            self.assertIn("查看成片",s.main_action.text())
            with patch.object(os,"startfile") as start:
                s.main_action.click()
                start.assert_called_once_with(s.output[0])
            s.grab().save(str(ROOT/"work/completed03.png"))
            s.list.setCurrentRow(0)
            blocked.set()
            s.redo_btn.click()
            s.list.setCurrentRow(1)
            proceed.set()
            self.wait()
            self.assertEqual([x["revision"] for x in s.p["shots"]],[1,0])
            self.assertEqual(video.call_count,3)
            s.steps["export"].click()
            self.wait()
            self.assertTrue(s.output[0].exists())
            self.assertEqual(video.call_count,3)
            s.note.setPlainText("新指令")
            self.assertIsNone(s.output)
            self.assertIn("clip",s.p["shots"][0])
            self.assertNotIn("clip",s.p["shots"][1])
            s.import_file(self.src)
            self.wait()
            self.assertEqual(s.assets.count(),0)
            self.assertEqual(s.current,0)

if __name__=="__main__":
    unittest.main(verbosity=2)
