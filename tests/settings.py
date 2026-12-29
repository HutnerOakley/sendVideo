"""Exercise the settings window, real loopback HTTP and simulated upstream APIs."""
import base64
import json
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
from app import QApplication,Config,Studio,CSS
from engines import Engines
from routing import DEFAULT,api_base,load_settings,validate,backend_id

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def reply(self,data,status=200):
        self.send_response(status)
        self.send_header("Content-Type","application/json")
        self.end_headers()
        self.wfile.write(json.dumps(data).encode())
    def do_GET(self):
        self.server.events.append((self.path,self.headers.get("Authorization"),None))
        if self.path=="/bad/models":
            return self.reply({"message":"rejected "+self.headers.get("Authorization","")},401)
        if self.path.endswith("/models"):
            return self.reply({"data":[{"id":n} for n in ["tester","drawing","moving"]]})
        if self.path.endswith("/tasks/t1"):
            return self.reply({"status":"succeeded","content":{"video_url":"data:video/mp4;base64,dmlk"}})
        if self.path=="/api/tags":
            return self.reply({"models":[{"name":"qwen3-vl:4b"}]})
        self.reply({},404)
    def do_POST(self):
        body=self.rfile.read(int(self.headers["Content-Length"]))
        self.server.events.append((self.path,self.headers.get("Authorization"),body))
        if self.path.endswith("/chat/completions"):
            return self.reply({"choices":[{"message":{"content":'{"action":"回头","assets":[]}'}}]})
        if self.path.endswith(("/images/edits","/images/generations")):
            return self.reply({"data":[{"b64_json":base64.b64encode(b"image").decode()}]})
        if self.path.endswith("/contents/generations/tasks"):
            return self.reply({"id":"t1"})
        self.reply({},404)

class TestSettings(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication([])
        cls.app.setStyle("Fusion")
        cls.app.setStyleSheet(CSS)
        cls.server=ThreadingHTTPServer(("127.0.0.1",0),Handler)
        cls.server.events=[]
        cls.base="http://127.0.0.1:"+str(cls.server.server_port)
        threading.Thread(target=cls.server.serve_forever,daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        self.server.events.clear()
        self.parent=Studio()
        self.parent.cfg=load_settings({})
        self.d=Config(self.parent)
        self.addCleanup(self.parent.close)
        self.addCleanup(self.d.reject)

    def route(self,stage,key):
        box=self.d.routes[stage]
        i=box.findData(key)
        self.assertGreaterEqual(i,0)
        box.setCurrentIndex(i)
    def active(self,mode,expected):
        self.d.modes[mode].click()
        self.assertEqual([k for k,b in self.d.modes.items() if b.isChecked()],[mode])
        self.assertEqual({k for k,w in self.d.sections.items() if not w.isHidden()},set(expected))
    def test_pages(self):
        d=self.d
        self.active("local",["local"])
        self.assertTrue(d.sections["cloud"].isHidden())
        d.fields["ollama"].setText("12500")
        self.active("cloud",["cloud"])
        self.route("vision","ark")
        d.models["vision"].setCurrentText("my-vision")
        d.keys["ark"].setText("hidden-ark-secret")
        self.active("mixed",["local","cloud"])
        self.route("video","gateway")
        d.fields["gateway_url"].setText(self.base+"/v3")
        d.keys["gateway"].setText("hidden-gateway-secret")
        d.models["video"].setCurrentText("moving")
        self.active("cloud",["cloud","ark"])
        self.assertEqual(d.models["vision"].currentText(),"my-vision")
        self.active("mixed",["local","cloud","gateway"])
        cfg,keys=d.values()
        validate(cfg,["vision","image","video"])
        self.assertEqual(cfg["ollama"],"12500")
        self.assertEqual(keys["gateway"],"hidden-gateway-secret")
        self.assertNotIn("hidden-",json.dumps(cfg))
        self.assertEqual(load_settings(cfg),cfg)
        d.fields["gateway_url"].setText(self.base+"/other")
        self.assertEqual(d.keys["gateway"].text(),"")
        d.reject()
        self.assertEqual(self.parent.cfg,DEFAULT)
        self.assertEqual(self.parent.keys,{})
    def test_checks(self):
        d=self.d
        self.active("mixed",["local","cloud"])
        self.route("vision","custom")
        self.route("image","gateway")
        self.route("video","gateway")
        d.fields["custom_url"].setText(self.base+"/bad")
        d.fields["gateway_url"].setText(self.base+"/v3/")
        d.keys["custom"].setText("A_private")
        d.keys["gateway"].setText("B_private")
        for s,m in zip(["vision","image","video"],["tester","drawing","missing"]):
            d.models[s].setCurrentText(m)
        def wait():
            end=time.time()+15
            while d.busy and time.time()<end:
                self.app.processEvents()
                time.sleep(.01)
            self.assertFalse(d.busy)
        d.check_all.click()
        wait()
        self.assertIn("401",d.states["vision"].text())
        self.assertNotIn("A_private",d.states["vision"].text())
        self.assertIn("模型可见",d.states["image"].text())
        self.assertIn("未确认",d.states["video"].text())
        d.fields["custom_url"].setText(self.base+"/v1")
        d.keys["custom"].setText("A_private")
        d.test(["vision"])
        wait()
        self.assertIn("模型可见",d.states["vision"].text())
        self.assertEqual(len(self.server.events),4)
        self.assertTrue(all(entry[2] is None for entry in self.server.events))
        d.grab().save("work/checks02.png")
        d.apply()
        self.assertEqual(d.result(),1)

    def test_custom_requests(self):
        cfg=dict(DEFAULT,vision="custom",custom_vl="tester",image="custom",custom_img="drawing",
                 video="gateway",gateway_vid="moving",custom_url=self.base+"/v1/",gateway_url=self.base+"/v3")
        provider=Engines(cfg,dict(custom="a",gateway="b",cloud="c",ark="d"))
        pic=np.zeros((64,64,3),np.uint8)
        self.assertEqual(provider.describe([pic],"prompt")["action"],"回头")
        self.assertEqual(provider.picture("prompt",[pic,pic],1024,576,5),b"image")
        with tempfile.TemporaryDirectory() as root,patch("engines.time.sleep"):
            self.assertEqual(provider.video("prompt",pic,3,0,"720P",Path(root)/"job"),b"vid")
        cfg["image"]="gateway"
        cfg["gateway_img"]="drawing"
        self.assertEqual(provider.picture("prompt",[pic],1024,576,5),b"image")
        self.assertEqual([e[:2] for e in self.server.events],[
            ("/v1/chat/completions","Bearer a"),("/v1/images/edits","Bearer a"),
            ("/v3/contents/generations/tasks","Bearer b"),("/v3/contents/generations/tasks/t1","Bearer b"),
            ("/v3/images/generations","Bearer b")])
        self.assertIn(b"image[]",self.server.events[1][2])
        self.assertEqual(json.loads(self.server.events[-1][2])["size"],"2560x1440")
        self.assertNotEqual(backend_id(cfg,"image"),backend_id(dict(cfg,gateway_url=self.base+"/other"),"image"))
    def test_migration(self):
        old=dict(vision="cloud",image="local",video="ark",cloud_vl="legacy")
        cfg=load_settings(old)
        self.assertEqual(cfg["mode"],"mixed")
        self.assertEqual(cfg["mixed_video"],"ark")
        self.assertEqual(cfg["cloud_vl"],"legacy")
        self.assertEqual(load_settings(dict(old,image="cloud"))["mode"],"cloud")
        validate(dict(DEFAULT,workspace="bad/ws",custom_url="not a url"),["vision","image","video"])
        for url in ["http://example.com","https://host/v1?api_key=secret","https://user:secret@host","https://host/v1/chat/completions","file:///test",""]:
            with self.assertRaises(ValueError):
                api_base(url)
        self.assertEqual(api_base("https://example.com/api/v1/"),"https://example.com/api/v1")

    def test_ark_image_and_vision(self):
        cfg=dict(DEFAULT,image="ark",vision="ark")
        provider=Engines(cfg,dict(ark="b",cloud="c"))
        pic=np.zeros((64,64,3),np.uint8)
        with patch("engines.ARK",self.base+"/ark"):
            self.assertEqual(provider.describe([pic],"prompt")["action"],"回头")
            self.assertEqual(provider.picture("prompt",[pic],1024,576,5),b"image")
        self.assertEqual([e[1] for e in self.server.events],["Bearer b","Bearer b"])
        self.assertEqual(json.loads(self.server.events[0][2])["model"],cfg["ark_vl"])

if __name__=="__main__":
    unittest.main(verbosity=2)
