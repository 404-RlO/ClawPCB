"""B10 instrumentation only. Paint the existing nets from resolved Gerber polygons."""
from pathlib import Path
import os,sys,json,math
import numpy as np
from PIL import Image, ImageDraw, ImageFont
C5=Path(os.environ.get("CLAW5_HOME",Path(__file__).resolve().parents[3]/'claw5'))
sys.path[:0]=[str(C5/'benchmark/evaluator/b10_ground'),str(C5/'benchmark/evaluator')]
from ground_cam import read,sha,load,pads,features,PCB,sh,pinmap,topology,layers
from pcb_plane import distances,wave
def check(cond,msg):
    if not cond: raise ValueError(msg)
def copper(f):
    rows=read(f/'project'/PCB)
    via,tracks=features(rows)
    lands=pads(rows)
    smd={r+'.'+p:(x,y) for r,p,n,x,y,w,h,t,*_ in lands if n=='GND' and not t}
    holes=[(x,y) for _,n,x,y in via if n=='GND']
    plated=[(r,(x,y)) for r,p,n,x,y,w,h,t,kind,dw,dh in lands if t and n=='GND' and min(max(w,h)-max(dw,dh),min(w,h)-min(dw,dh))>.05]
    check(len(smd)==68,'B10 SMD count')
    info,planes,_=topology(f)
    check(json.loads(json.dumps(info))==load(f/'cam.json'),'stale CAM')
    check(info['nets']==108 and info['ground_components']==1 and not any(info[k] for k in ('missing','opens','shorts')),'bad CAM')
    return rows,via,tracks,lands,smd,holes,plated,[l[0] for l in planes]
def draw(data,out,name,bounds,scale=40):
    rows,via,tracks,lands,smd,holes,plated,earth=data
    x,y,X,Y=bounds
    w,h=int((X-x)*scale),int((Y-y)*scale)
    xx=np.linspace(x,X,w,endpoint=False)[None,:]
    yy=np.linspace(Y,y,h,endpoint=False)[:,None]
    main=max(sh.get_parts(earth[1]),key=lambda g:g.area)
    sh.prepare(main)
    for g in earth:sh.prepare(g)
    mask=(sh.contains_xy(earth[0],xx,yy).astype('uint8')+2*sh.contains_xy(earth[1],xx,yy)+2*sh.contains_xy(main,xx,yy))
    pal=['#101d30','#a24e33','#7655a5','#db82b8','#165c94','#24a09a']
    im=Image.fromarray(np.array([list(bytes.fromhex(s[1:])) for s in pal],dtype=np.uint8)[mask])
    d=ImageDraw.Draw(im,'RGBA')
    font=ImageFont.truetype('C:/Windows/Fonts/arialbd.ttf',14)
    def plot(a,b):return ((a-x)*scale,(Y-b)*scale)
    for i in range(x,X+1):
        d.line((plot(i,Y),plot(i,y)),fill=(255,255,255,70 if i%5==0 else 30))
        d.text(plot(i,Y),str(i),anchor='mt',font=font)
    for j in range(y,Y+1):
        d.line((plot(x,j),plot(X,j)),fill=(255,255,255,70 if j%5==0 else 30))
        d.text(plot(x,j),str(j),anchor='lm',font=font)
    for r,p,n,a,b,u,v,t,*_ in lands:
        if not x<a<X or not y<b<Y:continue
        d.rectangle((plot(a-u/2,b+v/2),plot(a+u/2,b-v/2)),outline=(255,255,255,200 if n=='GND' else 64))
        if n=='GND' and not t:
            d.text(plot(a,b),r+'.'+p,anchor='mm',font=font,fill='white',stroke_width=2,stroke_fill='#121726')
    for _,n,a,b in via:
        if not x<a<X or not y<b<Y:continue
        d.circle(plot(a,b),.3175*scale,outline='#ffde58' if n=='GND' else '#8990a7',width=2,fill='#09131a')
    d.rectangle([0,h-23,w,h],fill='#0c1829')
    d.text((12,h-12),'GND    orange = top    blue = bottom main    teal = both/main    purple = bottom island    pink = both/island    gold = GND via',font=font,anchor='lm')
    im.save(out/(name+'.png'))
if __name__=='__main__':
    f=Path(sys.argv[1])
    out=Path(sys.argv[2]);out.mkdir(exist_ok=True)
    data=copper(f)
    for name,bounds,s in [('core',(36,20,65,45),48),('north',(21,39,66,60),34),('south',(40,0,67,25),46),('board',(0,0,100,60),16)]:
        draw(data,out,name,bounds,s)
