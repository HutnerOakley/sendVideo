"""Offline original-mode regression. Mock model HTTP only, run the real UI, speech and muxer."""
import base64
import json
import sys
import tempfile
import time
import unittest
import wave
import zipfile
from collections import Counter
from pathlib import Path
from unittest.mock import patch

import cv2
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
import app
from media import ROOT,run,FPS
from routing import load_settings
from original import Production,read_novel,new_project,load_project,arrange,route,estimate
from original_ui import Models
from voice import windows_voice
from providers import Reply
from PySide6.QtCore import QThread,QPoint

BOOK="第一章 纸船\n小路把纸船放入河中。\n第二章 归途\n雨停后，纸船又回到岸边。"

class Novel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qt=app.QApplication([])
        cls.qt.setStyle("Fusion")
        cls.qt.setStyleSheet(app.CSS)

    def setUp(self):
        temp=tempfile.TemporaryDirectory(dir=ROOT/"work")
        self.addCleanup(temp.cleanup)
        self.folder=Path(temp.name)
        self.calls=Counter()
        self.inject_fault=False
        self.movie=(ROOT/"examples/测试片.mp4").read_bytes()
        self.jpeg=cv2.imencode(".jpg",np.full((288,512,3),(20,85,210),np.uint8))[1].tobytes()
        self.cfg=load_settings(dict(vision="custom",image="custom",video="ark",custom_url="https://test.invalid/v1",
                                    custom_vl="text-test",custom_img="img-test"))
        self.keys={"custom":"fake-text-key","ark":"fake-movie-key","cloud":"fake-bailian"}
        for p in (patch.object(app,"ROOT",self.folder),patch("requests.request",self.response),
                  patch("engines.time.sleep",return_value=None),patch("original_ui.ask",return_value=True)):
            p.start()
            self.addCleanup(p.stop)
        self.p=new_project(BOOK)
        self.p.update(dub=False,ratio="16:9")

    def run_step(self,step="all"):
        return Production(self.folder,self.p,self.cfg,self.keys,{},lambda *a:None).run(step)

    def response(self,method,url,**kw):
        data=kw.get("json",{})
        if url.endswith("video.mp4"):
            return Reply(raw=self.movie)
        if "ark.cn-beijing" in url:
            self.assertEqual(kw["headers"]["Authorization"],"Bearer fake-movie-key")
            if method=="POST":
                self.calls["i2v" if len(data["content"])>1 else "t2v"]+=1
                return Reply(dict(id="task1"))
            return Reply(dict(status="succeeded",content={"video_url":"https://test.invalid/video.mp4"}))
        if "dashscope" in url:
            if method=="POST":
                self.assertEqual(data["parameters"]["size"],"1280*720")
                self.assertEqual(data["model"],"wan2.6-t2v")
                self.assertNotIn("img_url",data["input"])
                self.calls["wan"]+=1
                return Reply({"output":{"task_id":"task2"}})
            return Reply({"output":{"task_status":"SUCCEEDED","video_url":"https://test.invalid/video.mp4"}})
        if url.endswith("/prompt"):
            graph=data["prompt"]
            self.assertNotIn("$prompt",json.dumps(graph))
            self.assertNotIn("LoadImage",[n["class_type"] for n in graph.values()])
            self.image=any(n["class_type"]=="SaveImage" for n in graph.values())
            return Reply(dict(prompt_id="1"))
        if "/history/" in url:
            file="result.jpg" if self.image else "result.mp4"
            return Reply({"1":{"outputs":{"1":{"images":[{"filename":file,"type":"output","subfolder":""}]}}}})
        if url.endswith("/view"):
            return Reply(raw=self.jpeg if self.image else self.movie)
        self.assertEqual(kw["headers"]["Authorization"],"Bearer fake-text-key")
        if url.endswith("/audio/speech"):
            self.assertEqual(data["voice"],"hello")
            return Reply(raw=(self.folder/"test.wav").read_bytes())
        if "/images/" in url:
            self.calls["edits" if kw.get("files") else "pure"]+=1
            if self.inject_fault and self.calls["pure"]==2:
                raise ValueError("模拟故障")
            return Reply({"data":[{"b64_json":base64.b64encode(self.jpeg).decode()}]})
        self.assertTrue(url.endswith("/chat/completions"))
        text=data["messages"][0]["content"]
        payload=json.loads(text.split("\n素材：",1)[1])
        self.calls["chat"]+=1
        if '"summary"' in text:
            response={"summary":"纸船随水漂流"}
        elif '"scenes"' in text:
            response={"scenes":[dict(place="河岸",action="小路望向河心",lines="小路：回来了。")]}
        elif '"assets":[' in text and '"shots"' not in text:
            response={"assets":[dict(kind=k,name=n,desc=n+"的外观") for k,n in
                                zip(["人物","场景","道具"],["小路","河岸","纸船"])]}
        elif '"shots"' in text:
            response={"shots":[dict(action="镜头向前，河水流动",speech="旁白：雨停了，天边升起一道彩虹。\n小路：回来了。",
                                    seconds=2,assets=[a["id"] for a in payload["资产"]])]}
        else:
            response=dict(still="河岸上的人物",motion="河水带着纸船漂流",negative="水印")
        return Reply({"choices":[{"message":{"content":json.dumps(response)}}]})

    def test_import(self):
        for ext,encoding in [(".txt","gb18030"),(".md","utf8"),(".txt","utf16")]:
            file=self.folder/("原文"+ext)
            file.write_bytes(BOOK.encode(encoding))
            self.assertEqual(read_novel(file),BOOK)
        doc=self.folder/"小说.docx"
        with zipfile.ZipFile(doc,"w") as z:
            z.writestr("word/document.xml",'<w:document xmlns:w="urn:w"><w:p><w:r><w:t>第一章</w:t></w:r></w:p></w:document>')
        self.assertEqual(read_novel(doc),"第一章")
        c=new_project("序章\n"+"白"*5800)["chapters"]
        self.assertEqual(len(c),3)
        self.assertEqual(sum(len(x["text"]) for x in c),5803)
        self.assertIn("¥",estimate(self.p,dict(text=0.2)))

    def test_batch_resume(self):
        self.inject_fault=True
        with self.assertRaisesRegex(ValueError,"模拟故障"):
            self.run_step()
        self.p=load_project(self.folder)
        self.assertEqual(self.p["failures"],[["design",1]])
        self.inject_fault=False
        self.run_step()
        self.assertEqual(len(self.p["assets"]),3)
        self.assertEqual(self.calls,dict(chat=10,pure=4,edits=2,i2v=2))
        prior=self.calls.copy()
        self.run_step()
        self.assertEqual(self.calls,prior)
        cap=cv2.VideoCapture(str(self.folder/self.p["output"]))
        self.assertEqual(cap.get(cv2.CAP_PROP_FRAME_COUNT),96)
        self.assertEqual(cap.read()[1].shape[:2],(720,1280))
        cap.release()
        self.assertNotIn("fake-text-key",(self.folder/"project.json").read_text("utf8"))
        arrange(self.p,0,"拆分","")
        arrange(self.p,0,"合并下镜","")
        self.assertIn("回来了",self.p["shots"][0]["speech"])
        self.assertEqual(arrange(self.p,1,"上移",""),0)
        arrange(self.p,0,"删除","")
        self.assertEqual(len(self.p["shots"]),1)

    def test_direct_and_local(self):
        self.p["direct"]=True
        self.run_step()
        self.assertEqual(self.calls["t2v"],2)
        self.assertEqual(self.calls["edits"],0)
        self.cfg.update(video="cloud")
        self.run_step("video")
        self.assertEqual(self.calls["wan"],2)
        self.cfg.update(video="local",image="local")
        a=next(iter(self.p["assets"].values()))
        a.update(sheet=True,file="")
        self.run_step("design")
        self.assertEqual(len(a["versions"]),2)
        self.run_step("video")
        run("-i",ROOT/"examples/测试片.mp4","-vn","-t",0.5,self.folder/"test.wav")
        self.p.update(dub=True,voices={"旁白":"hello","小路":"hello"})
        Production(self.folder,self.p,self.cfg,self.keys,dict(routes={"voice":["custom","tts"]}),lambda *a:None).run("voice")
        self.assertTrue(self.p["shots"][0]["lines"][0][0])

    def workspace(self):
        studio=app.Studio()
        studio.setAttribute(app.Qt.WA_DontShowOnScreen)
        studio.cfg,studio.keys=self.cfg,self.keys
        studio.show()
        self.addCleanup(studio.close)
        studio.novel_btn.click()
        self.qt.processEvents()
        return studio.original

    def test_navigation(self):
        w=self.workspace()
        for b in w.nav.items[1:]:
            self.assertIn("创建",b.toolTip())
            b.click()
            self.assertTrue(w.guide.isVisible())
            self.assertEqual(w.tabs.currentIndex(),0)
            self.assertTrue(w.nav.items[0].isChecked())
        with patch.object(w,"choose") as choose, patch.object(w,"paste") as paste, patch.object(w,"open_project") as opened:
            w.guide.primary.click()
            w.guide.secondary.click()
            w.open_hint.click()
            for action in (choose,paste,opened):
                action.assert_called_once()
        w.source.setPlainText(BOOK)
        w.nav.items[2].click()
        self.assertIn("创建项目",w.guide.primary.text())
        w.guide.primary.click()
        self.assertEqual(w.chapters.count(),2)
        for i in (1,2,3,0):
            w.nav.items[i].click()
            self.assertEqual(w.tabs.currentIndex(),i)
            if i in (1,2):
                self.assertTrue(w.empty[i].isVisible())
        self.assertFalse(self.calls)
        w.nav.items[2].click()
        w.arrange("新增")
        w.arrange("新增")
        w.shots.setCurrentRow(1)
        w.open_folder(w.folder)
        self.assertEqual((w.tabs.currentIndex(),w.shots.currentRow()),(2,1))

    def test_stage_guards(self):
        w=self.workspace()
        for b in w.actions.values():
            b.click()
            self.assertTrue(w.guide.isVisible())
            self.assertIsNone(w.worker)
        w.create_book(BOOK)
        for stage in ("cast","design","board","prompts","voice","image","video","export"):
            w.actions[stage].click()
            self.assertIsNone(w.worker)
            self.assertTrue(w.guide.isVisible())
        w.arrange("新增")
        w.actions["video"].click()
        self.assertIn("提示词",w.guide.message.text())
        w.motion.setPlainText("船沿河前行")
        w.actions["video"].click()
        self.assertIn("首帧",w.guide.message.text())
        w.direct.setCurrentIndex(1)
        w.actions["image"].click()
        self.assertIn("跳过",w.actions["image"].accessibleName())
        self.assertIn("文生视频",w.guide.message.text())
        w.studio.keys={}
        w.actions["video"].click()
        self.assertIn("引擎设置",w.guide.primary.text())
        self.assertFalse(self.calls)
        self.assertIsNone(w.worker)

    def test_failure_and_retry(self):
        w=self.workspace()
        w.create_book(BOOK)
        with patch("original_ui.ask",return_value=False):
            w.actions["script"].click()
            self.assertIsNone(w.worker)
            self.assertFalse(self.calls)
        with patch.object(Production,"script",side_effect=ConnectionError("断线")),patch.object(app.QMessageBox,"warning"):
            w.actions["script"].click()
            self.wait(w)
        self.assertEqual(w.actions["script"].property("stageState"),"error")
        self.assertTrue(w.retry.isVisible())
        self.assertIn("失败",w.nav.items[0].accessibleName())
        w.retry.click()
        self.wait(w)
        self.assertEqual(w.actions["script"].property("stageState"),"done")
        self.assertFalse(w.retry.isVisible())
        self.assertFalse(w.p["failures"])
        w.arrange("新增")
        w.p["shots"][0].update(clip="missing.mp4",frame="missing.jpg",motion="下雨")
        w.refresh()
        w.actions["export"].click()
        self.assertIn("缺少视频",w.guide.message.text())
        self.assertIsNone(w.worker)
        w.resize(1024,620)
        self.qt.processEvents()
        self.assertTrue(w.one_click.isVisible())
        self.assertLess(w.one_click.mapTo(w,QPoint(0,w.one_click.height())).y(),w.height())

    def wait(self,w):
        end=time.monotonic()+35
        while w.worker and time.monotonic()<end:
            self.qt.processEvents()
            QThread.msleep(5)
        self.assertIsNone(w.worker)

    def test_progress_and_dependencies(self):
        w=self.workspace()
        w.create_book(BOOK)
        w.p.update(dub=False)
        with patch.object(app.QMessageBox,"warning") as warning:
            for step in ("script","cast","design","board","prompts","voice","image","video","export"):
                w.actions[step].click()
                self.assertIsNotNone(w.worker,step)
                w.nav.items[1].click()
                self.assertIn("切换",w.guide.message.text())
                self.wait(w)
                self.assertFalse(warning.called,warning.call_args)
                self.assertEqual(w.actions[step].property("stageState"),"done")
        self.assertIn("已导出",w.actions["export"].accessibleName())
        self.assertIn("视频 0 秒",w.cost.text())
        w.nav.items[1].click()
        w.desc.setPlainText("青色外套")
        self.assertIn("镜",w.guide.message.text())
        self.assertNotEqual(w.actions["video"].property("stageState"),"done")
        self.assertTrue(w.shots.item(0).text().startswith("○"))
        w.nav.items[0].click()
        w.script.setPlainText("改写本章")
        self.assertIn("分镜",w.guide.message.text())
        self.assertIn("待更新",w.nav.items[2].accessibleName())

    def test_ui_and_audio(self):
        studio=app.Studio()
        studio.setAttribute(app.Qt.WA_DontShowOnScreen)
        studio.cfg=self.cfg
        studio.keys=self.keys
        studio.show()
        studio.novel_btn.click()
        w=studio.original
        w.source.setPlainText(BOOK)
        w.create.click()
        self.assertEqual(w.chapters.count(),2)
        d=Models(w)
        service,model=d.rows["text"]
        service.setCurrentIndex(service.findData("custom"))
        model.setCurrentText("my-text")
        d.apply()
        self.assertEqual(route(studio.cfg,w.settings,"script"),("custom","my-text"))
        try:
            voices=windows_voice()
        except ValueError:
            voices=[]
        if not voices:
            print("Windows voices unavailable, running subtitles-only export")
            w.dub.setChecked(False)
        run("-i",ROOT/"examples/测试片.mp4","-vn","-t",0.5,w.folder/"fx.wav")
        w.p.update(music="fx.wav")
        with patch.object(app.QMessageBox,"warning") as warning:
            w.start("all")
            end=time.monotonic()+100
            while w.worker and time.monotonic()<end:
                self.qt.processEvents()
                QThread.msleep(10)
            self.assertIsNone(w.worker)
            self.assertIsNone(warning.call_args)
        p=w.p
        self.assertTrue(p["output"])
        p["shots"][0]["fx"]="fx.wav"
        Production(w.folder,p,self.cfg,self.keys,w.settings,lambda *a:None).run("export")
        out=w.folder/p["output"]
        run("-i",out,"-map","0:a:0","-map","0:s:0","-c","copy","-f","null","-")
        self.assertIn("小路：回来了",out.with_suffix(".srt").read_text("utf8"))
        if voices:
            self.assertGreater(p["shots"][0]["frames"],2*FPS)
            self.assertEqual(len(set(p["voices"].values())),min(2,len(voices)))
        with wave.open(str(w.folder/"dialogue.wav")) as f:
            self.assertEqual(f.getnframes(),sum(s["frames"] for s in p["shots"])*1000)
        print("Voice bindings",p["voices"],"total frames",sum(s["frames"] for s in p["shots"]))
        w.lock.setChecked(True)
        w.style.setCurrentIndex(1)
        self.assertTrue(w.current("asset")["file"])
        w.back()
        self.assertEqual(studio.pages_stack.currentIndex(),0)
        studio.show_original(w.folder)
        self.assertEqual(w.shots.count(),2)
        studio.close()

if __name__=="__main__":
    unittest.main(verbosity=2)
