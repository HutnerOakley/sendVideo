"""Shot-local cast, direction, reference and version dialogs."""
from copy import deepcopy
import os

from PySide6.QtCore import Qt,QSize
from PySide6.QtGui import QPixmap,QIcon
from PySide6.QtWidgets import QLabel,QLineEdit,QListWidget,QListWidgetItem

from asset_ui import Gallery,strip,image_item
from widgets import button,combo,label,row
from panels import Form,check,area,checked,get_checked
from media import FPS
from remake import (inside,title,invalidate,rebind,remember,snapshot,SHOT_FIELDS,
                    chunks,segment_text,pinned)
from production import image_inputs,last_image,sheet_prompt
from routing import selection

from quality import LOCAL

def readonly(text,h=92):
    w=area(text,h)
    w.setReadOnly(True)
    return w

class Marker(QLabel):
    def mousePressEvent(self,e):
        self.raise_()
        self.offset=e.position().toPoint()

    def mouseMoveEvent(self,e):
        p=self.pos()+e.position().toPoint()-self.offset
        self.move(max(0,min(p.x(),self.parent().width()-self.width())),
                  max(0,min(p.y(),self.parent().height()-self.height())))

class ShotDetails:
    def links(self):
        s=self.shot()
        if s["locked"]:
            self.status.setText("请先解锁本镜")
            return
        d=Form(self,"本镜素材   /   同一身份只选一个版本","应用到本镜")
        book=self.p["assets"]
        picked=checked({k:a["kind"]+"   "+title(a) for k,a in book.items()},s["assets"])
        picked.setMinimumHeight(310)
        picked.setIconSize(QSize(80,50))
        for i,a in enumerate(book.values()):
            ref=a["file"] or a["ref"] or f"{a['source']}_1.jpg"
            picked.item(i).setIcon(QIcon(str(inside(self.folder,ref))))
        search=QLineEdit()
        search.setPlaceholderText("搜索素材或版本")
        def filter_list(text):
            for i in range(picked.count()):
                picked.item(i).setHidden(text not in picked.item(i).text())
        search.textChanged.connect(filter_list)
        d.add(search)
        d.add(picked)
        d.add(label("仅调整本镜。缺少素材时可返回第二步添加。"))
        if d.exec():
            new=get_checked(picked)
            if len({book[k]["identity"] for k in new})!=len(new):
                raise ValueError("同一身份请只选一个版本")
            if set(new)!=set(s["assets"]):
                invalidate(s)
                for old in list(s["assets"]):
                    if old not in new:
                        other=next((k for k in new if book[k]["identity"]==book[old]["identity"]),None)
                        rebind(self.p,old,other,[self.current])
                s["assets"]=new
                self.changed()

    def local_asset(self,item):
        k=item.data(Qt.UserRole)
        if not k:
            return self.links()
        self.stop_play()
        s=self.shot()
        book=self.p["assets"]
        a=book[k]
        d=Form(self,"本镜"+a["kind"]+"   /   "+title(a),"应用到本镜",(730,760))
        versions=[x for x in book if book[x]["identity"]==a["identity"]]
        version=combo([title(book[x]) for x in versions])
        version.setCurrentIndex(versions.index(k))
        d.add("切换版本",version)
        gallery=Gallery()
        gallery.setFixedHeight(182)
        photos=strip(92)
        d.add(gallery)
        d.add(photos)
        def show(n):
            if n>=0:
                gallery.display(inside(self.folder,photos.item(n).data(Qt.UserRole)))
        photos.currentRowChanged.connect(show)
        def change(i):
            a=book[versions[i]]
            photos.clear()
            for file,name in [(a["file"],"三视图" if a["kind"]=="人物" else "定稿"),(a["face"],"面部特写"),
                              *((x,a.get("view_names",{}).get(x,"补充")) for x in a["views"]),
                              (a["ref"] or f"{a['source']}_1.jpg","原始参考")]:
                if file:
                    image_item(photos,inside(self.folder,file),name,file)
            photos.setCurrentRow(0)
        version.currentIndexChanged.connect(change)
        change(version.currentIndex())
        before=s.get("blocking",{}).get(k,{})
        fields={}
        for field in LOCAL[a["kind"]]:
            text=before.get(field,"")
            if field=="持有人":
                text=s.get("holders",{}).get(k,a["owner"])
            fields[field]=QLineEdit(text)
            d.add(field,fields[field])
        remove=check("解除本镜关联")
        def go():
            d.reject()
            self.focus_art(versions[version.currentIndex()])
            self.nav.setCurrentIndex(1)
        d.add(row(remove,None,button("去确认素材页编辑",go)))
        if not d.exec() or s["locked"]:
            return
        new=None if remove.isChecked() else versions[version.currentIndex()]
        if new!=k:
            rebind(self.p,k,new,[self.current])
        holder_changed=False
        changes=set()
        if new:
            values={field:w.text().strip() for field,w in fields.items() if w.text().strip()}
            if "持有人" in fields:
                holder=values.pop("持有人","")
                if holder!=s.get("holders",{}).get(new,book[new]["owner"]):
                    invalidate(s)
                    holder_changed=True
                    s.setdefault("holders",{})[new]=holder
            changes={key for key in set(values)|set(before) if values.get(key)!=before.get(key)}
            if changes:
                invalidate(s,bool(changes-{"动作","互动"}))
                s.setdefault("blocking",{})[new]=values
        if changes or new!=k or holder_changed:
            self.changed()

    def stage_positions(self):
        s=self.shot()
        people=[k for k in s["assets"] if self.p["assets"][k]["kind"]=="人物"]
        if not people or s["locked"]:
            self.status.setText("请先关联人物并解锁本镜")
            return
        d=Form(self,"拖动人物标签调整站位","写入本镜",(726,640))
        d.add(label("站位会转成图片和视频提示词，实际位置取决于模型。"))
        bg=QLabel()
        w,h=(592,333) if self.p["ratio"]=="16:9" else (252,448)
        bg.setFixedSize(w,h)
        bg.setAlignment(Qt.AlignCenter)
        name=s.get("frame") or s.get("reference") or f"{s['source']}_1.jpg"
        bg.setPixmap(QPixmap(str(inside(self.folder,name))).scaled(w,h,Qt.KeepAspectRatio,Qt.SmoothTransformation))
        markers={}
        for i,k in enumerate(people):
            tag=Marker(self.p["assets"][k]["name"][:7],bg)
            tag.setStyleSheet("border:2px solid #cdb8ff;background:#613fc1;color:white;padding:6px;border-radius:6px")
            tag.adjustSize()
            tag.setCursor(Qt.OpenHandCursor)
            x,y=s.get("positions",{}).get(k,[(i+1)/(len(people)+1),.5])
            tag.move(round(x*(w-tag.width())),round(y*(h-tag.height())))
            markers[k]=tag
        d.add(bg)
        if d.exec():
            positions={k:[round(t.x()/(w-t.width()),3),round(t.y()/(h-t.height()),3)] for k,t in markers.items()}
            if positions!=s.get("positions"):
                invalidate(s)
                s["positions"]=positions
                for k,(x,y) in positions.items():
                    value=["左","中","右"][min(2,int(x*3))]+["上","部","下"][min(2,int(y*3))]
                    s.setdefault("blocking",{}).setdefault(k,{})["位置"]=f"画面{value}，距左{x:.0%} 距顶{y:.0%}"
                self.changed()

    def continuity(self):
        s=self.shot()
        i=self.current
        shots=self.p["shots"]
        prev=shots[i-1] if i else {}
        after=shots[i+1] if i+1<len(shots) else {}
        d=Form(self,"镜头衔接   /   相邻画面对照","应用",(835,480))
        names=[last_image(self.folder,prev["clip"]) if prev.get("clip") else f"{prev['source']}_2.jpg" if prev else "",
               s.get("frame") or f"{s['source']}_1.jpg",after.get("frame") or f"{after['source']}_0.jpg" if after else ""]
        d.add(row(*[label(t,"heading") for t in ["上镜尾帧","本镜首帧","下镜首帧"]]))
        d.add(row(*(self.picture(inside(self.folder,name) if name else None,166) for name in names)))
        shared=set(s["assets"])&set(prev.get("assets",[]))
        advice="建议参考上镜尾帧，共用素材  "+"、".join(title(self.p["assets"][k]) for k in shared) if shared else "建议独立构图"
        d.add(label(advice+"。缺少生成结果时显示原片关键帧。"))
        mode=combo(["独立构图","额外参考上一镜尾帧","直接采用上一镜尾帧"])
        mode.setCurrentIndex(s.get("continuity",0))
        mode.setEnabled((i>0 or bool(s.get("continuity"))) and not s["locked"] and not s.get("frame_lock"))
        d.add("衔接方式",mode)
        d.add(label("后两项需要上一镜已有视频。一键翻拍会按顺序处理。自定义末帧在导演参数中设置。"))
        if d.exec() and mode.currentIndex()!=s.get("continuity",0):
            if not i and mode.currentIndex():
                raise ValueError("第一镜请选择独立构图")
            invalidate(s,True,False)
            s["continuity"]=mode.currentIndex()
            self.changed()

    def request_preview(self):
        s=self.shot()
        x=dict(s)
        for k,t in zip(("still","video","negative"),self.defaults(s)):
            x[k]=s[k] or t
        d=Form(self,"本镜模型输入   /   当前预览与上次请求","关闭",(800,755))
        model=selection(self.cfg,"image")[1]
        video=selection(self.cfg,"motion" if s["motion"] else "video")[1]
        prev=self.p["shots"][self.current-1].get("clip") if self.current and s.get("continuity") else None
        prompt,refs=image_inputs(self.p,x,self.opts,last_image(self.folder,prev) if prev else "",model)
        single=model in self.opts.get("single",[])
        if single and len(refs)>1:
            prompt=sheet_prompt(prompt)
        d.add(label("首帧  "+model+(" · 单张拼图" if single else " · 构图参考与素材拼图")+"    视频  "+video+(" · 跟随原动作" if s["motion"] else " · 图生视频")))
        d.add(label("生成时可能先优化文字、补全资产。末帧仅替换最后一帧。"))
        from quality import conflicts
        for issue in conflicts(self.p,s):
            d.add(label("请核对 · "+issue))
        if s.get("samples"):
            d.add(label("解析采样  "+" / ".join(f"{t*s['length']/FPS:.2f}s" for t in s["samples"])))
        if s.get("opening") and s.get("observed")==s["action"]:
            d.add(label("原片起始  "+s["opening"]+"\n原片结束  "+s.get("ending","")))
        if s.get("continuity")==2:
            prompt="直接使用上一镜尾帧"
            refs=refs[1:2] if prev else []
        d.add("图片预览",readonly(prompt))
        sizes=chunks(s,self.opts.get("seconds",5))
        video_text="\n\n".join(segment_text(self.p,x,self.opts,video,j,sizes) for j in range(len(sizes)))
        d.add(f"视频预览 · {len(sizes)} 段",readonly(video_text))
        for name,images in [("当前参考",refs),("上次参考",s.get("refs",[])),("视频首尾帧",[s.get("frame"),s.get("end")])]:
            if any(images):
                w=strip(100)
                for i,v in enumerate(images):
                    if v:
                        image_item(w,inside(self.folder,v),str(i+1),v)
                d.add(name,w)
        if s.get("sent_image"):
            d.add("上次图片",readonly(s["sent_image"]))
        if s.get("sent_video"):
            d.add("上次视频",readonly("\n\n".join(s.get("sent_parts") or [s["sent_video"]]),128))
        d.exec()

    def metadata_text(self,s):
        lines=[]
        for title_text,k in [("首帧","frame_info"),("视频","clip_info")]:
            info=s.get(k)
            if info:
                cost=info.get("cost")
                lines.append(title_text+"  "+info["model"]+"  "+info.get("time","")+("  "+info.get("quality","") if k=="clip_info" else "")+("   预估 ¥%.3f"%cost if cost else ""))
        return "\n".join(lines)

    def history_dialog(self):
        self.stop_play()
        s=self.shot()
        versions=[snapshot(s),*reversed(s["history"])]
        d=Form(self,"本镜候选与历史   /   选择要保留的版本","恢复所选版本",(860,760))
        cards=strip(140)
        cards.setIconSize(QSize(126,76))
        cards.setGridSize(QSize(150,115))
        for i,v in enumerate(versions):
            path=inside(self.folder,v.get("frame") or f"{s['source']}_1.jpg")
            image_item(cards,path,("当前" if not i else f"历史 {len(versions)-i}")+(" · 视频" if v.get("clip") else " · 首帧" if v.get("frame") else " · 原片"),i)
        d.add(cards)
        gallery=Gallery()
        gallery.setFixedHeight(225)
        d.add(gallery)
        details=readonly("",145)
        def current():
            return versions[cards.currentRow()]
        def display(index):
            v=versions[index]
            gallery.display(inside(self.folder,v["frame"]) if v.get("frame") else None,"当前暂无首帧")
            info=v.get("clip_info") or v.get("frame_info") or {}
            titles=info.get("assets") or [title(self.p["assets"][k]) for k in v.get("assets",[]) if k in self.p["assets"]]
            details.setPlainText(f"{v['length']/FPS:.2f} 秒   "+info.get("ratio","")+"   "+info.get("quality","")+"  "+v.get("qc","")+"\n"+
                self.metadata_text(v)+"\n"+" / ".join(titles)+"\n"+"  ".join(f"{k} {t}" for k,t in v.get("director",{}).items() if t)+"\n首帧  "+v["still"]+"\n视频  "+v["video"]+"\n避免  "+v["negative"])
        def output(key,play=False):
            name=current().get(key)
            if name:
                path=inside(self.folder,name)
                if play and path.suffix.lower()==".mp4":
                    os.startfile(path)
                elif not play:
                    self.download_result(name)
        d.add(row(button("放大",lambda:gallery.scale(1.5)),button("缩小",lambda:gallery.scale(.67)),None,
                  button("播放视频",lambda:output("clip",True)),button("下载首帧",lambda:output("frame")),button("下载视频",lambda:output("clip"))))
        d.add(details)
        reuse=check("只沿用旧画面，保留当前提示词及素材设定")
        d.add(reuse)
        cards.currentRowChanged.connect(display)
        cards.setCurrentRow(0)
        if d.exec() and cards.currentRow()>0:
            self.restore_version(current(),reuse.isChecked())

    def restore_version(self,v,reuse=False):
        s=self.shot()
        if s["locked"] or s.get("frame_lock") and s.get("frame")!=v.get("frame"):
            raise ValueError("请先解锁本镜或首帧")
        if not reuse and set(v.get("assets",[]))-self.p["assets"].keys():
            raise ValueError("旧版本素材已移除，请选只沿用旧画面")
        if reuse and v.get("clip") and v["length"]!=s["length"]:
            raise ValueError("旧视频时长不同，请恢复完整版本")
        for k in ("frame","clip"):
            if v.get(k) and not inside(self.folder,v[k]).is_file():
                raise ValueError("历史文件缺失")
        if not reuse and any(pinned(s,k) and s[k]!=v.get(k) for k in ("still","video","negative")):
            raise ValueError("提示词已锁定，请先解锁或只沿用旧画面")
        if v.get("linked_clip") and not reuse and (not self.current or self.p["shots"][self.current-1].get("clip")!=v["linked_clip"]):
            raise ValueError("上一镜已改变，请勾选只沿用旧画面")
        revision=s["revision"]
        remember(s)
        fields=SHOT_FIELDS if not reuse else "frame clip parts qc sent_image sent_video sent_parts refs frame_info clip_info approved_frame approved_clip".split()
        for key in fields:
            if key in v:
                s[key]=deepcopy(v[key])
            elif key in ("clip","frame","qc","sent_image","sent_video","sent_parts","refs","frame_info","clip_info","approved_frame","approved_clip","linked_clip","reference","continuity","blocking","positions","part_rev","part_text"):
                s.pop(key,None)
        if reuse:
            s.pop("linked_clip",None)
            s["continuity"]=0
        if not reuse and "ranges" in v:
            s["silent"]=v.get("silent",False)
        s["revision"]=max(revision,s["revision"])
        s.pop("failure",None)
        self.changed()
        self.view.setCurrentIndex(3 if s.get("clip") else 1)

    def parts(self):
        self.stop_play()
        s=self.shot()
        sizes=chunks(s,self.opts.get("seconds",5))
        d=Form(self,"长镜头片段   /   "+s.get("qc","尚未质检"),"保存分段要求",(745,650))
        d.add(label("每段以上一段结尾起拍。重做会更新所选段及后续衔接，前段参数相同时复用缓存。"))
        rows=QListWidget()
        rows.setMinimumHeight(115)
        for j,n in enumerate(sizes):
            rows.addItem(f"第 {j+1} 段    {n/FPS:.2f} 秒    "+("已生成" if j<len(s["parts"]) else "待生成"))
        d.add(rows)
        detail=readonly("",112)
        text=area()
        changes=dict(s.get("part_text",{}))
        def switch(j):
            text.blockSignals(True)
            text.setPlainText(changes.get(str(j),""))
            text.blockSignals(False)
            model=selection(self.cfg,"motion" if s["motion"] else "video")[1]
            x=dict(s,video=s["video"] or self.defaults(s)[1],part_text=changes)
            actual=s.get("sent_parts",[])
            detail.setPlainText(actual[j] if j<len(actual) else segment_text(self.p,x,self.opts,model,j,sizes))
        def play():
            j=rows.currentRow()
            if j<len(s["parts"]):
                path=inside(self.folder,s["parts"][j])
                if path.suffix.lower()==".mp4":
                    os.startfile(path)
        d.add("片段提示词",detail)
        d.add("本段补充",text)
        text.setEnabled(len(sizes)>1 and not s["locked"] and not pinned(s,"video"))
        text.textChanged.connect(lambda:changes.update({str(rows.currentRow()):text.toPlainText()}))
        rows.currentRowChanged.connect(switch)
        rows.setCurrentRow(0)
        redo=check("重做所选段及后续片段")
        d.add(row(button("播放此段",play),redo))
        if d.exec() and not s["locked"]:
            self.apply_parts(changes,rows.currentRow() if redo.isChecked() else None)

    def apply_parts(self,changes,redo=None):
        s=self.shot()
        if s["locked"] or (pinned(s,"video") and changes!=s.get("part_text",{})):
            return
        if redo is not None and (not s.get("approved_frame") or not s.get("frame")):
            raise ValueError("请先确认首帧")
        if changes!=s.get("part_text",{}) or redo is not None:
            if redo is not None:
                self.execute("video",[self.current],segment=(changes,redo))
            else:
                invalidate(s,False,False)
                s["part_text"]=changes
                self.changed()
