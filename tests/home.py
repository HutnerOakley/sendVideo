"""Public interactions of the four-step workspace. Use real media, no paid calls."""
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
import zipfile
import wave
from pathlib import Path
from threading import Event
from unittest.mock import patch
from xml.etree import ElementTree
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
import app as ui
from media import ROOT,scan,run,read_img
from remake import timeline,asset,variant,rebind,words,upgrade,load,chunks,inside
from production import Run
from delivery import deliver,OUTPUTS
from PySide6.QtCore import Qt,QPoint,QMimeData,QUrl
from PySide6.QtGui import QDragEnterEvent,QDropEvent
from PySide6.QtWidgets import QApplication,QMessageBox
from panels import Form

def pump(until,timeout=70):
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
        sys.excepthook=lambda *args:cls.errors.append(str(args[1]))

    @classmethod
    def tearDownClass(cls):
        sys.excepthook=cls.hook
        cls.temp.cleanup()

    def setUp(self):
        self.warnings=[]
        for p in [patch.object(ui,"ROOT",self.base),patch.object(QMessageBox,"warning",side_effect=lambda a,b,c:self.warnings.append(c)),
                  patch.object(QMessageBox,"information"),patch.object(QMessageBox,"question",return_value=QMessageBox.Yes)]:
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
        self.assertFalse(self.warnings)

    def wait(self):
        pump(lambda:self.s.worker is None)

    def load(self):
        d=self.base/self._testMethodName
        shutil.copytree(self.base/"sample",d)
        self.s.load(d,ui.deepcopy(self.project))
        self.q.processEvents()

    def test_preview_controls(self):
        self.load()
        s=self.s
        v=s.preview
        self.assertIs(s.deck.currentWidget(),v)
        self.assertEqual(s.import_btn.text(),"更换视频")
        self.assertTrue(v.screen_area.picture.width()>0)
        pump(lambda:v.media.hasVideo() and v.media.hasAudio(),8)
        self.assertEqual(v.seek.marks,[0,2000])
        self.assertEqual(v.strip.count(),2)
        self.assertIn("640 × 360",v.info.text())
        v.volume.setValue(31)
        self.assertAlmostEqual(v.audio.volume(),.31,places=2)
        v.mute.click()
        self.assertTrue(v.audio.isMuted())
        v.strip.itemClicked.emit(v.strip.item(1))
        pump(lambda:v.media.position()>=1950 and v.sink.videoFrame().startTime()>=1950000,5)
        self.assertEqual(v.strip.currentRow(),1)
        v.screen_area.clicked.emit()
        pump(lambda:v.media.position()>2140,5)
        v.play.click()
        self.assertFalse(v.media.isPlaying())
        v.seek.setSliderDown(True)
        v.seek.setSliderPosition(450)
        v.seek.setSliderDown(False)
        pump(lambda:v.media.position()<800,5)
        self.assertEqual(v.strip.currentRow(),0)
        from PySide6.QtTest import QTest
        v.expand.click()
        self.q.processEvents()
        self.assertTrue(v.full.isFullScreen())
        QTest.keyClick(v.full,Qt.Key_Escape)
        self.q.processEvents()
        self.assertIsNone(v.full)
        self.assertIs(v.box.parentWidget(),v)
        v.play.click()
        s.nav.setCurrentIndex(1)
        self.assertFalse(v.media.isPlaying())
        s.nav.setCurrentIndex(0)
        for size in [(1350,862),(1200,710),(1024,580),(820,440)]:
            s.resize(*size)
            self.q.processEvents()
            self.assertEqual(s.scroll.horizontalScrollBar().maximum(),0)
            self.assertTrue(s.main_action.isVisible())
            if size[1]>=710:
                self.assertEqual(s.scroll.verticalScrollBar().maximum(),0)
        folder=s.folder
        v.remove.click()
        self.assertFalse(s.p)
        self.assertTrue((folder/"project.json").exists())
        self.assertEqual(s.deck.currentWidget(),s.drop)
        self.assertTrue(v.media.source().isEmpty())
        s.open_folder(folder)
        self.assertEqual(s.deck.currentWidget(),v)
        self.assertEqual(v.strip.count(),2)

    def test_portrait_poster_and_proxy(self):
        s=self.s
        video=self.base/"片头黑屏 竖屏.mp4"
        run("-f","lavfi","-i","color=black:size=180x320:rate=30:duration=1","-f","lavfi","-i",
            "testsrc2=size=180x320:rate=30:duration=2","-filter_complex","[0:v][1:v]concat=n=2:v=1:a=0",
            "-c:v","libx264",video)
        s.import_file(video)
        self.assertIs(s.deck.currentWidget(),s.busy)
        self.assertFalse(s.import_btn.isEnabled())
        self.wait()
        v=s.preview
        frame=v.screen_area.picture
        self.assertGreater(frame.height(),frame.width())
        self.assertGreater(frame.scaled(1,1,Qt.IgnoreAspectRatio,Qt.SmoothTransformation).toImage().pixelColor(0,0).lightness(),10)
        self.assertIn("30.00 FPS",v.info.text())
        pump(lambda:v.media.hasVideo(),8)
        self.assertFalse(v.media.hasAudio())
        self.assertFalse(v.volume.isEnabled())
        v.play.click()
        pump(lambda:v.media.position()>80,6)
        v.play.click()
        s.p["original"]=str(self.base/"moved-away.mp4")
        s.load(s.folder,s.p)
        pump(lambda:v.media.hasVideo(),8)
        self.assertIn("无声代理",v.info.text())
        self.assertEqual(Path(v.media.source().toLocalFile()),s.folder/"source.mp4")

    def test_import_recovery(self):
        self.load()
        s=self.s
        old=s.folder
        video=self.base/"待替换.mp4"
        video.write_bytes(b"bad file")
        s.import_file(video)
        self.wait()
        self.assertIs(s.deck.currentWidget(),s.problem)
        self.assertEqual(old,s.folder)
        self.assertEqual(s.preview.folder,old)
        s.dismiss.click()
        self.assertIs(s.deck.currentWidget(),s.preview)
        self.assertEqual(s.preview.strip.count(),2)
        s.import_file(video)
        self.wait()
        shutil.copyfile(self.src,video)
        shutil.copyfile(self.src.with_suffix(".srt"),video.with_suffix(".srt"))
        s.retry_import.click()
        self.wait()
        self.assertNotEqual(old,s.folder)
        self.assertTrue((old/"project.json").is_file())
        self.assertEqual(s.preview.folder,s.folder)
        before=set((s.root/"projects").iterdir())
        wait=Event()
        def slow(file,folder,report,options):
            folder.mkdir()
            (folder/"source.mp4").write_bytes(b"partial")
            report("检测转场和动作变化",33)
            wait.wait(5)
            report("下一阶段",66)
        with patch("workbench.scan",side_effect=slow):
            s.import_file(self.src)
            pump(lambda:s.import_bar.value()==33)
            self.assertIn("分镜",s.phases.text())
            s.stop.click()
            wait.set()
            self.wait()
        self.assertEqual(before,set((s.root/"projects").iterdir()))
        self.assertIs(s.deck.currentWidget(),s.preview)
        self.assertIn("取消",s.status.text())

    def test_requirements(self):
        s=self.s
        for mode,name in zip(["仅换画风","角色翻拍","全面翻拍","自由翻拍"],["补充画风","人物改编","全片改编","自定义翻拍"]):
            s.mode.setCurrentText(mode)
            self.assertIn(name,s.requirement.text())
            with patch.object(ui.QInputDialog,"getItem",return_value=(s.extra.placeholderText(),True)):
                s.example_btn.click()
            self.assertTrue(s.optimize.isEnabled())
            s.reset_guide.click()
            self.assertFalse(s.optimize.isEnabled())
        s.set_requirement("衣服改成蓝色")
        with patch.object(ui.Engines,"chat",return_value='{"suggestion":"浅蓝色外套"}') as call, \
             patch.object(ui.QInputDialog,"getMultiLineText",return_value=("浅蓝色外套",False)):
            s.optimize.click()
            self.wait()
            self.assertEqual(s.extra.text(),"衣服改成蓝色")
            self.assertEqual(call.call_args.args[0],[])
        self.load()
        self.assertIn("全片改编",s.requirement.text())
        s.set_requirement("天气晴朗")
        with patch.object(ui.Engines,"chat",return_value='{"suggestion":"晴天，柔和暖光"}') as call, \
             patch.object(ui.QInputDialog,"getMultiLineText",return_value=("晴天，柔和暖光",True)):
            s.optimize.click()
            self.wait()
            self.assertEqual(s.p["extra"],"晴天，柔和暖光")
            self.assertEqual(len(s.p["ledger"]),1)
            self.assertIn("天气晴朗",call.call_args.args[1])
            self.assertNotIn(str(s.folder),call.call_args.args[1])
        s.p["shots"][0]["frame"]="0_1.jpg"
        with patch.object(QMessageBox,"question",return_value=QMessageBox.No):
            s.reset_guide.click()
        self.assertEqual(s.extra.text(),"晴天，柔和暖光")
        self.assertEqual(s.p["shots"][0]["frame"],"0_1.jpg")
        for shot in s.p["shots"]:
            shot["analyzed"]=True
        s.refresh()
        self.assertEqual(s.step_btn.text(),"继续分镜")
        s.step_btn.click()
        self.assertEqual(s.pages.currentIndex(),2)


    def test_flow_navigation(self):
        s=self.s
        with patch.object(s,"execute") as execute:
            for i in (1,2,3):
                b=s.nav.items[i]
                self.assertIn("导入",b.toolTip())
                b.click()
                self.assertTrue(s.guide.isVisible())
                self.assertEqual(s.pages.currentIndex(),0)
                self.assertTrue(s.nav.items[0].isChecked())
            with patch.object(s,"choose") as choose:
                s.guide.primary.click()
                choose.assert_called_once()
            with patch.object(s,"open_project") as opened:
                s.guide.secondary.click()
                opened.assert_called_once()
            s.guide.close_btn.click()
            self.assertFalse(s.guide.isVisible())
            self.load()
            s.cfg=ui.load_settings(dict(vision="cloud",image="cloud",video="ark"))
            s.nav.items[1].click()
            self.assertEqual(s.empty_action.text(),"配置 AI 引擎")
            s.nav.items[2].click()
            self.assertIn("2 镜",s.guide.message.text())
            with patch.object(s,"settings") as settings:
                s.guide.primary.click()
                settings.assert_called_once()
            s.nav.items[3].click()
            self.assertIn("0/2",s.guide.message.text())
            s.guide.secondary.click()
            self.assertFalse(s.delivery_panel.isHidden())
            s.guide.primary.click()
            self.assertEqual(s.pages.currentIndex(),2)
            execute.assert_not_called()

    def test_flow_checks_and_drafts(self):
        from PySide6.QtCore import QTimer
        s,p,book=self.art_project()
        s.drafts["r"]={}
        s.nav.items[2].click()
        self.assertEqual(s.pages.currentIndex(),1)
        self.assertTrue(s.nav.items[1].isChecked())
        self.assertIn("保存",s.guide.message.text())
        s.drafts.clear()
        labels=[]
        def dismiss():
            dialog=QApplication.activeModalWidget()
            labels.extend(b.text() for b in dialog.buttons())
            dialog.reject()
        QTimer.singleShot(0,dismiss)
        self.assertFalse(s.allow_board())
        self.assertIn("返回确认素材",labels)
        s.nav.items[2].click()
        QTimer.singleShot(0,dismiss)
        s.to_delivery()
        self.assertEqual(s.pages.currentIndex(),2)
        self.assertIn("返回分镜制作",labels)
        self.assertNotIn("Yes",labels)
        self.assertNotIn("No",labels)

    def test_flow_state(self):
        s,p,book=self.art_project()
        s.nav.items[2].click()
        self.assertEqual(s.pages.currentIndex(),2)
        self.assertIn("0/2",s.nav.items[2].accessibleName())
        p["shots"][0]["failure"]="视频"
        s.refresh()
        self.assertIn("失败",s.nav.items[2].accessibleName())
        p["shots"][0].pop("failure")
        p["shots"][0]["history"]=[dict(clip="old.mp4")]
        s.refresh()
        self.assertIn("更新",s.nav.items[2].accessibleName())
        s.open_folder(s.folder)
        self.assertEqual(s.pages.currentIndex(),2)
        s.nav.items[0].click()
        s.mode.setCurrentIndex(0)
        self.assertIn("沿用",s.nav.items[1].accessibleName())
        self.assertEqual(s.next_index,2)
        gate=Event()
        try:
            s.start(lambda report:(report("视频",40),gate.wait(5)),lambda result:None,"生成视频")
            pump(lambda:s.bar.value()==40)
            s.nav.items[3].click()
            self.assertEqual(s.pages.currentIndex(),0)
            self.assertIn("40%",s.nav.items[2].accessibleName())
            self.assertIn("切换",s.guide.message.text())
        finally:
            gate.set()
            self.wait()
        self.assertFalse(s.guide.isVisible())

    def test_empty_and_preset(self):
        s=self.s
        self.assertEqual(s.pages.count(),4)
        self.assertFalse(hasattr(s,"subs"))
        with patch.object(ui.QFileDialog,"getOpenFileName",return_value=("","")) as dialog:
            s.drop.click()
            s.main_action.click()
            s.trial.click()
            self.assertEqual(dialog.call_count,3)
        s.style.setCurrentRow(2)
        s.ratio.setCurrentIndex(2)
        s.quality.setCurrentIndex(1)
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
        s.ratio.setCurrentIndex(1)
        s.nav.setCurrentIndex(2)
        s.view.setCurrentIndex(4)
        self.q.processEvents()
        self.assertLess(s.monitor.pixmap().width(),s.monitor.pixmap().height())
        self.load()
        self.assertEqual(s.extra.text(),"")
        self.assertEqual(s.quality.currentText(),"720P")
        self.assertFalse(s.crop.isChecked())

    def test_drag_and_config(self):
        s=self.s
        s.import_file(ROOT/"test.ps1")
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
        s.cfg=ui.load_settings(dict(vision="cloud",image="cloud",video="ark"))
        with patch.object(s,"settings") as settings:
            s.main_action.click()
            settings.assert_called_once()
        self.assertIn("密钥",self.warnings.pop())

    def test_layout(self):
        s=self.s
        for size in [(1254,756),(1024,580),(878,468),(820,440)]:
            s.resize(*size)
            self.q.processEvents()
            self.assertLessEqual(s.main_action.mapTo(s,QPoint(0,s.main_action.height())).y(),s.height())
            self.assertTrue(s.main_action.isVisible())
            self.assertTrue(s.drop.isVisible())
            self.assertEqual(s.scroll.horizontalScrollBar().maximum(),0)
        self.load()
        for i in range(4):
            s.nav.items[i].click()
            self.q.processEvents()
            self.assertEqual(s.pages.currentIndex(),i)
            s.grab().save(str(ROOT/f"work/page06{i}.png"))
        s.nav.setCurrentIndex(2)
        self.q.processEvents()
        self.assertLessEqual(s.monitor.pixmap().height(),s.monitor.height())

    def test_read_only_and_retry(self):
        self.load()
        s=self.s
        wait=Event()
        def block(r):
            r("测试中",35)
            wait.wait(4)
            r("完成",94)
        s.start(block,lambda x:None,"视频")
        pump(lambda:s.bar.value()==35)
        self.assertTrue(s.stop.isVisible())
        self.assertTrue(s.settings_btn.isEnabled())
        self.assertFalse(s.pages.isEnabled())
        self.assertFalse(s.import_btn.isEnabled())
        def inspect(dialog):
            self.assertFalse(dialog.apply_button.isEnabled())
            self.assertFalse(dialog.scroll.widget().isEnabled())
            return 0
        with patch.object(ui.Config,"exec",inspect):
            s.settings_btn.click()
        s.stop.click()
        wait.set()
        self.wait()
        self.assertIn("暂停",s.status.text())
        self.assertTrue(s.extra.isEnabled())
        with patch.object(ui.Engines,"describe",side_effect=ConnectionError("测试连接异常")):
            s.execute("analyze")
            self.wait()
        self.assertIn("连接",self.warnings.pop())
        self.assertTrue(s.resume.isVisible())
        with patch.object(s,"execute") as ai:
            s.resume.click()
            ai.assert_called_once()

    def chat(self,images,text):
        if "relations" in text:
            return '{"relations":"故交","summary":"归舟","script":"河岸相遇"}'
        if "motion_only" in text:
            return '{"asset":"","change":"缓慢拉远","shots":[1],"motion_only":true}'
        return '{"still":"近景，风吹过河岸","video":"向前推进"}'

    def test_all_and_redo(self):
        self.load()
        s=self.s
        events=[]
        s.bar.valueChanged.connect(events.append)
        frame=(s.folder/"0_1.jpg").read_bytes()
        with patch.object(ui.Engines,"describe",return_value=dict(action="转身",note="中景",assets=[
                 dict(name="旅人",kind="人物",desc="长发"),dict(name="小镇",kind="场景",desc="水乡"),dict(name="纸伞",kind="道具",desc="油纸")])), \
             patch.object(ui.Engines,"chat",side_effect=self.chat),patch.object(ui.Engines,"picture",return_value=frame) as picture, \
             patch.object(ui.Engines,"video",return_value=self.src.read_bytes()) as video:
            s.main_action.click()
            self.wait()
            self.assertFalse(self.warnings)
            self.assertEqual(len(s.p["assets"]),3)
            self.assertTrue(s.output.exists())
            self.assertIn("已合成",s.nav.items[3].accessibleName())
            self.assertEqual(events,sorted(events))
            self.assertEqual(events[-1],100)
            self.assertEqual(picture.call_count,6)
            with patch.object(os,"startfile") as start:
                s.play_output()
                start.assert_called_once()
            for i in [1,2,3]:
                s.nav.setCurrentIndex(i)
                self.q.processEvents()
                s.grab().save(str(ROOT/f"work/full06{i}.png"))
            s.nav.setCurrentIndex(2)
            s.list.setCurrentRow(0)
            s.redo_btn.click()
            self.wait()
            self.assertEqual([x["revision"] for x in s.p["shots"]],[1,0])
            self.assertEqual(video.call_count,3)
            self.assertEqual(picture.call_count,6)
            s.package()
            self.wait()
            self.assertFalse(self.warnings)
            dest=s.output
            self.assertEqual(len(list(dest.rglob("*.mp4"))),4)
            self.assertFalse(list(dest.rglob("*.srt")))
            with wave.open(str(dest/"03_原始音频/时间线音频.wav")) as reader:
                self.assertEqual(reader.getnframes(),192000)
            with zipfile.ZipFile(dest/"08_剧本资料/分镜清单.xlsx") as z:
                self.assertEqual(len([x for x in z.namelist() if x.endswith(".jpeg")]),2)
                for name in z.namelist():
                    if name.endswith(".jpeg"):
                        self.assertTrue(z.read(name).startswith(b"\xff\xd8"))
                    else:
                        ElementTree.fromstring(z.read(name))
            for path in dest.rglob("*.mp4"):
                with self.assertRaises(RuntimeError):
                    run("-i",path,"-map","0:s:0","-f","null","-")
                if path.stem!="带原声":
                    with self.assertRaises(RuntimeError):
                        run("-i",path,"-map","0:a:0","-f","null","-")
            s.nav.setCurrentIndex(2)
            s.list.setCurrentRow(1)
            s.note.setPlainText("新指令")
            self.assertIsNone(s.output)
            self.assertIn("clip",s.p["shots"][0])
            self.assertNotIn("clip",s.p["shots"][1])
            s.import_file(self.src)
            self.wait()
            self.assertEqual(s.assets.count(),0)
            self.assertEqual(s.current,0)


    def art_project(self):
        self.load()
        s=self.s
        p=s.p
        p["assets"]={"r":asset("人物","旅人","长发，身穿青色外套",0),
                     "t":asset("场景","小镇","河边",0),"o":asset("道具","纸伞","油纸伞",1)}
        for x in p["shots"]:
            x.update(assets=["r","t","o"],analyzed=True,emotion="愤怒")
        s.nav.setCurrentIndex(1)
        s.refresh()
        self.q.processEvents()
        return s,p,p["assets"]

    def test_art_step_to_export(self):
        self.load()
        s=self.s
        frame=(s.folder/"0_1.jpg").read_bytes()
        data=dict(action="撑伞",assets=[
            dict(name="小青",kind="人物",desc="黑发",details={"服装":"青色长裙"}),
            dict(name="庭院",kind="场景",desc="门前有松树",details={"天气":"晴朗"}),
            dict(name="雨伞",kind="道具",desc="破旧",owner="小青")])
        with patch.object(ui.Engines,"describe",return_value=data),patch.object(ui.Engines,"chat",side_effect=self.chat), \
             patch.object(ui.Engines,"picture",return_value=frame) as picture,patch.object(ui.Engines,"video",return_value=self.src.read_bytes()):
            s.step_btn.click()
            self.wait()
            self.assertEqual(s.pages.currentIndex(),1)
            self.assertEqual(picture.call_count,0)
            self.assertIn("青色长裙",s.fields["prompt"].toPlainText())
            self.assertEqual(s.assets.count(),1)
            with patch.object(Form,"exec",return_value=1):
                s.batch_art()
                self.wait()
            self.assertEqual(picture.call_count,4)
            self.assertTrue(all(a["file"] and not a["confirmed"] for a in s.p["assets"].values()))
            s.approve()
            self.assertTrue(all(a["confirmed"] for a in s.p["assets"].values()))
            s.kind.setCurrentIndex(2)
            with patch.object(Form,"exec",return_value=1):
                s.assign_shots()
            s.nav.setCurrentIndex(2)
            s.execute("frames")
            self.wait()
            self.assertEqual(picture.call_count,6)
            s.execute("video")
            self.wait()
            self.assertTrue(all(t["clip"] for t in s.p["shots"]))
            s.package()
            self.wait()
            self.assertTrue((s.output/"01_完整成片/带原声.mp4").is_file())

    def test_art_upload_split_and_merge(self):
        s,p,book=self.art_project()
        with patch.object(ui.QFileDialog,"getOpenFileName",return_value=(str(s.folder/"0_1.jpg"),"")):
            s.upload_art.click()
            self.assertTrue(book["r"]["locked"])
            s.lock_art.click()
            s.tabs.setCurrentIndex(1)
            s.upload_art.click()
            self.assertTrue(book["r"]["face"])
            s.lock_art.click()
        with patch.object(ui.QInputDialog,"getText",return_value=("客人",True)),patch.object(s,"pick_shots",return_value=[1]):
            s.manage_asset("拆分")
        created=s.asset_key()
        self.assertNotEqual(book["r"]["identity"],book[created]["identity"])
        self.assertIn(created,p["shots"][1]["assets"])
        with patch("panels.pick",return_value="r"):
            s.manage_asset("合并")
        self.assertNotIn(created,book)
        self.assertIn("r",p["shots"][1]["assets"])
        self.assertEqual(s.assets.count(),1)
        s.manage_asset("收藏")
        s.favorite.setChecked(True)
        self.assertEqual(s.assets.count(),1)
        s.search.setText("不存在")
        self.assertEqual(s.assets.count(),0)
        s.search.clear()
        self.assertEqual(s.assets.count(),1)
        self.assertTrue(s.right.isVisible())



    def test_art_desk_edits(self):
        from asset_tools import assign,checks,version_advice,suggestions
        s,p,book=self.art_project()
        self.assertEqual(s.assets.count(),1)
        self.assertIn("愤怒",suggestions(p,"r"))
        self.assertIn("三视图",s.sections)
        s.fields["d1"].setText("白色外套")
        self.assertIn("白色外套",s.fields["prompt"].toPlainText())
        s.kind.setCurrentIndex(1)
        self.assertIn("场景主图",s.sections)
        s.fields["d1"].setText("雨天")
        s.save_art.click()
        self.assertEqual(book["t"]["details"]["天气"],"雨天")
        s.kind.setCurrentIndex(0)
        self.assertEqual(s.fields["d1"].text(),"白色外套")
        s.save_art.click()
        self.assertFalse(s.drafts)
        self.assertEqual(book["r"]["details"]["服装"],"白色外套")
        s.fields["replace"].setPlainText("白衣改成黑衣")
        s.scope.setCurrentIndex(1)
        s.fields["version"].setText("夜行衣")
        with patch.object(s,"pick_shots",return_value=[1]):
            s.save_art.click()
        new=s.asset_key()
        self.assertNotEqual("r",new)
        self.assertEqual(len(book),4)
        self.assertEqual(s.version.count(),2)
        self.assertEqual(s.assets.count(),1)
        self.assertIn(new,p["shots"][1]["assets"])
        self.assertNotIn(new,p["shots"][0]["assets"])
        p["shots"][0]["action"]="穿夜行衣"
        self.assertIn((0,"r",new),version_advice(p))
        assign(p,"o",[1],"旅人 · 左手握伞")
        self.assertIn("左手握伞",words(p,p["shots"][1],{})[1])
        s.kind.setCurrentIndex(2)
        self.assertEqual(s.field_names["d1"].text(),"材质")
        self.assertEqual(s.shots_bar.count(),2)
        s.check_all.click()
        self.assertEqual(s.group_art(),["o"])
        s.tabs.setCurrentIndex(s.sections.index("原片参考"))
        self.assertEqual(s.photos.count(),6)
        s.photos.setCurrentRow(2)
        path=s.photo_path
        s.photo_action.click()
        self.assertEqual(book["o"]["ref"],path)
        self.assertFalse(checks(s.folder,p)[0])
        s.open_folder(s.folder)
        self.assertIn("左手握伞",words(s.p,s.p["shots"][1],{})[0])
        self.assertEqual(s.version.count(),2)

    def test_art_candidates_and_resume(self):
        from asset_tools import tasks,checks
        s,p,book=self.art_project()
        frame=(s.folder/"0_1.jpg").read_bytes()
        with patch.object(ui.Engines,"picture",side_effect=[frame,RuntimeError("离线")]):
            s.count_art.setCurrentIndex(1)
            s.draw_btn.click()
            self.wait()
        self.assertIn("离线",self.warnings.pop())
        self.assertEqual(len(p["art_queue"]),3)
        self.assertEqual(len(book["r"]["candidates"]),1)
        s.open_folder(s.folder)
        p=s.p
        a=p["assets"]["r"]
        with patch.object(ui.Engines,"picture",return_value=frame) as picture:
            s.resume_art.click()
            self.wait()
            self.assertEqual(picture.call_count,3)
            self.assertEqual(len(a["candidates"]),2)
            self.assertFalse(p["art_queue"])
            self.assertFalse(a["file"])
            self.assertEqual(s.photos.count(),2)
            s.photos.setCurrentRow(1)
            chosen=s.photo_path
            s.photo_action.click()
            a=p["assets"]["r"]
            self.assertTrue(a["confirmed"] and a["face"])
            self.assertEqual(a["file"],chosen)
            s.lock_art.click()
            self.assertFalse(tasks(p,["r"],skip=False))
            s.lock_art.click()
            s.schedule(tasks(p,["r"],main=False,face=False,views=["愤怒","侧面全身"]))
            self.wait()
            self.assertEqual(len(a["views"]),2)
            s.tabs.setCurrentIndex(s.sections.index("表情"))
            self.assertEqual(s.photos.count(),1)
            s.count_art.setCurrentIndex(0)
            s.generate_one()
            self.wait()
            self.assertEqual(a["file"],chosen)
            s.photos.setCurrentRow(s.photos.count()-1)
            s.photo_action.click()
            self.assertNotEqual(p["assets"]["r"]["file"],chosen)
            s.tabs.setCurrentIndex(s.sections.index("历史"))
            s.photos.setCurrentRow(s.photos.count()-1)
            s.photo_action.click()
            self.assertEqual(p["assets"]["r"]["file"],chosen)
            self.assertEqual(len(p["assets"]["r"]["views"]),2)
        s.library("r")
        with patch.object(Form,"exec",return_value=1):
            s.personal()
        imported=p["assets"][s.asset_key()]
        self.assertTrue(imported["locked"] and imported["face"])
        dest=s.folder/"exports"
        dest.mkdir()
        with patch.object(ui.QFileDialog,"getExistingDirectory",return_value=str(dest)),patch.object(os,"startfile"):
            s.export_art()
        self.assertEqual(len(list(dest.rglob("设定.json"))),4)
        self.assertGreaterEqual(len(list(dest.rglob("*.png"))),6)
        imported["file"]="missing.png"
        self.assertTrue(checks(s.folder,p)[0])

    def test_art_review_and_modes(self):
        from asset_tools import review,tasks
        s,p,book=self.art_project()
        for mode,n in [("仅换画风",0),("角色翻拍",2),("全面翻拍",4)]:
            s.mode.setCurrentText(mode)
            self.assertEqual(len(tasks(p,book)),n)
        s.mode.setCurrentText("自由翻拍")
        s.kinds["人物"].setChecked(False)
        self.assertEqual(len(tasks(p,book)),2)
        s.mode.setCurrentText("全面翻拍")
        with patch.object(ui.Engines,"chat",return_value='{"suggestion":"青衣侠客"}'), \
             patch.object(ui.QInputDialog,"getMultiLineText",return_value=("青衣侠客",True)):
            s.optimize_art()
            self.wait()
            self.assertEqual(s.fields["replace"].toPlainText(),"青衣侠客")
            s.save_art.click()
        book["new"]=variant(book["r"],"受伤")
        p["shots"][1]["locked"]=True
        answer=dict(issues=["服装变化"],changes=[dict(old="r",new="new"),dict(old="r",new="t")])
        with patch.object(ui.Engines,"describe",return_value=answer):
            report,plans=review(Run(s.folder,p,s.cfg,s.keys,s.opts,lambda *a:None),[0,1])
        self.assertEqual(len(report),2)
        self.assertEqual(plans,[(0,"r","new")])
        s.refresh()
        with patch.object(Form,"exec",return_value=0):
            s.batch_art()
            s.assign_shots()
            s.check_art()
        with patch("asset_ui.check_step",return_value=False) as ask:
            self.assertFalse(s.allow_board())
            ask.assert_called_once()
            self.assertEqual(s.pages.currentIndex(),1)
            s.nav.items[2].click()
            self.assertEqual(s.pages.currentIndex(),2)
            ask.assert_called_once()
            s.nav.items[1].click()
        for w,h in [(1350,865),(1050,635),(820,470)]:
            s.resize(w,h)
            self.q.processEvents()
            s.grab().save(str(ROOT/f"work/art{w}.png"))
            self.assertTrue(s.draw_btn.isVisible())
            self.assertLessEqual(s.draw_btn.mapTo(s,QPoint(0,s.draw_btn.height())).y(),s.height())



    def test_templates_variants_and_qa(self):
        self.load()
        s=self.s
        p=s.p
        s.nav.setCurrentIndex(1)
        p["assets"]["r"]=asset("人物","旅人","青衣",0)
        for x in p["shots"]:
            x.update(assets=["r"],analyzed=True)
        s.refresh()
        with patch.object(Form,"exec",return_value=1):
            s.templates()
            s.edit_asset()
            s.advanced()
            s.pricing()
            s.costs()
        self.assertTrue(s.options_file.is_file())
        p["shots"][1]["locked"]=True
        v=variant(p["assets"]["r"],"雨衣")
        s.apply_asset("r",v,0)
        self.assertNotEqual(p["shots"][0]["assets"],p["shots"][1]["assets"])
        frame=(s.folder/"0_1.jpg").read_bytes()
        s.quality.setCurrentIndex(1)
        with patch.object(ui.Engines,"describe",return_value={"issues":[]}),patch.object(ui.Engines,"chat",side_effect=self.chat), \
             patch.object(ui.Engines,"picture",return_value=frame),patch.object(ui.Engines,"video",return_value=self.src.read_bytes()):
            s.preview_trial([0])
            self.wait()
            self.assertTrue((s.output/"01_完整成片/带原声.mp4").is_file())
            self.assertEqual(load(s.folder)["quality"],"1080P")
            s.execute("video",[0])
            self.wait()
            self.assertIsNotNone(p["shots"][0].get("clip"))
            s.execute("audit",[0])
            self.wait()
            self.assertTrue(p["shots"][0].get("qc"))
            s.execute("plan",[0],request="第一镜改为拉远")
            self.wait()
            self.assertIn("拉远",p["shots"][0]["video"])

    def test_migrate_and_edit(self):
        self.load()
        s=self.s
        p=s.p
        self.assertTrue((s.folder/"project-v05.json").exists())
        p["assets"]["r"]=asset("人物","旅人","青衣",0)
        p["assets"]["v"]=variant(p["assets"]["r"],"白衣")
        for x in p["shots"]:
            x["assets"]=["r"]
        rebind(p,"r","v",[1])
        self.assertEqual(p["shots"][0]["assets"],["r"])
        self.assertEqual(p["shots"][1]["assets"],["v"])
        s.refresh()
        with patch.object(Form,"exec",return_value=0):
            for fn in (s.advanced,s.links,s.edit_asset,s.templates,s.script_editor,s.costs,s.mask_editor,s.queue):
                fn()
        timeline(p,0,"拆分")
        self.assertEqual(len(p["shots"]),3)
        timeline(p,0,"合并")
        self.assertEqual(p["shots"][0]["length"],48)
        p["shots"][0]["length"]=60
        p["shots"].reverse()
        dest=deliver(s.folder,p,s.folder/"重排",["full","audio"],lambda *a:None,True)
        with wave.open(str(dest/"03_原始音频/时间线音频.wav")) as reader:
            self.assertEqual(reader.getnframes(),108*2000)
        s.save()
        self.assertEqual(load(s.folder)["shots"][0]["assets"],["v"])
        with self.assertRaises(ValueError):
            inside(s.folder,"../outside.mp4")

    def test_board_scope_and_overview(self):
        from PySide6.QtWidgets import QDialog,QListWidget
        s,p,book=self.art_project()
        s.nav.setCurrentIndex(2)
        self.assertEqual(s.group(),[0])
        s.list.item(1).setCheckState(Qt.Checked)
        self.assertEqual(s.group(),[1])
        s.list.setCurrentRow(0)
        self.assertEqual(s.group(),[1])
        with patch.object(s,"execute") as run:
            s.batch_shots("frames")
            run.assert_called_once_with("frames",[1])
            s.batch_shots("video")
            self.assertEqual(run.call_count,1)
        s.range_box.setCurrentIndex(2)
        s.find_shot.setText("纸伞")
        self.assertEqual(s.group(),[0,1])
        s.find_shot.setText("02")
        self.assertEqual(s.group(),[1])
        s.mark_visible(False)
        s.mark_visible(True)
        self.assertEqual(s.group(),[1])
        def review(dialog):
            dialog.setAttribute(Qt.WA_DontShowOnScreen)
            dialog.show()
            self.q.processEvents()
            grid=dialog.findChild(QListWidget)
            self.assertEqual(grid.count(),2)
            dialog.grab().save(str(ROOT/"work/overview09.png"))
            grid.itemDoubleClicked.emit(grid.item(1))
            return 1
        with patch.object(QDialog,"exec",review):
            s.all_shots.click()
        self.assertEqual(s.current,1)
        s.film_button.click()
        self.assertEqual(s.film.count(),2)
        s.film.itemClicked.emit(s.film.item(0))
        self.assertEqual(s.current,0)
        with patch.object(Form,"exec",return_value=0):
            for fn in [s.links,s.parts,s.stage_positions,s.continuity,s.request_preview,s.history_dialog]:
                fn()
            for j in range(3):
                s.local_asset(s.linked.item(j))
        with patch.object(Form,"exec",return_value=1):
            s.stage_positions()
        self.assertIn("距左",s.editors["still"].toPlainText())
        self.assertNotIn("positions",p["shots"][1])
        s.seek_to(14)
        self.assertEqual(s.source_index(),14)
        s.capture_reference()
        self.assertTrue((s.folder/s.shot()["reference"]).is_file())
        s.step(1)
        self.assertEqual(s.position_frame,1)
        s.play.click()
        pump(lambda:s.position_frame>1)
        s.play.click()
        self.assertFalse(s.timer.isActive())
        for w,h in [(1350,866),(1120,690),(970,610),(820,470)]:
            s.resize(w,h)
            self.q.processEvents()
            s.grab().save(str(ROOT/f"work/board09_{w}.png"))
            self.assertTrue(s.range_box.isVisible())
            self.assertFalse(s.side_shots.isHidden() and s.open_side.isHidden())
            self.assertLessEqual(s.range_box.mapTo(s,QPoint(0,s.range_box.height())).y(),s.height())

    def test_board_versions_and_locks(self):
        self.load()
        s=self.s
        s.nav.setCurrentIndex(2)
        x=s.shot()
        x.update(analyzed=True)
        s.opts.update(polish=False)
        s.variants.setCurrentIndex(1)
        frame=(s.folder/"0_1.jpg").read_bytes()
        with patch.object(ui.Engines,"picture",return_value=frame) as pic, \
             patch.object(ui.Engines,"video",return_value=self.src.read_bytes()) as vid:
            s.draw_frame.click()
            self.wait()
            self.assertEqual(pic.call_count,2)
            self.assertEqual(len(x["history"]),1)
            self.assertFalse(s.redo_btn.isEnabled())
            s.accept_frame.click()
            self.assertTrue(s.redo_btn.isEnabled())
            s.redo_btn.click()
            self.wait()
            self.assertEqual(vid.call_count,2)
            self.assertEqual(pic.call_count,2)
            self.assertNotEqual(x["clip"],x["history"][-1]["clip"])
        s.accept_clip.click()
        s.view.setCurrentIndex(2)
        for mode in range(4):
            s.shot_compare.setCurrentIndex(mode)
            s.seek_to(7)
            self.assertFalse(s.monitor.pixmap().isNull())
        saved=x["clip"]
        frame=x["frame"]
        s.text_tabs.setCurrentIndex(2)
        s.editors["video"].setPlainText("向左转身")
        self.assertNotIn("clip",x)
        self.assertEqual(x["frame"],frame)
        self.assertTrue(x["approved_frame"])
        s.restore_version(x["history"][-1])
        self.assertEqual(x["clip"],saved)
        self.assertTrue(x["approved_clip"])
        s.text_tabs.setCurrentIndex(1)
        s.pin_text()
        self.assertTrue(s.editors["still"].isReadOnly())
        text=x["still"]
        s.toggle_frame_lock()
        s.note.setPlainText("调整画面")
        self.assertEqual(x["frame"],frame)
        self.assertEqual(x["still"],text)
        self.assertNotIn("clip",x)
        s.toggle_frame_lock()
        s.note.setPlainText("再调整")
        self.assertNotIn("frame",x)
        self.assertEqual(x["still"],text)
        s.save()
        self.assertEqual(load(s.folder)["shots"][0]["pins"],["still"])

    def test_board_segments_and_continuity(self):
        self.load()
        s=self.s
        s.nav.setCurrentIndex(2)
        x,y=s.p["shots"]
        x.update(analyzed=True,frame="0_1.jpg",approved_frame=True,still="近景",video="向前",length=121)
        y.update(analyzed=True,continuity=2,still="远景",video="向后")
        s.opts.update(polish=False,seconds=2)
        s.refresh()
        with patch.object(ui.Engines,"video",return_value=self.src.read_bytes()) as video:
            s.batch_shots("video")
            self.wait()
            self.assertEqual(video.call_count,3)
            first=x["parts"][0]
            s.apply_parts({"1":"向右走"},1)
            self.wait()
            self.assertEqual(video.call_count,5)
            self.assertEqual(x["parts"][0],first)
            self.assertIn("向右走",video.call_args_list[3].args[0])
            s.execute("frames",[1])
            self.wait()
            self.assertEqual(y["linked_clip"],x["clip"])
            self.assertTrue((s.folder/y["frame"]).is_file())
            s.editors["video"].setPlainText("缓慢前移")
            self.assertNotIn("frame",y)
            self.assertEqual(y["history"][-1]["linked_clip"],x["history"][-1]["clip"])

    def test_board_retry_preserves_history(self):
        self.load()
        s=self.s
        s.nav.setCurrentIndex(2)
        x=s.shot()
        x.update(analyzed=True,frame="0_1.jpg",approved_frame=True,still="旧画面",video="运镜")
        s.refresh()
        with patch.object(ui.Engines,"picture",side_effect=[RuntimeError("测试失败"),(s.folder/"0_1.jpg").read_bytes()]):
            s.draw_frame.click()
            self.wait()
            self.assertIn("测试失败",self.warnings.pop())
            self.assertEqual(x["failure"],"首帧")
            self.assertEqual(x["history"][-1]["frame"],"0_1.jpg")
            s.retry_failed()
            self.wait()
            self.assertTrue(x.get("frame"))
            self.assertNotIn("failure",x)


    def test_board_export_busy_directory(self):
        self.load()
        s=self.s
        dest=s.folder/"导出测试"
        rename=Path.rename
        calls=[]
        def busy(path,target):
            calls.append(path)
            if len(calls)==1:
                raise PermissionError(13,"文件暂时被占用",str(path),5)
            return rename(path,target)
        with patch.object(Path,"rename",busy):
            deliver(s.folder,s.p,dest,["script"],lambda *args:None)
            self.assertEqual(len(calls),2)
            self.assertTrue((dest/"08_剧本资料/分镜清单.xlsx").exists())
            with self.assertRaisesRegex(ValueError,"已经存在"):
                deliver(s.folder,s.p,dest,["script"],lambda *args:None)
            self.assertEqual(len(calls),2)

    def ready_delivery(self):
        self.load()
        s=self.s
        s.auto_cut.setChecked(False)
        s.player.audio.setMuted(True)
        for shot in s.p["shots"]:
            shot.update(clip="source.mp4",frame=f"{shot['source']}_1.jpg",approved_clip=True,analyzed=True)
        s.save()
        s.nav.setCurrentIndex(3)
        self.q.processEvents()
        return s

    def test_delivery_review_history(self):
        s=self.ready_delivery()
        s.quick_btn.click()
        self.wait()
        v=s.player
        pump(lambda:v.media.hasAudio() and v.sink.videoFrame().isValid(),10)
        self.assertTrue(v.timeline.wave)
        v.play.click()
        pump(lambda:v.media.position()>150,5)
        v.play.click()
        v.skip(1)
        self.assertEqual(v.timeline.position,2000)
        v.step(1)
        self.assertEqual(v.timeline.position,2042)
        s.review_tabs.setCurrentIndex(1)
        self.assertFalse(v.screen.second.isNull())
        v.compare_mode.setCurrentIndex(1)
        v.wipe.setValue(24)
        self.assertEqual(v.screen.divider,24)
        v.edit_index(1)
        self.assertEqual((s.pages.currentIndex(),s.current),(2,1))
        s.nav.setCurrentIndex(3)
        pump(lambda:v.media.hasVideo() and v.media.position()>=1900,8)
        s.review_tabs.setCurrentIndex(2)
        s.inspect_local()
        self.wait()
        self.assertEqual(s.scan_id,s.delivery_id)
        cache=s.folder/"delivery_cache"
        dates={f:f.stat().st_mtime_ns for f in cache.glob("*.mp4")}
        self.assertTrue(dates)
        s.quick_btn.click()
        self.wait()
        self.assertEqual(dates,{f:f.stat().st_mtime_ns for f in cache.glob("*.mp4")})
        s.review_tabs.setCurrentIndex(3)
        self.assertEqual(s.versions.count(),2)
        s.versions.setCurrentRow(1)
        s.compare_record()
        self.assertTrue(v.peer)
        s.review_tabs.setCurrentIndex(3)
        orig=s.p["shots"][0]["action"]
        s.p["shots"][0]["action"]="临时修改"
        s.restore_record()
        pump(lambda:v.media.hasVideo() and v.sink.videoFrame().isValid(),8)
        self.assertEqual(s.p["shots"][0]["action"],orig)
        self.assertTrue(list(s.folder.glob("恢复前_*.json")))
        self.assertEqual(len(s.p["exports"]),2)

    def test_delivery_partial(self):
        s=self.ready_delivery()
        s.preset_buttons["完整素材"].click()
        s.scope_out.setCurrentIndex(2)
        s.checked_ids={s.p["shots"][1]["id"]}
        s.update_estimate()
        self.assertEqual(s.output_rows(),[1])
        s.audio_mode.setCurrentIndex(2)
        wav=self.base/"外部.wav"
        run("-i",self.src,"-vn",wav)
        s.ext_sound=str(wav)
        for k,value in dict(codec="H.265",format="MOV",fps="30 FPS",encoder="CPU",ratio="1:1",quality="720P").items():
            s.video_options[k].setCurrentText(value)
        s.zip_out.setChecked(True)
        s.export_dir.setText(str(self.base))
        s.export_name.setText("部分交付")
        with patch.object(Form,"exec",return_value=0):
            s.contents()
        s.export_btn.click()
        self.wait()
        dest=self.base/"部分交付"
        self.assertTrue(dest.exists(),self.warnings)
        with zipfile.ZipFile(dest/"素材包.zip") as z:
            self.assertIsNone(z.testzip())
            self.assertIn("02_独立分镜/0002.mov",z.namelist())
            self.assertIn("10_封面/成片封面.png",z.namelist())
            self.assertIn("09_提示词/视频提示词.txt",z.namelist())
            info=json.loads(z.read("素材清单.json"))
        self.assertEqual((info["size"],info["fps"],info["seconds"],info["codec"]),([720,720],30,2,"libx265"))
        self.assertEqual(s.active_record["kind"],"局部导出")
        self.assertEqual(s.track_choice.count(),2)
        pump(lambda:s.player.media.hasAudio(),8)
        s.player.jump(850)
        s.track_choice.setCurrentIndex(1)
        pump(lambda:s.player.media.hasVideo() and not s.player.media.hasAudio() and s.player.media.position()>=800,8)
        self.assertFalse(s.player.timeline.wave)
        with patch.object(Form,"exec",return_value=0):
            s.contents(True)
        s.export_name.setText(dest.name)
        s.package()
        self.assertIn("已经存在",self.warnings.pop())
        self.assertIsNone(s.worker)

    def test_delivery_missing(self):
        self.load()
        s=self.s
        s.nav.setCurrentIndex(3)
        self.assertFalse(s.quick_btn.isEnabled())
        s.package()
        self.assertIn("请先生成",self.warnings.pop())
        s.review_tabs.setCurrentIndex(2)
        self.assertEqual(s.inspections.count(),2)
        s.inspections.setCurrentRow(1)
        s.edit_issue()
        self.assertEqual(s.current,1)
        s.nav.setCurrentIndex(3)
        for key,w in s.outputs.items():
            w.setChecked(key=="script")
        s.package()
        self.wait()
        self.assertTrue((s.review_path/"08_剧本资料/分镜清单.xlsx").exists())
        self.assertFalse(s.player.path)


    def test_quality_templates(self):
        from prompt_editor import PromptEditor,validate_import
        from prompt_rules import TEMPLATES,template,validate_rule
        self.load()
        s=self.s
        s.p["assets"]["r"]=asset("道具","青霜剑","冰蓝色剑身，剑柄有一枚玉石",0)
        x=s.p["shots"][0]
        x.update(action="抬手，拔剑，横举胸前",assets=["r"])
        d=PromptEditor(s)
        d.setAttribute(Qt.WA_DontShowOnScreen)
        d.show()
        self.assertEqual(len(d.nodes),35)
        for k,v in TEMPLATES.items():
            validate_rule(k,v)
            d.tree.setCurrentItem(d.nodes[k])
            self.q.processEvents()
            self.assertTrue(d.preview_box.toPlainText(),k)
        d.find.setText("道具")
        self.assertTrue(d.nodes["剧本还原"].isHidden())
        d.tree.setCurrentItem(d.nodes["道具设定图"])
        self.assertIn("青霜剑",d.preview_box.toPlainText())
        d.edit.setPlainText("{{名称}} 侧面特写")
        d.tree.setCurrentItem(d.nodes["道具提取"])
        d.tree.setCurrentItem(d.nodes["道具设定图"])
        self.assertEqual(d.edit.toPlainText(),"{{名称}} 侧面特写")
        d.tabs.setCurrentIndex(1)
        self.assertIn("+{{名称}}",d.preview_box.toPlainText())
        d.model.setCurrentText("custom-11")
        d.edit.setPlainText("指定模型 {{描述}}")
        d.accept()
        self.assertEqual(template(d.opts,"道具设定图","custom-11"),"指定模型 {{描述}}")
        self.assertEqual(template(d.opts,"道具设定图","other"),"{{名称}} 侧面特写")
        self.assertTrue(d.history["道具设定图"])
        self.assertNotIn("道具设定图",s.opts.get("templates",{}))
        with self.assertRaises(ValueError):
            validate_import({"道具提取":"{{错误}}"})
        with self.assertRaises(ValueError):
            validate_import({"道具设定图":"{{动作}}"})
        with self.assertRaises(ValueError):
            validate_import({"分镜视频":"{{动作}"})

    def test_quality_sampling(self):
        from quality import apply_analysis,prior_context,sample,sample_count,analysis_prompt
        from asset_tools import checks
        self.load()
        s=self.s
        p=s.p
        x,y=p["shots"]
        x.update(ranges=[[0,96]],length=96)
        self.assertEqual(sample_count(x,{"sampling":"节省"}),3)
        images,times=sample(s.folder,x,p,{})
        self.assertEqual(len(images),5)
        self.assertEqual(times,sorted(times))
        self.assertEqual((times[0],times[-1]),(0,1))
        self.assertEqual(sample_count(dict(ranges=[[0,420]]),{"sampling":"精细"}),15)
        apply_analysis(p,0,dict(action="林玄递剑",start="林玄握剑",end="女主接剑",
            director={"景别":"中景"},assets=[
             dict(kind="人物",name="林玄",desc="眉尾有痣",version="常服"),
             dict(kind="场景",name="大殿",desc="大殿",blocking={"空间布局":"入口正对宝座"}),
             dict(kind="道具",name="剑",desc="细长",owner="林玄",blocking={"状态":"完好","结束持有人":"女主","结束状态":"断裂"})]),times)
        who,hall,prop=x["assets"]
        person=p["assets"][who]["identity"]
        sword=p["assets"][prop]["identity"]
        self.assertEqual(prior_context(p,1)[sword]["持有人"],"女主")
        self.assertIn("入口正对宝座",analysis_prompt({},"model",p,1,times))
        apply_analysis(p,1,dict(action="换衣",assets=[
             dict(kind="人物",identity=person,name="主角",desc="黑靴",version="战袍"),
             dict(kind="道具",name="剑",desc="细长"),
             dict(kind="场景",name="大殿",desc="大殿")]),times)
        self.assertNotEqual(y["assets"][0],who)
        self.assertEqual(p["assets"][y["assets"][0]]["identity"],person)
        self.assertEqual(y["holders"][prop],"女主")
        self.assertEqual(y["blocking"][prop]["状态"],"断裂")
        self.assertEqual(y["blocking"][hall]["空间布局"],"入口正对宝座")
        self.assertEqual(x["director"]["景别"],"中景")
        self.assertNotIn("断裂",words(p,x,{})[0])
        self.assertIn("断裂",words(p,x,{})[1])
        y["holders"][prop]="他人"
        self.assertTrue(any("核对交接" in t for t in checks(s.folder,p)[1]))

    def test_quality_script(self):
        self.load()
        s=self.s
        p=s.p
        x,y=p["shots"]
        x["dialog"]="请接剑"
        y["locked"]=True
        r=Run(s.folder,p,s.cfg,{},s.opts,lambda *args:None)
        answer={"shots":[{"i":1,"action":"递剑","dialog":"新台词","conflict":"剑改为伞"}]}
        with patch.object(r,"chat",return_value=answer):
            r.script([0],"改动作")
            self.assertEqual(x["dialog"],"请接剑")
            self.assertTrue(p["script_alerts"])
            r.script([0],"改台词",True)
            self.assertEqual(x["dialog"],"新台词")
            with self.assertRaises(ValueError):
                r.script([1],"角色")
        self.assertTrue(y["locked"])

    def test_quality_plan(self):
        from remake import render_prompt,segment_text
        from production import image_inputs,sheet_prompt
        self.load()
        s=self.s
        p=s.p
        x=p["shots"][0]
        x.update(action="抬头，起身，转身",opening="低头坐在石上",ending="背对镜头",
                 observed="抬头，起身，转身",length=360,assets=["a"])
        p["assets"]["a"]=dict(asset("人物","旅人","青衣",0),file="0_1.jpg",face="0_2.jpg")
        a,b,c=words(p,x,{})
        self.assertIn("低头坐在石上",a)
        self.assertNotIn("转身",a)
        x.update(still=a,video=b,negative=c)
        img,refs=image_inputs(p,x,{},"tail.jpg")
        self.assertEqual(refs[1:],["tail.jpg","0_1.jpg","0_2.jpg"])
        self.assertIn("右侧按行排列",sheet_prompt(img))
        self.assertIn("旅人 · 基础·面部",img)
        self.assertNotIn("跳帧",img)
        self.assertIn("跳帧",render_prompt(p,x,{},True))
        self.assertNotIn("转身",segment_text(p,x,{},"",0,[120]*3))
        self.assertIn("起身",segment_text(p,x,{},"",1,[120]*3))
        with self.assertRaisesRegex(ValueError,"未发送截断"):
            render_prompt(p,dict(x,still="超长手写要求"*300),{"limit":240})
        x.update(pins=["still"],still="不得变更")
        r=Run(s.folder,p,s.cfg,{},s.opts,lambda *args:None)
        with patch.object(r,"chat",return_value=dict(still="新图",video="完整视频",parts=["缓慢抬头","双手撑住石头站起","缓慢转身"])):
            r.prompts(0,True)
        self.assertEqual(x["still"],"不得变更")
        self.assertIn("撑住石头",segment_text(p,x,{},"",1,[120]*3))
        self.assertNotIn("抬头",segment_text(p,x,{},"",1,[120]*3))

    def test_quality_repair(self):
        self.load()
        s=self.s
        p=s.p
        x=p["shots"][0]
        x.update(frame="0_1.jpg",action="起身，回头",video="起身后回头",still="旅人",length=96,negative="水印")
        r=Run(s.folder,p,s.cfg,{},dict(seconds=2),lambda *args:None)
        video=self.src.read_bytes()
        with patch.object(ui.Engines,"video",return_value=video) as gen,patch.object(ui.Engines,"picture") as image:
            r.video(0)
            first=x["parts"][0]
            self.assertEqual(gen.call_count,2)
            with patch.object(ui.Engines,"describe",return_value={"issues":[]}),patch("production.check_video",return_value=""):
                x.update(qc="动作异常",qc_details=[dict(category="动作",time=3.3,evidence="脚滑",fix="脚跟落地")])
                r.repair(0)
            self.assertEqual(x["qc"],"通过")
            self.assertEqual(gen.call_count,3)
            self.assertEqual(x["parts"][0],first)
            self.assertIn("脚跟落地",x["sent_parts"][1])
            image.assert_not_called()
            x.update(qc="身份错误",qc_details=[dict(category="身份",time=0,evidence="变脸",fix="保留五官")])
            old=x["clip"]
            with patch.object(r,"frame",side_effect=ValueError("测试失败回滚")):
                with self.assertRaises(ValueError):
                    r.repair(0)
            self.assertEqual(x["clip"],old)


    def test_quality_compression_and_conflicts(self):
        from remake import render_prompt
        from quality import conflicts
        from prompt_rules import template
        self.load()
        p=self.s.p
        x=p["shots"][0]
        p["assets"]["s"]=dict(asset("道具","白玉剑","雕花"*800,0),owner="旅人右手")
        x.update(action="拔剑",assets=["s"],director={"运镜":"固定"},note="缓慢推进")
        x["still"],x["video"],x["negative"]=words(p,x,{})
        self.assertTrue(conflicts(p,x))
        value=render_prompt(p,x,{"limit":400})
        self.assertIn("旅人右手",value)
        self.assertIn("白玉剑",value)
        self.assertLessEqual(len(value),400)
        self.assertIn("无字幕",value)
        x["pins"]=["still"]
        with self.assertRaises(ValueError):
            render_prompt(p,x,{"limit":400})
        opts={"templates":{"分镜图片":"原有规则 {{动作}}"}}
        self.assertTrue(template(opts,"分镜图片","image.json").startswith("原有规则"))
        self.assertNotEqual(template({},"分镜视频","wan2.6"),template({},"分镜视频","seedance"))
        self.assertIn("参考身份",template({},"分镜图片","image.json"))

    def test_quality_import_and_history(self):
        from prompt_editor import PromptEditor
        from PySide6.QtWidgets import QFileDialog
        self.load()
        s=self.s
        d=PromptEditor(s)
        d.tree.setCurrentItem(d.nodes["场景提取"])
        original=d.edit.toPlainText()
        d.edit.setPlainText("{{对白}} 先核对窗户方位")
        path=s.folder/"templates.json"
        with patch.object(QFileDialog,"getSaveFileName",return_value=(str(path),"")):
            d.export_file()
        self.assertEqual(len(json.loads(path.read_text("utf8"))),35)
        d.reject()
        d=PromptEditor(s)
        with patch.object(QFileDialog,"getOpenFileName",return_value=(str(path),"")):
            d.import_file()
        d.accept()
        s.opts=d.opts
        self.assertIn("窗户",s.opts["templates"]["场景提取"])
        d=PromptEditor(s)
        d.tree.setCurrentItem(d.nodes["场景提取"])
        with patch("prompt_editor.pick",return_value=0):
            d.revert()
        self.assertEqual(d.edit.toPlainText(),original)
        d.reject()

    def test_quality_comfy_negative(self):
        from unittest.mock import Mock
        self.load()
        s=self.s
        r=Run(s.folder,s.p,s.cfg,{},s.opts,lambda *a:None)
        graph={"1":{"inputs":{"text":"$prompt","exclude":"$negative"}}}
        response=Mock()
        response.json.side_effect=[{"name":"frame.png"},{"prompt_id":"1"},
                                   {"1":{"outputs":{"a":{"images":[{"filename":"res.png","type":"output","subfolder":""}]}}}}]
        response.content=b"result"
        with patch("engines.workflow",return_value=graph),patch("engines.request",return_value=response),patch("engines.time.sleep"):
            result=r.engine.graph("image",[read_img(s.folder/"0_1.jpg")],"近景。避免：多手。无文字、无字幕、无水印",128,128,1,1)
        self.assertEqual(result,b"result")
        self.assertEqual(graph["1"]["inputs"],dict(text="近景。无文字、无字幕、无水印",exclude="多手"))


    def test_resume_and_budget(self):
        self.load()
        s=self.s
        p=s.p
        x=p["shots"][0]
        x.update(length=252,still="近景",video="推进",frame="0_1.jpg")
        self.assertEqual(len(chunks(x,5)),3)
        p["budget"]=1
        r=Run(s.folder,p,s.cfg,{},dict(second=1),lambda *a:None)
        with self.assertRaisesRegex(ValueError,"预算"):
            r.video(0)
        p["budget"]=0
        raw=self.src.read_bytes()
        with patch.object(ui.Engines,"video",side_effect=[raw,RuntimeError("fail"),raw,raw]) as video:
            with self.assertRaisesRegex(RuntimeError,"fail"):
                r.video(0)
            self.assertEqual(len(x["parts"]),1)
            r.video(0)
            self.assertEqual(video.call_count,4)
            self.assertEqual(len(x["parts"]),3)
        cap=ui.cv2.VideoCapture(str(s.folder/x["clip"]))
        self.assertEqual(cap.get(ui.cv2.CAP_PROP_FRAME_COUNT),252)
        cap.release()

if __name__=="__main__":
    unittest.main(verbosity=2)
