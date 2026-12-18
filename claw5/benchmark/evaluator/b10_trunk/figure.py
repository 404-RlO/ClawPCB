"""Plot the actual centre lines and via coordinates of the eight camera nets."""
from pathlib import Path
from PIL import Image,ImageDraw,ImageFont
import json

import sys
root=Path(sys.argv[1])
seed=sys.argv[2]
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
for j,(key,title) in enumerate([('A'+seed,seed+'  上轮'),('D'+seed,seed+'  主干与扇出'),('Reference','人工参考')]):
    x0=58+j*980
    draw.rounded_rectangle((x0,147,x0+924,1868),32,'#142334')
    label(x0+46,184,title,47,bold=True)
    label(x0+46,267,'平行占比',32,'#A1B6CC')
    label(x0+218,251,f"{m[key]['bus']:.2f}%",48,'#76ECD0',True)
    label(x0+485,267,f"六线段  {m[key]['span6']:.2f} mm",32,'#A1B6CC')
    data=d[key]
    def coord(x,y):return (round(x0+448+33*(x-44)),round(365+33*(40-y)))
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
                wid=round(w*.0254*33)
                draw.line((p,q),fill=c,width=wid)
                for pt in (p,q):dot(pt,wid//2,c)
    for ref,n,x,y,w,h,t,pad in data['pads']:
        if n in nets:
            draw.rounded_rectangle((*coord(x-w/2,y+h/2),*coord(x+w/2,y-h/2)),4,'#FFE2A0')
    vias=[v for v in data['vias'] if v[0] in nets]
    for n,x,y,w,h in vias:
        dot(coord(x,y),w*.0254*16.5,'#F9D589')
        dot(coord(x,y),h*.0254*16.5,'#0B1421')
    length=sum(v for n,v in m[key]['nets_mm'].items() if n in nets)
    label(x0+46,1749,f'八线总长   {length:.1f} mm       过孔   {len(vias)}',36,'#BDD0E3')
im.resize((1500,960),Image.Resampling.LANCZOS).save(root/('camera-'+seed+'.png'))
