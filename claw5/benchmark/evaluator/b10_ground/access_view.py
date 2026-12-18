"""Offline B10 pin-by-pin comparator. Reference copper stays in local results."""
import json
import sys
import zipfile
import shapely as sh
from access import HOME, PCB, load, read, terminals, features, sha, check
from ground_cam import layers
from view import path


def scene(folder, data, tag):
    check(data['board']==sha(folder/'project'/PCB),'wrong PCB')
    top, = layers(folder,['GTL'])
    rows = read(folder/'project'/PCB)
    vias = features(rows)[0]
    added = load(folder/'changes.json')['vias']
    def dot(x,y,r,color):
        return f'<circle cx="{x}" cy="{60-y}" r="{r}" fill="{color}"/>'
    items = [path(top,'#31505c')]
    for _,n,x,y in vias:
        if n=='GND':
            items.append(dot(x,y,.39,'#68cfbe'))
    for x,y in added:
        items.append(dot(x,y,.72,'#ffd158'))
        items.append(dot(x,y,.26,'#142a36'))
    for pin,(x,y) in terminals(True, rows=rows)[0].items():
        items.append(f'<g data-pin="{pin}"><title>{pin}</title>'+dot(x,y,.38,'#ff8a73')+'</g>')
    return f'<svg id="{tag}" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 60">'+''.join(items)+'</svg>'


PAGE = """<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>B10 · 人工与 Claw5 地网</title><style>
body{margin:26px auto;padding:0 20px;max-width:1400px;background:#edf2f2;color:#132e39;font:15px/1.6 'Microsoft YaHei',sans-serif}
header{letter-spacing:2px;color:#246d70;font-weight:bold}h1{font-size:28px;margin:4px 0 12px}h2{margin:0 0 8px;font-size:18px}
article{display:grid;grid-template-columns:1.1fr 1fr;gap:16px}section{background:white;border-radius:14px;padding:16px;min-width:0}
select,input,button{font:inherit;padding:5px 8px;border:1px solid #c6d4d8;border-radius:6px;background:white;color:#153340}
button,select,tr[data-pin],g[data-pin]{cursor:pointer}svg{background:#0d212e;width:100%;border-radius:10px;display:none;margin-top:12px}
svg.on{display:block}g.hot circle{fill:white;stroke:#ff755b;stroke-width:.4;r:.85}
table{border-collapse:collapse;width:100%;font-size:14px;font-variant-numeric:tabular-nums}td,th{text-align:right;padding:7px 5px;border-bottom:1px solid #e3e9ec}
td:first-child,th:first-child{text-align:left}th{background:#f2f7f7;position:sticky;top:0}tr.hot,tr:hover{background:#dff2eb}
#rows{max-height:580px;overflow:auto}#label{margin:8px 0;background:#f3f7f6;padding:9px}small,footer{color:#476770}footer{margin-top:14px}
@media(max-width:950px){article{grid-template-columns:1fr}}
</style><header>CLAW5　/　B10　·　GROUND 02</header>
<h1>人工与自动布线的地脚换层距离</h1>
<p>从 68 个贴片地脚中心，沿顶层地铜走到最近的接地过孔或有效镀通焊盘中心。数值单位为 mm。点击焊盘或表格行定位。</p>
<article><section><h2>顶层铜面与地孔</h2>
<select id="which"><option value="V4">V4 · 主地优先</option><option value="H0">人工参考</option><option value="V1">V1 · 精简基线</option><option value="V2">V2 · 不依赖外壳</option><option value="V3">V3 · 计入外壳</option></select>
<button id="all">整板</button> <button id="near">局部</button>
SCENES
<small>灰蓝为顶层全部铜，绿色为原有地孔，黄色为新增地孔，橙色为贴片地脚。标记为便于阅读已放大。</small>
<div id="label"></div><table><thead><tr><th>方案</th><th>地孔</th><th>中位</th><th>P90</th><th>最长</th><th>超过 5 mm</th></tr></thead><tbody id="stats"></tbody></table>
</section><section><h2>逐脚对照</h2><select id="mode"><option value="slots">计入 USB 外壳接地槽</option><option value="access">排除 USB 外壳接地槽</option></select>
<input type="search" id="query" size="10" placeholder="U17 / FPC1"><p><small>依 V1 到 V4 缩短量排序。选择板图版本可在相同位置切换比较。</small></p>
<div id="rows"><table><thead><tr><th>焊盘</th><th>人工</th><th>V1</th><th>V2</th><th>V3</th><th>V4</th></tr></thead><tbody id="pins"></tbody></table></div></section></article>
<footer>几何量测使用 0.05 mm 网格，未计算电流或阻抗。各版本均为研究副本，仍有丝印冲突。V0 和 V1 的距离完全一致，图中合并显示。</footer>
<script>
const data=DATA, pos=POSITIONS, tags=['H0','V1','V2','V3','V4'], $=id=>document.getElementById(id);
let selected='FPC1.2', zoom=false;
function show(){
 const name=$('which').value,m=$('mode').value,[x,y]=pos[selected],board=$(name);
 for(const tag of tags)$(tag).classList.toggle('on',tag===name);
 board.setAttribute('viewBox',zoom?[Math.max(0,Math.min(75,x-12.5)),Math.max(0,Math.min(45,60-y-7.5)),25,15].join(' '):'0 0 100 60');
 for(const node of document.querySelectorAll('[data-pin]'))node.classList.toggle('hot',node.dataset.pin===selected);
 $('label').textContent=selected+'　'+(name==='H0'?'人工':name)+' '+data[name][m].paths[selected].toFixed(2)+' mm　·　人工 '+data.H0[m].paths[selected].toFixed(2)+' mm';
}
function render(){
 const m=$('mode').value,q=$('query').value.trim().toUpperCase(),row=(a)=>a.map(v=>'<td>'+v+'</td>').join('');
 $('stats').innerHTML=tags.map(t=>{const g=data[t][m];return '<tr>'+row([t==='H0'?'人工':t,data[t].ground,...[g.median,g.p90,g.worst].map(d=>d.toFixed(2)),g.over5])+'</tr>'}).join('');
 const gain=p=>data.V1[m].paths[p]-data.V4[m].paths[p];
 $('pins').innerHTML=Object.keys(pos).filter(p=>p.includes(q)).sort((a,b)=>gain(b)-gain(a)).map(p=>'<tr data-pin="'+p+'">'+row([p,...tags.map(t=>data[t][m].paths[p].toFixed(2))])+'</tr>').join('');
 show()
}
document.addEventListener('click',e=>{const n=e.target.closest('[data-pin]');if(n){selected=n.dataset.pin;zoom=true;show()}});
$('which').onchange=show;$('query').oninput=render;$('mode').onchange=render;
$('all').onclick=()=>{zoom=false;show()};$('near').onclick=()=>{zoom=true;show()};render();
</script></html>"""


if __name__=='__main__':
    dest=HOME/sys.argv[1]
    result=load(dest/'comparison.json')
    tags=['H0','V1','V2','V3','V4']
    scenes=''.join(scene((HOME/'ground01' if t=='V1' else dest)/t,result[t],t) for t in tags)
    (dest/'index.html').write_text(PAGE.replace('SCENES',scenes).replace('DATA',json.dumps(result))
                                  .replace('POSITIONS',json.dumps(terminals(True, rows=read(dest/'V4/project'/PCB))[0])),encoding='utf8')
    with zipfile.ZipFile(dest/'B10-V4-research.zip','x',compression=zipfile.ZIP_DEFLATED) as z:
        for name in ('LQ14F-B10.eprj3',PCB):
            z.write(dest/'V4/project'/name,name)
