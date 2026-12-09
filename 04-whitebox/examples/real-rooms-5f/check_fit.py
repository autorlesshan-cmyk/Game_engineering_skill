# -*- coding: utf-8 -*-
"""模型墙块 与 原图墙线 的贴合度量化：每条边采样点到最近原图线段的距离。"""
import json, math
S=0.0462255
MX=lambda x:(x-90.10)/S; MY=lambda y:(y-135.0)/S
segs=[s['p'] for s in json.load(open('/tmp/plan/pdf/segs3.json')) if s['oc'] in ('oc1','oc2')]
L=[]
for p in segs:
    L.append((MX(p[0]),MY(p[1]),MX(p[2]),MY(p[3])))
def d2seg(px,pz,ax,az,bx,bz):
    dx,dz=bx-ax,bz-az
    t=0.0 if (dx==0 and dz==0) else max(0,min(1,((px-ax)*dx+(pz-az)*dz)/(dx*dx+dz*dz)))
    qx,qz=ax+t*dx,az+t*dz
    return math.hypot(px-qx,pz-qz)
def nearest(px,pz):
    return min(d2seg(px,pz,*l) for l in L)
BOXES=json.load(open('/tmp/wb/spec/boxes.json'))
res=[]
for (x0,x1,z0,z1,y0,y1,nm) in BOXES:
    if y1-y0<100:  # 极薄构件
        pass
    worst=0; samples=0; bad=[]
    for (a,b,c,d) in ((x0,z0,x1,z0),(x1,z0,x1,z1),(x1,z1,x0,z1),(x0,z1,x0,z0)):
        n=max(2,int(math.hypot(c-a,d-b)/200))
        for k in range(n+1):
            t=k/n; px,pz=a+(c-a)*t,b+(d-b)*t
            dd=nearest(px,pz); worst=max(worst,dd); samples+=1
            if dd>60: bad.append((round(px),round(pz),round(dd)))
    res.append((worst,nm,bad))
res.sort(reverse=True)
print("墙块总数", len(res))
for thr in (30,60,100,200,400):
    print(f"  四边最大偏离 <= {thr}mm 的墙块: {sum(1 for r in res if r[0]<=thr)}")
print("\n偏离最大的 12 块：")
for w,nm,bad in res[:12]:
    print(f"  {nm:22s} maxdev={w:6.0f}mm  离群点{len(bad)} {bad[:3]}")
