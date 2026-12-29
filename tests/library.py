"""No external calls. Exercise the V0.4 editor and the full eight-stage request path."""
import json
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
from app import QApplication,QWidget,Config,CSS,Qt,QMessageBox,QInputDialog
from library_ui import current
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QLineEdit,QPushButton
from media import ROOT,scan,export
from routing import (assign,model_id,selection,load_settings,model_list,active_slots,
                     validate,workflow,backend_id,STAGES,SLOTS)
from engines import Engines,generate,analyze
from probes import check
from providers import Reply
from check_media import verify

class Library(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication([])
        cls.app.setStyle("Fusion")
        cls.app.setStyleSheet(CSS)

    def setUp(self):
        self.parent=QWidget()
        self.parent.cfg=load_settings({})
        self.parent.keys={}
        self.d=Config(self.parent)
        self.d.setAttribute(Qt.WA_DontShowOnScreen)
        self.d.show()
        self.app.processEvents()
        self.addCleanup(self.d.reject)
        self.addCleanup(self.parent.close)
        self.tmp=tempfile.TemporaryDirectory(dir=ROOT/"work")
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.src=ROOT/"examples/测试片.mp4"
        self.hook=sys.excepthook
        self.errors=[]
        sys.excepthook=lambda *args:self.errors.append(str(args[1]))
        self.fake=patch("requests.request",side_effect=AssertionError("unexpected network request"))
        self.fake.start()
        self.addCleanup(self.fake.stop)

    def tearDown(self):
        sys.excepthook=self.hook
        self.assertFalse(self.errors)

    def wait(self):
        end=time.monotonic()+15
        while self.d.busy and time.monotonic()<end:
            self.app.processEvents()
            time.sleep(.01)
        self.assertFalse(self.d.busy)

    def select(self,s,key,mid):
        route=self.d.routes[s]
        self.assertGreaterEqual(route.findData(key),0)
        route.setCurrentIndex(route.findData(key))
        self.d.models[s].setCurrentText(mid)
        self.assertEqual(selection(self.d.cfg,s),(key,mid))

    def add(self,name,proto):
        def fill(parent,title,fields,valid):
            n,p,url,key,auto=[w for _,w in fields]
            auto.setChecked(False)
            n.setText(name)
            p.setCurrentIndex(p.findData(proto))
            url.setText("https://"+name+".example/v1")
            key.setText("secret-"+name)
            valid()
            return True
        with patch("library_ui.modal",side_effect=fill):
            self.d.edit_account(True)
        return current(self.d.accounts)

    def test_accounts(self):
        d=self.d
        d.tabs.setCurrentIndex(1)
        a=self.add("first","custom")
        b=self.add("second","custom")
        self.assertNotEqual(a,b)
        d.switch("cloud")
        self.select("vision",a,"eye")
        self.select("image",b,"brush")
        self.assertEqual(d.routes["video"].findData(a),-1)
        cfg,keys=d.values()
        self.assertNotIn("secret-",json.dumps(cfg))
        self.assertEqual(load_settings(cfg),cfg)
        for s,key,name in [("vision",a,"first"),("image",b,"second")]:
            with patch("requests.request",return_value=Reply({"data":[]})) as http:
                Engines(cfg,keys).for_slot(s).check(s)
                self.assertEqual(http.call_args.args[1],"https://"+name+".example/v1/models")
                self.assertEqual(http.call_args.kwargs["headers"]["Authorization"],"Bearer secret-"+name)
        def change(parent,title,fields,valid):
            n,p,url,key,auto=[w for _,w in fields]
            auto.setChecked(False)
            url.setText("https://another.example/v1")
            self.assertFalse(key.text())
            valid()
            return True
        with patch("library_ui.modal",side_effect=change):
            d.edit_account()
        self.assertFalse(d.keys[b].text())
        with patch.object(QMessageBox,"question",return_value=QMessageBox.Yes):
            d.delete_account()
        self.assertNotIn(b,d.cfg["providers"])
        self.assertEqual(d.cfg["image"],"cloud")
        self.assertNotIn(a,self.parent.cfg["providers"])

    def test_auto_lookup(self):
        d=self.d
        d.tabs.setCurrentIndex(1)
        def interact():
            modal=self.app.activeModalWidget()
            try:
                fields=modal.findChildren(QLineEdit)
                fields[0].setText("测试网关")
                fields[1].setText("https://test.invalid/v1")
                fields[2].setText("temporary-test-key")
                next(b for b in modal.findChildren(QPushButton) if b.text()=="确定").click()
            finally:
                if modal.isVisible():
                    modal.reject()
        with patch("requests.request",return_value=Reply({"data":[{"id":"model-alpha"}]})) as http:
            QTimer.singleShot(20,interact)
            d.edit_account(True)
            self.wait()
            self.assertEqual(http.call_args.args,("GET","https://test.invalid/v1/models"))
        uid=current(d.accounts)
        self.assertIn("model-alpha",model_list(d.cfg,uid))
        self.assertNotIn("temporary-test-key",json.dumps(d.values()[0]))
        d.tabs.setCurrentIndex(2)
        with patch.object(QInputDialog,"getItem",return_value=("分镜理解",True)):
            d.use_model()
        self.assertEqual(selection(d.cfg,"vision"),(uid,"model-alpha"))
        self.assertEqual(d.cfg["mode"],"mixed")

    def test_models(self):
        d=self.d
        d.switch("cloud")
        self.select("video","ark","user-video")
        def models(method,url,**kw):
            self.assertEqual(method,"GET")
            return Reply({"data":[{"id":"visible-"+("ark" if "volces" in url else "cloud")}]})
        d.keys["cloud"].setText("secret-cloud")
        d.keys["ark"].setText("secret-ark")
        with patch("requests.request",side_effect=models):
            d.check_all.click()
            self.wait()
        self.assertGreaterEqual(d.models["vision"].findText("visible-cloud"),0)
        self.assertGreaterEqual(d.models["video"].findText("visible-ark"),0)
        self.assertEqual(d.models["video"].currentText(),"user-video")
        def fill(parent,title,fields,valid):
            mid,name,kind,favorite=[w for _,w in fields]
            mid.setText("manual-x")
            name.setText("人物插画")
            valid()
            return True
        with patch("library_ui.modal",side_effect=fill):
            d.add_model_buttons["image"].click()
        self.assertEqual(model_id(d.cfg,"image"),"manual-x")
        d.tabs.setCurrentIndex(2)
        d.search.setText("插画")
        d.kind_filter.setCurrentIndex(d.kind_filter.findData("image"))
        self.assertEqual(d.library.rowCount(),1)
        d.star()
        d.stars.setChecked(True)
        self.assertEqual(current(d.library),"manual-x")
        with patch.object(QInputDialog,"getItem",return_value=("人物生成",True)):
            d.use_model()
        self.assertEqual(selection(d.cfg,"person"),("cloud","manual-x"))
        d.apply_button.click()
        self.assertTrue(d.result())
        c=load_settings(json.loads(json.dumps(d.values()[0])))
        self.assertTrue(model_list(c,"cloud")["manual-x"]["star"])
        self.assertIn("user-video",model_list(c,"ark"))
        self.assertEqual(selection(c,"person"),("cloud","manual-x"))

    def test_flow(self):
        d=self.d
        d.tabs.setCurrentIndex(3)
        external=self.root/"外部.json"
        graph=workflow(d.cfg,"image")
        graph["test"]={"class_type":"Extra","inputs":{}}
        external.write_text(json.dumps(graph),"utf8")
        with patch("library_ui.QFileDialog.getOpenFileName",return_value=(str(external),"")), \
                patch.object(QInputDialog,"getText",return_value=("外部图片",True)):
            d.add_flow("image")
        with patch.object(QInputDialog,"getItem",return_value=("场景生成",True)):
            d.use_model(True)
        self.assertEqual(model_id(d.cfg,"scene"),"外部图片")
        self.assertIn("test",backend_id(d.cfg,"scene"))
        self.assertIn("test",workflow(Engines(d.cfg,{}).for_slot("scene").cfg,"image"))
        d.tabs.setCurrentIndex(3)
        d.flows.selectRow(2)
        with patch.object(QMessageBox,"question",return_value=QMessageBox.Yes):
            d.remove_flow()
        self.assertTrue(external.exists())
        self.assertEqual(model_id(d.cfg,"scene"),"image.json")
        d.cfg["flows"]["bad"]=dict(kind="image",path=str(self.root/"missing.json"))
        with self.assertRaises(ValueError):
            workflow(d.cfg,"image","bad")

    def test_safe_checks(self):
        d=self.d
        d.switch("cloud")
        d.advanced.click()
        self.select("opt","cloud","writer")
        self.select("motion","cloud","custom-edit")
        self.assertEqual(len(active_slots(d.cfg)),8)
        with patch("probes.trial") as trial:
            actions=d.test_buttons["vision"].menu().actions()
            actions[2].trigger()
            self.wait()
            self.assertIn("有效",d.states["vision"].text())
            with patch.object(QMessageBox,"question",return_value=QMessageBox.No):
                actions[3].trigger()
                trial.assert_not_called()
            with patch.object(QMessageBox,"question",return_value=QMessageBox.Yes):
                actions[3].trigger()
                self.wait()
                trial.assert_called_once()
        d.switch("local")
        self.assertEqual(selection(d.cfg,"motion")[0],"")
        d.switch("cloud")
        self.assertEqual(model_id(d.cfg,"motion"),"custom-edit")
        d.advanced.click()
        self.assertEqual(active_slots(d.cfg),list(STAGES))
        self.assertEqual(model_id(d.cfg,"opt"),"")

    def test_end_to_end(self):
        d=self.d
        other=self.add("painting","gateway")
        writer=self.add("writer","custom")
        alt=self.add("other","cloud")
        d.switch("cloud")
        d.advanced.click()
        for s,key in zip(SLOTS,["cloud",writer,other,"ark",alt,"cloud",other,"cloud"]):
            self.select(s,key,"id-"+s)
        d.keys["cloud"].setText("secret-cloud")
        d.keys["ark"].setText("secret-ark")
        c,keys=d.values()
        c=load_settings(json.loads(json.dumps(c)))
        validate(c,active_slots(c))
        p=scan(self.src,self.root,lambda *args:None)
        jpeg=(self.root/"0_1.jpg").read_bytes()
        seen=[]
        def request(method,url,**kw):
            if url=="https://test.invalid/file.jpg":
                return Reply(raw=jpeg)
            if url=="https://test.invalid/file.mp4":
                return Reply(raw=self.src.read_bytes())
            if "temp.oss" in url:
                self.assertNotIn("headers",kw)
                return Reply({})
            host=url.split("/")[2].split(".")[0]
            dest={"dashscope":"cloud","ark":"ark"}.get(host,host)
            self.assertEqual(kw["headers"]["Authorization"],"Bearer secret-"+dest)
            body=kw.get("json",{})
            if "model" in body:
                seen.append(body["model"])
            if url.endswith("/chat/completions"):
                out="优化后指令" if dest=="writer" else json.dumps(dict(action="抬头",assets=[
                    dict(name=kind,kind=kind,desc=kind) for kind in ["人物","场景","道具"]]))
                return Reply({"choices":[{"message":{"content":out}}]})
            if url.endswith("/images/generations"):
                return Reply({"data":[{"url":"https://test.invalid/file.jpg"}]})
            if url.endswith("/multimodal-generation/generation"):
                return Reply({"output":{"choices":[{"message":{"content":[{"image":"https://test.invalid/file.jpg"}]}}]}})
            if "uploads?action" in url:
                self.assertIn("model=id-motion",url)
                return Reply({"data":dict(upload_host="https://temp.oss-cn-beijing.aliyuncs.com",upload_dir="tmp",
                    oss_access_key_id="oss",signature="sig",policy="policy",x_oss_object_acl="private",x_oss_forbid_overwrite="true")})
            if url.endswith("/video-synthesis"):
                self.assertEqual(kw["headers"]["X-DashScope-OssResourceResolve"],"enable")
                return Reply({"output":{"task_id":"motion"}})
            if url.endswith("/tasks/motion"):
                return Reply({"output":{"task_status":"SUCCEEDED","video_url":"https://test.invalid/file.mp4"}})
            if url.endswith("/generations/tasks"):
                return Reply({"id":"job"})
            if url.endswith("/tasks/job"):
                return Reply({"status":"succeeded","content":{"video_url":"https://test.invalid/file.mp4"}})
            raise AssertionError(url)
        with patch("requests.request",side_effect=request),patch("engines.time.sleep"):
            e=Engines(c,keys)
            analyze(p,self.root,e,lambda *a:None)
            p["shots"][0]["motion"]=True
            clips=generate(p,self.root,e,lambda *a:None)
            self.assertEqual(set(seen),{"id-"+s for s in SLOTS})
            self.assertEqual(p["shots"][0]["optimized"],"优化后指令")
            self.assertNotIn("secret-",json.dumps(p))
            seen.clear()
            generate(p,self.root,e,lambda *a:None)
            self.assertFalse(seen)
            verify(export(self.root,p,clips,lambda *a:None),(1280,720),96)
            for s in SLOTS:
                state,msg,_=check(c,keys,s,"trial")
                self.assertEqual(state,"ok",msg)
            self.assertEqual(set(seen),{"id-"+s for s in SLOTS})

if __name__=="__main__":
    unittest.main(verbosity=2)
