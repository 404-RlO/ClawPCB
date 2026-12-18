"""Local, parallel-view routing comparison. All artwork is generated from saved boards."""
import json
import math
import sys
import zipfile
import shapely as sh
from ground_cam import layers,features
from experiment import HOME,PCB,read,load,sha,check,table,MM
from view import path,stroke


def board(folder,meta):
    file=folder/'project'/PCB
    check(sha(file)==meta['board'],'stale artwork')
    rows=read(file)
    via,tracks=features(rows)
    parts=[]
    for idx,geom in enumerate(layers(folder,['GTL','GBL'])):
        parts.append(f'<g class="cu layer{idx+1}">'+path(geom,'#314b56')+'</g>')
    for side,color in ((2,'#71bdff'),(1,'#ffab67')):
        for name,group in (('VDD','supply'),('0','return'),('GND','ground'),('MISO','signal')):
            bits=[]
            for _,net,l,a,b,w in tracks:
                if name==net and l==side:
                    bits.append(stroke(a,b,color,w))
            c=table(rows,'CANVAS')[0][1]
            for _,b in table(rows,'ARC'):
                if b['netName']!=name or b['layerId']!=side:
                    continue
                def pos(key):
                    return tuple((b[key+d]-c['origin'+d])*MM for d in 'XY')
                start,end=pos('start'),pos('end')
                ang=b['angle']
                r=math.dist(start,end)/(2*math.sin(abs(math.radians(ang))/2))
                bits.append(f'<path d="M{start[0]} {60-start[1]} A{r} {r} 0 {int(abs(ang)>180)} {int(ang<0)} {end[0]} {60-end[1]}" fill="none" stroke="{color}" stroke-width="{b["width"]*MM}"/>')
            parts.append(f'<g class="net {group} layer{side}">'+''.join(bits)+'</g>')
    for k,n,x,y in via:
        group={'VDD':'supply','0':'return','GND':'ground','MISO':'signal'}.get(n,'hidden')
        if group!='hidden':
            parts.append(f'<circle class="net {group}" cx="{x}" cy="{60-y}" r=".32" fill="#ffdc53" stroke="#041521" stroke-width=".08"/>')
    return ''.join(parts)


PAGE="""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>B10 · 布线对照</title>
<style>
body{margin:auto;max-width:1520px;padding:22px;background:#edf2f3;color:#132f40;font:15px/1.65 'Microsoft YaHei',sans-serif}
h1{font-size:26px;margin:5px 0 10px}header{letter-spacing:2px;font-weight:bold;color:#367976}
button,select{font:inherit;padding:7px 12px;border:1px solid #c5d2d9;background:white;color:inherit;border-radius:7px;margin:3px;cursor:pointer}
main{display:grid;grid-template-columns:repeat(3,1fr);gap:10px;margin:14px 0}section{background:white;border-radius:12px;padding:12px;min-width:0}
svg{display:block;width:100%;height:51vh;background:#0b1c25;margin:10px 0;border-radius:6px;touch-action:none;cursor:move}
.net,.cu{display:none}.supply .net.supply,.return .net.return,.ground .net.ground,.signal .net.signal{display:block}
.top .cu.layer1,.bottom .cu.layer2,.both .cu.layer1{display:block}.top .layer2,.bottom .layer1{display:none!important}
small{color:#4d6574}strong{color:#076452} @media(max-width:840px){main{grid-template-columns:1fr}svg{height:42vh}}</style>
<header>CLAW5　/　B10　·　GROUND 04</header><h1>同一布局下的布线对照</h1>
<select id="focus"><option value="supply">VDD 电源支路</option><option value="return">0 公共回线</option><option value="ground">地孔与地线</option><option value="signal">MISO 局部</option></select>
<select id="face"><option value="both">两面走线</option><option value="top">顶层</option><option value="bottom">底层</option></select>
<button id="reset">局部复位</button><button id="full">整板</button>
<p id="desc"></p><main></main>
<small>三幅图同步缩放和平移。橙色为顶层，蓝色为底层，黄色为选中网络的过孔。灰蓝底图是简化的实际铜面，两面模式采用顶层底图。走线长度不含铜皮和孔深。所有工程均有丝印冲突，仅供研究。</small>
<template id="maps">MAPS</template><script>
const metrics=STATS, $=x=>document.getElementById(x);
const notes={supply:'从 V12 开始的电源改法在一条 VDD 支路增加 1 个过孔。V14 保留地线分支，V12 采用等铜面精简。',return:'V11、V13 把三个重复折返改成较长斜线。V10、V12 和 V14 保留短斜线。',ground:'V7 将 12 个新增地孔重新分配。V10 至 V13 隐去了被铺铜完整覆盖的部分地线。',signal:'V8 调整了 MISO、M_C 和 LOAD。短距离平行增幅过大的候选已被排除。'};
const boxes={supply:[65,28,18,19],return:[81,13,13,42],ground:[33,27,28,29],signal:[34,7,17,17]};
const main=document.querySelector('main');
const tags=Object.keys(metrics);
function setView(view){for(const s of main.querySelectorAll('svg'))s.setAttribute('viewBox',view.join(' '))}
function reset(){setView(boxes[$('focus').value])}
for(const name of ['H0','V4','V13']){
 const host=document.createElement('section');main.append(host);let anchor;
 host.innerHTML='<select>'+tags.map(t=>'<option value="'+t+'">'+(t==='H0'?'人工参考':t)+'</option>').join('')+'</select><svg xmlns="http://www.w3.org/2000/svg"></svg><div></div>';
 const sel=host.querySelector('select'),s=host.querySelector('svg');sel.value=name;
 sel.onchange=()=>{const m=metrics[sel.value];s.replaceChildren($('maps').content.querySelector('#map'+sel.value).cloneNode(true));
 host.querySelector('div').innerHTML='<strong>'+m.bends+' 次转弯　'+m.vias+' 个过孔</strong><br>'+m.len.toFixed(2)+' mm　横竖 '+m.hv.toFixed(2)+'%<br>地脚 P90　'+m.p90.toFixed(2)+' mm　最长 '+m.worst.toFixed(2)+' mm'};
 sel.onchange();
 const pos=e=>new DOMPoint(e.clientX,e.clientY).matrixTransform(s.getScreenCTM().inverse());
 s.onwheel=e=>{e.preventDefault();let p=pos(e),v=s.viewBox.baseVal,k=e.deltaY>0?1.15:1/1.15;if(v.width*k<1||v.width*k>180)return;setView([p.x+(v.x-p.x)*k,p.y+(v.y-p.y)*k,v.width*k,v.height*k])};
 s.onpointerdown=e=>{anchor=pos(e);s.setPointerCapture(e.pointerId)};s.onlostpointercapture=()=>anchor=null;
 s.onpointermove=e=>{if(!anchor)return;const p=pos(e),v=s.viewBox.baseVal;setView([v.x+anchor.x-p.x,v.y+anchor.y-p.y,v.width,v.height])}
}
function mode(){main.className=$('focus').value+' '+$('face').value;$('desc').textContent=notes[$('focus').value]}
$('face').onchange=mode;$('focus').onchange=()=>{mode();reset()};$('reset').onclick=reset;$('full').onclick=()=>setView([0,0,100,60]);mode();reset();
</script></html>"""


if __name__=='__main__':
    dest=HOME/sys.argv[1]
    data=load(dest/'summary.json')
    old=load(HOME/'ground02/comparison.json')
    maps=[]
    stats={}
    for tag in ['H0','V4','V6',*data]:
        root=HOME/('ground02' if tag in old else 'ground03') if tag not in data else dest
        f=root/tag
        native=load(f/'saved.json')
        d=load(root/(tag+'-slots.json'))
        c=native['counts']
        stats[tag]=dict(bends=c['bends'],vias=c['vias'],len=c['total_mm'],hv=native['direction']['hv_pct'],p90=d['p90'],worst=d['worst'])
        maps.append(f'<svg id="map{tag}" xmlns="http://www.w3.org/2000/svg">'+board(f,d)+'</svg>')
    # Wrap map content in groups so the live SVG retains its coordinate system.
    maps=[s.replace('<svg ','<svg><g ',1).replace('</svg>','</g></svg>') for s in maps]
    (dest/'index.html').write_text(PAGE.replace('MAPS',''.join(maps)).replace('STATS',json.dumps(stats)),encoding='utf8')
    for tag in ('V10','V12','V13','V14'):
        with zipfile.ZipFile(dest/('B10-'+tag+'-research.zip'),'x',compression=zipfile.ZIP_DEFLATED) as z:
            for name in ('LQ14F-B10.eprj3',PCB):
                z.write(dest/tag/'project'/name,name)
