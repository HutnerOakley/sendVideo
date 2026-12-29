"""Offline protocol fixtures. Never send credentials, never contact an external endpoint."""
import sys, json, tempfile, unittest, base64
from pathlib import Path
from unittest.mock import patch
from collections import Counter
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
from media import ROOT,scan,export,read_img
from routing import DEFAULT
from engines import Engines,analyze,generate,prompt_for
from check_media import verify

class Reply:
    status_code=200
    def __init__(self,data=None,raw=b""):
        self.data=data
        self.content=raw
    def json(self):
        return self.data

class Contracts(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(dir=ROOT/"work")
        self.addCleanup(tmp.cleanup)
        self.folder=Path(tmp.name)
        self.report=lambda *args:None
        self.src=ROOT/"examples/测试片.mp4"
        self.p=scan(self.src,self.folder,self.report)
        self.jpeg=(self.folder/"0_1.jpg").read_bytes()
        self.video=self.src.read_bytes()
        self.count=Counter()
        self.token="example-key-only-in-tests"
        self.stop=False
        mock=patch("requests.request",self.fake)
        mock.start()
        self.addCleanup(mock.stop)
        sleep=patch("engines.time.sleep")
        sleep.start()
        self.addCleanup(sleep.stop)

    def fake(self,method,url,**kw):
        body=kw.get("json")
        if url.startswith("https://ark.cn-beijing.volces.com/"):
            assert kw["headers"]["Authorization"]=="Bearer other-key"
            if method=="GET":
                return Reply({"status":"succeeded","content":{"video_url":"https://test.invalid/a.mp4"}})
            assert body["content"][1]["role"]=="first_frame" and body["duration"]==4
            return Reply({"id":"sample"})
        if url.startswith("https://dashscope.aliyuncs.com/"):
            assert kw["headers"]["Authorization"]=="Bearer "+self.token
        else:
            assert "headers" not in kw
        if url.endswith("chat/completions"):
            self.count["vision"]+=1
            assert len(body["messages"][0]["content"])==4
            desc=dict(assets=[dict(kind="人物",name="旅人",desc="白衣")],action="旅人回头",note="近景")
            return Reply({"choices":[{"message":{"content":json.dumps(desc)}}]})
        if url.endswith("multimodal-generation/generation"):
            self.count["cloud_image"]+=1
            assert body["input"]["messages"][0]["content"][0]["image"].startswith("data:image/")
            return Reply({"output":{"choices":[{"message":{"content":[{"image":"https://test.invalid/a.jpg"}]}}]}})
        if "uploads?action" in url:
            return Reply({"data":dict(upload_host="https://temp.oss-cn-beijing.aliyuncs.com",upload_dir="dir",
                oss_access_key_id="id",signature="signature",policy="test",x_oss_object_acl="private",x_oss_forbid_overwrite="true")})
        if url.startswith("https://temp.oss"):
            assert len(kw["files"]["file"][1].read())>100
            return Reply({})
        if url.endswith("video-synthesis") and body["model"]=="wan2.7-videoedit":
            assert body["input"]["media"][0]["url"].startswith("oss://dir/")
            assert kw["headers"]["X-DashScope-OssResourceResolve"]=="enable"
            self.count["motion"]+=1
            return Reply({"output":{"task_id":"motion"}})
        if url.endswith("tasks/motion"):
            return Reply({"output":{"task_status":"SUCCEEDED","video_url":"https://test.invalid/a.mp4"}})
        if url.endswith("video-synthesis"):
            self.count["cloud_video"]+=1
            assert kw["headers"]["X-DashScope-Async"]=="enable"
            assert body["parameters"]["duration"]==2 and body["parameters"]["audio"]==False
            assert body["input"]["img_url"].startswith("data:image/jpeg")
            return Reply({"output":{"task_id":"test"}})
        if url.endswith("tasks/test"):
            if self.stop:
                raise TimeoutError()
            return Reply({"output":{"task_status":"SUCCEEDED","video_url":"https://test.invalid/a.mp4"}})
        if url.startswith("https://test.invalid"):
            return Reply(raw=self.jpeg if url.endswith(".jpg") else self.video)
        if url.endswith("/upload/image"):
            return Reply({"name":kw["files"]["image"][0]})
        if url.endswith("/prompt"):
            graph=body["prompt"]
            assert "$prompt" not in str(graph) and "$image" not in str(graph)
            video=any(v["class_type"]=="SaveVideo" for v in graph.values())
            self.count["local_video" if video else "local_image"]+=1
            return Reply({"prompt_id":"v" if video else "i"})
        if "/history/" in url:
            k=url[-1]
            return Reply({k:{"outputs":{"11":{"images":[{"filename":("v.mp4" if k=="v" else "f.png"),"type":"output","subfolder":""}]}}}})
        if url.endswith("/view"):
            return Reply(raw=self.jpeg if kw["params"]["filename"]=="f.png" else self.video)
        raise AssertionError(url)

    def test_modes(self):
        for mode in ("local","cloud","hybrid"):
            with self.subTest(mode=mode):
                c=DEFAULT.copy()
                if mode=="cloud":
                    c.update(vision="cloud",image="cloud",video="cloud")
                if mode=="hybrid":
                    c.update(image="cloud")
                d=self.folder/mode
                p=scan(self.src,d,self.report)
                engine=Engines(c,{"cloud":self.token})
                analyze(p,d,engine,self.report)
                self.assertEqual(len(p["assets"]),1)
                p["assets"]["旅人"]["replace"]="青衣剑客"
                self.assertIn("青衣剑客",prompt_for(p,p["shots"][1]))
                clips=generate(p,d,engine,self.report)
                out=export(d,p,clips,self.report)
                verify(out,(1280,720),96)
                self.assertNotIn(self.token,(d/"project.json").read_text("utf8"))
                before=self.count.copy()
                generate(p,d,engine,self.report)
                self.assertEqual(before,self.count)
                p["shots"][0]["revision"]+=1
                generate(p,d,engine,self.report,only=0)
                self.assertEqual(self.count-before,Counter({c["image"]+"_image":1,c["video"]+"_video":1}))
        self.assertEqual(self.count["vision"],6)

    def test_ark_and_motion(self):
        c=dict(DEFAULT,video="ark")
        engine=Engines(c,{"cloud":self.token,"ark":"other-key"})
        self.assertEqual(len(generate(self.p,self.folder,engine,self.report)),2)
        c["video"]="cloud"
        self.p["shots"][0]["motion"]=True
        generate(self.p,self.folder,engine,self.report)
        self.assertEqual(self.count["motion"],1)
        self.assertEqual(self.count["cloud_video"],1)

    def test_resume(self):
        c=DEFAULT.copy()
        c.update(image="cloud",video="cloud")
        engine=Engines(c,{"cloud":self.token})
        self.stop=True
        with self.assertRaises(TimeoutError):
            generate(self.p,self.folder,engine,self.report)
        self.stop=False
        generate(self.p,self.folder,engine,self.report)
        self.assertEqual(self.count["cloud_video"],2)

    def test_key_required(self):
        with self.assertRaises(ValueError):
            Engines(DEFAULT,{}).cloud("/compatible-mode/v1/models")
        with self.assertRaises(ValueError):
            Engines(dict(DEFAULT, vision="cloud",workspace="a.b/test"),{"cloud":self.token}).cloud("/compatible-mode/v1/models")

if __name__=="__main__":
    unittest.main(verbosity=2)
