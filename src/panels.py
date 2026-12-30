"""Optional editors and settings for the remake pages."""
from collections import defaultdict
from copy import deepcopy
from pathlib import Path
import os

from PySide6.QtCore import Qt,QSize
from PySide6.QtGui import QPixmap,QPainter,QColor,QIcon
from PySide6.QtWidgets import (QWidget,QDialog,QVBoxLayout,QFormLayout,QScrollArea,QFrame,QComboBox,QLineEdit,
    QPlainTextEdit,QCheckBox,QListWidget,QListWidgetItem,QDoubleSpinBox,QSpinBox,QMessageBox,QInputDialog,QFileDialog,
    QLabel,QSizePolicy)
from media import read_img,put_img,save_json,STYLES
from widgets import label,button,combo,row,Preview
from routing import selection
from remake import (inside,uid,title,variant,affected,rebind,
                    invalidate,DIRECTOR,MOTION,pinned,render_prompt,detect,clean,ILLUSTRATIONS)

def confirm(parent,text):
    return QMessageBox.question(parent,"确认生成",text,QMessageBox.Yes|QMessageBox.No,QMessageBox.No)==QMessageBox.Yes

def check(title,value=False):
    w=QCheckBox(title)
    w.setChecked(bool(value))
    return w

def number(value,high,low=0,decimal=False):
    w=QDoubleSpinBox() if decimal else QSpinBox()
    if decimal:
        w.setDecimals(4)
    w.setRange(low,high)
    w.setValue(value)
    return w

def area(text="",h=82):
    w=QPlainTextEdit()
    w.setPlainText(text)
    w.setFixedHeight(h)
    return w

def scroll(widget):
    v=QScrollArea()
    v.setWidgetResizable(True)
    v.setFrameShape(QFrame.NoFrame)
    v.setWidget(widget)
    return v

def pick(parent,title,options):
    if not options:
        raise ValueError("没有符合条件的选项")
    val,ok=QInputDialog.getItem(parent,title,"请选择",list(options.values()),0,False)
    if ok:
        return list(options)[list(options.values()).index(val)]

def checked(items,current):
    w=QListWidget()
    for k,t in items.items():
        item=QListWidgetItem(t,w)
        item.setData(Qt.UserRole,k)
        item.setCheckState(Qt.Checked if k in current else Qt.Unchecked)
    return w

def get_checked(w):
    return [w.item(i).data(Qt.UserRole) for i in range(w.count()) if w.item(i).checkState()==Qt.Checked]

class Form(QDialog):
    def __init__(self,parent,title,action="确定",size=(690,625)):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(min(size[0],self.screen().availableGeometry().width()-40),min(size[1],self.screen().availableGeometry().height()-64))
        box=QVBoxLayout(self)
        box.addWidget(label(title,"brand"))
        body=QWidget()
        self.add=QFormLayout(body).addRow
        box.addWidget(scroll(body))
        self.actions=row(None,button("取消",self.reject),button(action,self.accept,True))
        box.addLayout(self.actions)

def camera_icon(kind,i):
    pic=QPixmap(76,44)
    pic.fill(QColor("#101420"))
    pen=QPainter(pic)
    pen.setRenderHint(QPainter.Antialiasing)
    pen.setBrush(QColor("#b39af9"))
    pen.setPen(Qt.NoPen)
    if kind=="景别":
        r=[2,4,7,10,16,25][i]
        pen.drawRoundedRect(38-2*r,6+2*r,r*4,8*r,r,r)
        pen.drawEllipse(38-r,4,r*2,r*2)
    else:
        pen.drawEllipse(31,7,14,14)
        pen.drawRoundedRect(24,22,28,24,7,7)
        pen.setBrush(QColor("#181829"))
        for x in [[34,40],[34,40],[34,40],[42],[],[34,40]][i]:
            pen.drawEllipse(x,[13,16,11,13,13,13][i],2,2)
        pen.setPen(QColor("#76e2c2"))
        pen.drawText(4,25,["→","↘","↗","→","←","◎"][i])
    pen.end()
    return QIcon(pic)

class Editors:
    def templates(self):
        from prompt_editor import PromptEditor
        d=PromptEditor(self)
        if d.exec():
            save_json(self.options_file,d.opts)
            self.opts=d.opts
            if self.p:
                self.refresh()

    def costs(self):
        d=Form(self,"任务、费用与生成参数","应用")
        fields={}
        for k,text,default,hi,lo in [("seconds","单段上限（秒）",5,30,2),("parallel","并发数",1,6,1),("repairs","每镜修复次数",1,3,1),
                                     ("limit","提示词字数上限",1300,3600,240),("text","文本或视觉 / 次",0,9999,0),
                                     ("picture","图片 / 张",0,9999,0),("second","视频 / 秒",0,9999,0)]:
            fields[k]=number(self.opts.get(k,default),hi,lo,lo==0)
            d.add(text,fields[k])
        limit=number(self.p["budget"] if self.p else self.opts.get("budget",0),1000000,0,True)
        d.add("项目估算上限（元）",limit)
        d.add(label("上限为 0 时不限。按参考价在提交前预留，失败也计入保守估算。已提交的任务仍可能计费。遇到本地生成会按可用显存降低并发。"))
        from quality import SAMPLING
        sampling=combo(SAMPLING)
        sampling.setCurrentText(self.opts.get("sampling","均衡"))
        d.add("解析与质检采样",sampling)
        d.add(label("节省每镜 3 帧，均衡最多 9 帧，精细最多 15 帧。长镜优先采样明显动作变化。图片越多，视觉模型的显存占用与按用量计费可能越高。已解析镜头需重新解析才会使用新设置。"))
        language=combo(["中文","英文"])
        language.setCurrentText(self.opts.get("language","中文"))
        polish=check("调用文本模型优化每镜提示词",self.opts.get("polish",True))
        d.add("优化语言",language)
        d.add(polish)
        if self.p:
            log=defaultdict(lambda:[0,0,0])
            for r in self.p["ledger"]:
                for k in (r["target"],r["model"]):
                    rec=log[k]
                    rec[0]+=1
                    rec[1]+=r["cost"]
                    rec[2]+=r["elapsed"]
            labels={s["id"]:f"分镜 {i+1}" for i,s in enumerate(self.p["shots"])}
            labels.update({k:title(a) for k,a in self.p["assets"].items()})
            d.add(label(f"共 {len(self.p['ledger'])} 次记录   ·   预留 ¥{sum(r['cost'] for r in self.p['ledger']):.3f}","heading"))
            stats=area("\n".join(f"{labels.get(k,k)}   {v[0]} 次   ¥{v[1]:.3f}   {v[2]:.1f} 秒" for k,v in log.items()),128)
            stats.setReadOnly(True)
            d.add(stats)
        if d.exec():
            self.opts.update({k:w.value() for k,w in fields.items()},language=language.currentText(),polish=polish.isChecked(),sampling=sampling.currentText())
            if self.p:
                self.p["budget"]=limit.value()
                self.save()
            else:
                self.opts["budget"]=limit.value()
            save_json(self.options_file,self.opts)
            self.refresh()

    def script_editor(self):
        p=self.p
        d=Form(self,"剧本与人物关系","保存",(800,730))
        fields={}
        for k,name,h in [("summary","故事大纲",86),("relations","人物关系",86),("script","分场剧本",196)]:
            fields[k]=area(p[k],h)
            d.add(name,fields[k])
        d.add(label("剧本文本可独立校订。用下方改写同步更新分镜描述和对白，原声保持原样，改词后请在剪映重新配音。"))
        request=area("",66)
        d.add("AI 改写要求",request)
        allow=check("本次允许修改对白文字（原声不变，需另行配音）")
        d.add(allow)
        if p.get("script_alerts"):
            d.add(label("上次改写提示\n"+"\n".join(p["script_alerts"])))
        d.add(label("填写改写要求再保存会调用模型，按全片范围执行，跳过锁定镜头。"))
        if d.exec():
            for k,w in fields.items():
                p[k]=w.toPlainText()
            self.save()
            if request.toPlainText().strip():
                self.execute("rewrite",[i for i,s in enumerate(p["shots"]) if not s["locked"]],request=request.toPlainText(),allow_dialog=allow.isChecked())

    def picture(self,path,size=140):
        w=Preview("待生成")
        w.setObjectName("monitor")
        w.setMinimumHeight(size)
        w.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Expanding)
        w.setAlignment(Qt.AlignCenter)
        if path and path.is_file():
            w.show_image(read_img(path))
        return w

    def apply_asset(self,k,new,scope,update=True,indices=None):
        p=self.p
        rows=affected(p,[k])
        if indices is None:
            indices=[rows,[self.current],self.selected_rows(),[]][scope]
        indices=[i for i in indices if i in rows and not p["shots"][i]["locked"]]
        if scope in (1,2) and not indices:
            raise ValueError("所选镜头没有引用该资产或已锁定")
        if update and indices and not self.impact(indices):
            return False
        if not scope and update and len(indices)<len(rows):
            if not indices:
                raise ValueError("关联镜头全部锁定，请先解锁或新建版本")
            scope=2
        if scope:
            key=uid()
            if new["version"]==p["assets"][k]["version"]:
                new["version"]+=" · "+key[:4]
            p["assets"][key]=new
            rebind(p,k,key,indices)
            self.focus_art(key)
        else:
            p["assets"][k]=new
            if update:
                for i in indices:
                    invalidate(p["shots"][i])
        self.drafts.pop(k,None)
        if update:
            self.p["art_queue"]=[j for j in self.p.get("art_queue",[]) if j["key"]!=k]
            self.changed()
        else:
            self.save()
            self.refresh()
        return True

    def manage_asset(self,op):
        k=self.asset_key()
        p=self.p
        a=p["assets"][k]
        if op!="收藏" and not self.ready([k]):
            return
        rows=affected(p,[k])
        if op=="服装库":
            if a["kind"]!="人物":
                raise ValueError("请选择人物")
            clothes=self.opts.setdefault("outfits",{})
            item=pick(self,"服装库",{"add":"＋ 从当前人物保存服装描述",**{n:t[:48] for n,t in clothes.items()}})
            if item=="add":
                val,ok=QInputDialog.getMultiLineText(self,"新服装","服装、饰品和颜色（移除不属于服装的描述）",a.get("details",{}).get("服装") or a["replace"] or a["desc"])
                if ok and val.strip():
                    clothes[uid()]=val.strip()
                    save_json(self.options_file,self.opts)
            elif item:
                new=variant(a,"换装 "+item[:4])
                new.setdefault("details",{})["服装"]=clothes[item]
                self.apply_asset(k,new,3)
            return
        if op=="收藏":
            a["favorite"]=not a.get("favorite")
            self.save()
            self.assets_changed()
            return
        elif a["locked"] and op not in ("新版本","拆分"):
            raise ValueError("请先解除素材锁定")
        elif op in ("新版本","拆分"):
            val,ok=QInputDialog.getText(self,op,"版本名，如夜晚、受伤装、少年时期")
            if not ok or not val.strip():
                return
            new=variant(a,val)
            if op=="拆分":
                new["identity"]=uid()
                new["name"]=val
                chosen=self.pick_shots(rows,"选择拆分到新身份的镜头")
                if chosen:
                    self.apply_asset(k,new,2,indices=chosen)
                return
            self.apply_asset(k,new,3)
            return
        elif op in ("合并","删除"):
            other=None
            if op=="合并":
                other=pick(self,"合并到",{v:title(b)+" · "+v[:4] for v,b in p["assets"].items() if b["kind"]==a["kind"] and k!=v})
                if not other:
                    return
            if other and any(any(v!=k and v!=other and p["assets"][v]["identity"]==p["assets"][other]["identity"] for v in p["shots"][i]["assets"]) for i in rows):
                raise ValueError("合并将使同一分镜出现同一身份的两个版本，请先调整关联。")
            if any(p["shots"][i]["locked"] for i in rows):
                raise ValueError("请先解锁引用该资产的镜头")
            if not confirm(self,f"{op}该素材将影响 {len(rows)} 镜，继续吗？"):
                return
            rebind(p,k,other,rows)
            del p["assets"][k]
            self.drafts.pop(k,None)
            p["art_queue"]=[j for j in p.get("art_queue",[]) if j["key"]!=k]
        self.changed()


    def library(self,key):
        root=self.root/"projects"/"_library"
        root.mkdir(parents=True,exist_ok=True)
        if key:
            a=self.p["assets"][key]
            if not a["file"]:
                raise ValueError("请先确认定稿")
            k=uid()
            put_img(root/(k+".jpg"),read_img(inside(self.folder,a["file"])))
            if a["face"]:
                put_img(root/(k+"_face.jpg"),read_img(inside(self.folder,a["face"])))
            save_json(root/(k+".json"),{n:a[n] for n in ("name","kind","version","desc","replace","owner","prompt","tags","details") if n in a})
            self.status.setText("已保存到本机个人库")

    def advanced(self):
        s=self.shot()
        d=Form(self,"分镜导演   /   当前镜头","应用",(810,750))
        d.add(label("原镜头   "+s["action"]+"  "+s.get("emotion","")+"  "+s.get("camera","")+"\n原对白   "+s["dialog"]))
        d.add(label("镜头建议   "+s.get("suggestion","")))
        fields={}
        for name,options in {**DIRECTOR,"站位与持握":[]}.items():
            w=combo(["",*options])
            if name in ("景别","机位"):
                w.setIconSize(QSize(68,40))
                for i in range(len(options)):
                    w.setItemIcon(i+1,camera_icon(name,i))
            w.setEditable(True)
            w.setCurrentText(s["director"].get(name,""))
            d.add(name,w)
            fields[name]=w
        l=number(s["length"]/24,3600,1/24,True)
        d.add(row(label("时长（秒）"),l,button("跟随原片",lambda:l.setValue(sum(b-a for a,b in s["ranges"])/24))))
        batch=check("将修改的参数应用到批量范围（跳过已锁定镜头）")
        d.add(batch)
        prompts={}
        defaults=self.defaults(s)
        for (k,t),value in zip([("still","图片提示词"),("video","视频提示词"),("negative","负面提示词")],defaults):
            w=area(s[k] or value)
            w.setToolTip("选中文字按 Ctrl+C 复制")
            w.setReadOnly(pinned(s,k))
            prompts[k]=(w,w.toPlainText())
            d.add(t,w)
        locked=check("锁定整镜",s["locked"])
        frozen=check("锁定提示词",s["frozen"])
        motion=check("跟随原动作 · 百炼",s["motion"])
        d.add(row(frozen,locked,motion))
        end=QLineEdit(s.get("end",""))
        end.setReadOnly(True)
        def choose():
            path,_=QFileDialog.getOpenFileName(d,"选择末帧","","图片 (*.jpg *.jpeg *.png *.webp)")
            if path:
                end.setText(path)
        d.add(row(end,button("指定末帧",choose),button("移除",end.clear)))
        d.add(label("指定末帧直接替换视频的最后一帧。跟随原动作会上传对应的原片无声片段。"))
        def reset():
            for (w,_),value in zip(prompts.values(),defaults):
                w.setPlainText(value)
        def inspect():
            x=deepcopy(s)
            x.update({k:w.toPlainText() for k,(w,_) in prompts.items()})
            val=Form(d,"实际请求文本（上次生成或当前预览）")
            for k,vid in [("sent_image",False),("sent_video",True)]:
                w=area(s.get(k) or render_prompt(self.p,x,self.opts,vid),160)
                w.setReadOnly(True)
                val.add("视频" if vid else "首帧",w)
            val.exec()
        d.add(row(button("恢复提示词",reset),button("查看请求",inspect)))
        if not d.exec():
            return
        if motion.isChecked() and not selection(self.cfg,"motion")[0]:
            raise ValueError("请配置百炼动作跟随模型后再启用")
        new={k:w.toPlainText().strip() for k,(w,old) in prompts.items() if not w.isReadOnly() and w.toPlainText()!=old}
        controls={k:w.currentText() for k,w in fields.items() if w.currentText()!=s["director"].get(k,"")}
        length=round(l.value()*24)
        changed_motion=motion.isChecked()!=s["motion"]
        changed_length=length!=s["length"]
        ending=end.text()
        changed_end=ending!=s.get("end","")
        if changed_end and ending:
            name=uid()+".jpg"
            put_img(self.folder/name,read_img(Path(ending)))
            ending=name
        change_lock=locked.isChecked()!=s["locked"]
        indices=self.selected_rows() if batch.isChecked() else [self.current]
        if batch.isChecked() and not confirm(self,f"应用到 {len(indices)} 镜，未锁定的相关结果将需要更新。继续？"):
            return
        for i in indices:
            x=self.p["shots"][i]
            if x["locked"] and (locked.isChecked() or batch.isChecked()):
                continue
            edits={k:v for k,v in new.items() if not pinned(x,k)}
            if controls or changed_motion or changed_length or edits or changed_end:
                invalidate(x,bool(set(controls)-MOTION or set(edits)-{"video"}),bool(controls or changed_length))
                x.update(edits)
                x["director"].update(controls)
                if changed_length:
                    x.update(length=length,part_text={},part_rev={})
                if changed_motion:
                    x["motion"]=motion.isChecked()
                if changed_end:
                    x["end"]=ending
            if frozen.isChecked():
                for k,text in zip(prompts,self.defaults(x)):
                    if not x[k]:
                        x[k]=text
            if not batch.isChecked() or change_lock:
                x["locked"]=locked.isChecked()
            if not batch.isChecked() or frozen.isChecked():
                x["frozen"]=frozen.isChecked()
        self.changed()

    def mask_editor(self):
        d=Form(self,"参考图文字区域修复","应用到全片")
        img=read_img(self.folder/f"{self.shot()['source']}_1.jpg")
        pic=self.picture(None,230)
        d.add(pic)
        nums=[number(v,100) for v in self.p["mask"]]
        for name,w in zip(["左边界 %","上边界 %","右边界 %","下边界 %"],nums):
            d.add(name,w)
        def preview(box=None):
            if box is not None:
                for w,v in zip(nums,box):
                    w.setValue(v)
            result=clean(img,[w.value() for w in nums])
            pic.show_image(result)
        d.add(row(button("检测下方文字",lambda:preview(detect(img))),button("预览修复",preview),button("取消区域",lambda:preview([0]*4))))
        d.add(label("只处理模型参考图。自动检测是亮色区域估计，请核对边界，避免遮挡人物。已有画面需手动重绘。"))
        preview()
        if d.exec():
            box=[v.value() for v in nums]
            if any(box) and (box[0]>=box[2] or box[1]>=box[3]):
                raise ValueError("边界顺序无效")
            self.p["mask"]=box
            self.save()

