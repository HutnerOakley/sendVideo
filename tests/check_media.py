import sys,os,tempfile,json,shutil
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
from media import *

def sample():
    path = ROOT/"work/媒体测试/测试片.mp4"
    path.parent.mkdir(parents=True,exist_ok=True)
    run("-f","lavfi","-i","testsrc2=size=640x360:rate=24:duration=2",
        "-f","lavfi","-i","smptebars=size=640x360:rate=24:duration=2",
        "-f","lavfi","-i","sine=frequency=330:duration=4",
        "-filter_complex","[0:v][1:v]concat=n=2:v=1:a=0[v]","-map","[v]","-map","2:a","-c:v","libx264","-c:a","aac",path)
    path.with_suffix(".srt").write_text("1\n00:00:00,100 --> 00:00:01,800\n第一镜  运动测试\n\n2\n00:00:02,200 --> 00:00:03,900\n第二镜  切换测试\n","utf8")
    return path

def verify(path,shape,n):
    cap=cv2.VideoCapture(str(path))
    assert cap.read()[1].shape[:2]==shape
    assert int(cap.get(cv2.CAP_PROP_FRAME_COUNT))==n
    cap.release()
    run("-i",path,"-map","0:a:0","-map","0:s:0","-c","copy","-f","null","-")

if __name__=="__main__":
    path=sample()
    folder=ROOT/"work/媒体测试"
    report=lambda text,n:print(text,n)
    p=scan(path,folder,report)
    assert len(p["shots"])==2 and len(p["captions"])==2 and p["frames"]==96
    for ratio,shape in (("16:9",(720,1280)),("9:16",(1280,720))):
        p["ratio"]=ratio
        out=export(folder,p,[],report)
        verify(out,shape,96)
    shutil.copyfile(path,folder/"audio.mp4")
    print(captions(folder/"audio.mp4",folder,report))
    run("-f","lavfi","-i","color=black:size=320x240:rate=24:duration=10.5","-c:v","libx264",folder/"silent.mp4")
    p=scan(folder/"silent.mp4",folder/"长镜",report)
    assert not p["captions"] and len(p["shots"])==3
    print("OK")
