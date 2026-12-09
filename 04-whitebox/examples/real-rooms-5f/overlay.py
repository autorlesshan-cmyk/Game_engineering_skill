# -*- coding: utf-8 -*-
import json, sys
sys.path.insert(0,'/tmp/wb/spec')
from spec import *
from PIL import Image, ImageDraw, ImageFont
segs=json.load(open('/tmp/plan/pdf/segs3.json'))
texts=json.load(open('/tmp/plan/pdf/texts.json'))
BOXES=json.load(open('/tmp/wb/spec/boxes.json'))
F=ImageFont.truetype('/System/Library/Fonts/Songti.ttc',13)
mx=lambda x:(x-90.10)/S/1000.0; my=lambda y:(y-135.0)/S/1000.0
def render(px, x0,x1,z0,z1,out, show_probe=True):
    W=int((x1-x0)*px); H=int((z1-z0)*px)
    im=Image.new('RGB',(W,H),'white'); d=ImageDraw.Draw(im)
    P=lambda x,z:((x-x0)*px,(z1-z)*px)
    def R(a,b,c,e):
        p1=P(a,b); p2=P(c,e); return [min(p1[0],p2[0]),min(p1[1],p2[1]),max(p1[0],p2[0]),max(p1[1],p2[1])]
    # 原图墙线（浅灰）
    for s in segs:
        if s['oc'] not in ('oc1','oc2'): continue
        p=s['p']; d.line([P(mx(p[0]),my(p[1])),P(mx(p[2]),my(p[3]))],fill=(185,185,185),width=1)
    # 我的模型墙（红）
    for (bx0,bx1,bz0,bz1,by0,by1,nm) in BOXES:
        if by0>1500: continue   # 只画下段（不含过梁），避免遮挡
        d.rectangle(R(bx0/1000,bz0/1000,bx1/1000,bz1/1000),outline=(220,30,30))
    # 探测点
    if show_probe:
        for it in INTERFACES:
            if it['axis']=='x': x,z=it['at']/1000,it['line']/1000
            else: x,z=it['line']/1000,it['at']/1000
            r=90/px/1000*1000
            col=(0,150,0) if it['expect']=='pass' else (0,60,220)
            d.ellipse(R(x-0.09,z-0.09,x+0.09,z+0.09),outline=col,width=2)
            if 0.9*px<900:
                d.text(P(x+0.12,z+0.06),it['id'].replace('5F-',''),fill=col,font=F)
    # 房间名
    for (nm,rx0,rx1,rz0,rz1) in ROOMS:
        cx,cz=(rx0+rx1)/2000,(rz0+rz1)/2000
        if x0<=cx<=x1 and z0<=cz<=z1: d.text(P(cx-0.55,cz),nm,fill=(0,110,0),font=F)
    im.save(out); print(out,im.size)
render(52, -0.4, 15.3, -1.4, 22.8, '/tmp/wb/spec/overlay_full.png')
render(150, 9.9, 15.0, 6.3, 13.2, '/tmp/wb/spec/overlay_bath.png')
render(150, 1.5, 8.2, 9.2, 16.6, '/tmp/wb/spec/overlay_left.png')
