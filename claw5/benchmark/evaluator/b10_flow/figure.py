"""Plot the actual centre lines and via coordinates of the eight camera nets."""
from pathlib import Path
from PIL import Image,ImageDraw,ImageFont
import json

import argparse
ap=argparse.ArgumentParser(description=__doc__)
ap.add_argument("root",type=Path)
ap.add_argument("seed",nargs="?",choices=["245"],default="245")
args=ap.parse_args()
root,seed=args.root,args.seed
d=json.JSONDecoder().raw_decode((root/'index.html').read_text(encoding='utf8').split('const boards=',1)[1])[0]
m=json.loads((root/'metrics.json').read_text())['scores']
im=Image.new('RGB',(3000,1920),'#0B1421')
draw=ImageDraw.Draw(im)
def label(x,y,s,size=36,color='#DCE8F6',bold=False):
    font=ImageFont.truetype('C:/Windows/Fonts/msyh'+('bd' if bold else '')+'.ttc',size)
    draw.text((x,y),s,font=font,fill=color,anchor='la')
label(76,35,'B10   /   相机数据线 D_DATA0–7',52,bold=True)
label(1788,53,'顶层',34,'#FF8171')
label(1940,53,'底层',34,'#58B8FF')
label(2080,53,'● 过孔     ▪ 同比例显示，隐藏其他网络',34,'#F9D589')
def panel(j,key,title,cy=0,scale=33,mx=44,my=20,crop=False):
    global draw,im
    w,h=924,840 if crop else 1721
    tile=Image.new('RGB',(w,h),'#142334')
    canvas=im
    im=tile
    draw=ImageDraw.Draw(im)
    x0=0
    if not crop:
        label(46,36,title,47,bold=True)
        label(46,119,'跨层交叉',32,'#A1B6CC')
        label(218,103,f"{m[key]['crossings']} 处",48,'#76ECD0',True)
        label(485,119,f"近孔   {m[key]['close_pairs']} 对",32,'#A1B6CC')
    data=d[key]
    def coord(x,y):return (round(462+scale*(x-mx)),round((420 if crop else 878)+scale*(my-y)))
    def dot(pt,r,fill):
        x,y=pt
        draw.ellipse((x-r,y-r,x+r,y+r),fill)
    nets={f'D_DATA{i}' for i in range(8)}
    for l in (2,1):
        for n,k,x,y,u,v,w,a in data['tracks']:
            if n in nets and k==l:
                assert not a
                p,q=coord(x,y),coord(u,v)
                c='#FF8171' if l==1 else '#58B8FF'
                wid=round(w*.0254*scale)
                draw.line((p,q),fill=c,width=wid)
                for pt in (p,q):dot(pt,wid//2,c)
    for ref,n,x,y,w,h,t,pad in data['pads']:
        if n in nets:
            draw.rounded_rectangle((*coord(x-w/2,y+h/2),*coord(x+w/2,y-h/2)),4,'#FFE2A0')
    vias=[v for v in data['vias'] if v[0] in nets]
    for n,x,y,w,h in vias:
        dot(coord(x,y),w*.0254*scale/2,'#F9D589')
        dot(coord(x,y),h*.0254*scale/2,'#0B1421')
    if not crop:
        label(46,1600,f"{m[key]['turns']} 弯       {m[key]['holes']} 个过孔      {m[key]['camera_mm']:.1f} mm",36,'#BDD0E3')
    canvas.paste(tile,(58+j*980,cy))
    im=canvas
    draw=ImageDraw.Draw(im)
groups=([('A'+seed,seed+'  上轮'),('D'+seed,seed+'  减少交叉'),('Reference','人工参考')])
for j,(key,title) in enumerate(groups):panel(j,key,title,147)
im.resize((1500,960),Image.Resampling.LANCZOS).save(root/('camera-'+seed+'.png'))
im=Image.new('RGB',(3000,2160),'#0B1421')
draw=ImageDraw.Draw(im)
label(60,26,'B10   /   两端扇出与跨层交叉',50,bold=True)
label(1370,42,'顶层',36,'#FF8171')
label(1540,42,'底层',36,'#58B8FF')
label(1710,42,'● 过孔      每行同尺度，局部显示',36,'#F9D589')
for j,(key,title) in enumerate(groups):
    x0=58+j*980
    for i,(end,field,scale,x,y) in enumerate([('FPC1','fpc',73,49.55,7.9),('U17','u17',64,45.4,29.65)]):
        y0=146+i*984
        label(x0+6,y0,title,42,bold=True)
        label(x0+516,y0+7,f"{end}  ·  {m[key]['fpc_hits'] if not i else m[key]['crossings']-m[key]['fpc_hits']} 交叉",35,'#76ECD0')
        panel(j,key,title,y0+86,scale,x,y,True)
im.resize((1650,1188),Image.Resampling.LANCZOS).save(root/('ends-'+seed+'.png'))
