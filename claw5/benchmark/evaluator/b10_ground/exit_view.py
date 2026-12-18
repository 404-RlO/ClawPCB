"""Side-by-side local bottom copper around U17.12 after native export."""
import sys
import zipfile
import shapely as sh
from experiment import HOME,PCB,load,read,check,sha
from ground_cam import layers,features
from view import path,stroke


def panel(folder,label,dist):
    cab=sh.box(39.2,23.9,49.2,31.9)
    board=folder/'project'/PCB
    bottom,=layers(folder,['GBL'])
    patches=list(sh.get_parts(bottom))
    main=max(patches,key=lambda g:g.area)
    group=[path(bottom.intersection(cab),'#446375'),path(main.intersection(cab),'#1d847b')]
    vias,tracks=features(read(board))
    for _,n,l,a,b,w in tracks:
        if n in ('M_SCL','C_PCLK') and l==2:
            group.append(stroke(a,b,'#ff996a' if n=='M_SCL' else '#8cb7fa',w))
    for _,n,x,y in vias:
        if n=='GND' and cab.covers(sh.Point(x,y)):
            group.append(f'<circle cx="{x}" cy="{60-y}" r=".3175" fill="#ffd65a"/><circle cx="{x}" cy="{60-y}" r=".19" fill="#0c2230"/>')
    group.append('<rect x="45.60" y="32.49" width=".30" height="2" fill="none" stroke="white" stroke-width=".06" rx=".14"/>')
    return f'<section><b>{label}</b>　U17.12  {dist:.2f} mm<svg xmlns="http://www.w3.org/2000/svg" viewBox="39.2 28.1 10 8">{"".join(group)}</svg></section>'


if __name__=='__main__':
    dest=HOME/sys.argv[1]
    results=load(dest/'comparison.json')
    sections=[]
    for tag in ('V4','V5control','V5','V6'):
        root=HOME/'ground02' if tag=='V4' else dest
        data=load(root/(tag+'-slots.json'))
        check(data['board']==sha(root/tag/'project'/PCB),'board changed')
        sections.append(panel(root/tag,tag if tag!='V5control' else '仅平移 M_SCL',data['paths']['U17.12']))
    page="""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>G2 · U17.12</title>
    <style>body{background:#eaf1f1;color:#173a4a;max-width:1040px;margin:24px auto;font:16px/1.6 'Microsoft YaHei',sans-serif;padding:0 15px}
    main{display:grid;grid-template-columns:1fr 1fr;gap:18px}section{padding:13px;background:white;border-radius:10px}svg{display:block;margin-top:9px;background:#0c2230;width:100%}h1{font-size:24px}
    @media(max-width:700px){main{grid-template-columns:1fr}}</style>
    <h1>B10 · 预留地孔后，U17.12 能缩短多少？</h1>
    <p>底层 Gerber 同比例顶视。白框为顶层 U17.12 投影，青绿为底层主地，黄色为地孔。橙线为 M_SCL，蓝线为 C_PCLK。距离按顶层铜面量到最近有效接地换层点。</p>
    <main>"""+''.join(sections)+"""</main><p>对照组只移线。V5 和 V6 在让出的区域放孔。两者均保留 12 个新增地孔的预算。图中其他铜为灰蓝色，未展示顶层铜路径。</p></html>"""
    (dest/'index.html').write_text(page,encoding='utf8')
    with zipfile.ZipFile(dest/'B10-V6-research.zip','x',compression=zipfile.ZIP_DEFLATED) as z:
        for n in ('LQ14F-B10.eprj3',PCB):
            z.write(dest/'V6/project'/n,n)
