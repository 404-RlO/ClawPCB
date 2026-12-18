"""Create a standalone zoomable board comparison from CAM data, plus the V1 project copy."""
import html
import sys
import zipfile
import shapely as sh
from experiment import HOME, PCB, load, read, check, sha
from ground_cam import features, topology, layers


def path(g,fill):
    parts = []
    for p in sh.get_parts(g.simplify(.006)):
        if p.geom_type!='Polygon' or p.is_empty:
            continue
        for ring in [p.exterior,*p.interiors]:
            parts.append('M'+' '.join(f'{x:.3f},{60-y:.3f}' for x,y in ring.coords)+'Z')
    return f'<path fill="{fill}" fill-rule="evenodd" d="{"".join(parts)}"/>'


def stroke(a,b,color,width):
    return (f'<line x1="{a[0]}" x2="{b[0]}" y1="{60-a[1]}" y2="{60-b[1]}" '
            f'stroke="{color}" stroke-width="{width}" stroke-linecap="round"/>')


def mark(x,y,n,color):
    return (f'<g transform="translate({x} {60-y})"><circle r="1.15" fill="#071b28" stroke="{color}" '
            f'stroke-width=".2"/><text y=".42" text-anchor="middle" font-size="1.2" fill="white">{n}</text></g>')


def show(dest,tag,stats):
    folder = dest/tag
    base = dest/(tag[0]+'0')
    info,plane,other = topology(folder)
    check(info['gerber']==stats['archive'],'wrong copper')
    change = load(folder/'changes.json')
    via,tracks = features(read(base/'project'/PCB))
    items,markers = [],[]
    if tag[0]=='C':
        for idx,g in enumerate(sorted(info['groups'][1:],key=lambda g:-g['terms'][0][2]),1):
            pins = [(name,x,y) for name,x,y in g['terms'] if '.' in name]
            for name,x,y in pins:
                markers.append(mark(x,y,idx,'#ff896e'))
            label = html.escape('、'.join(name for name,_,_ in pins))
            items.append(f'<li>{label}</li>')
        for _,a,b in change['lines']:
            markers.append(stroke(a,b,'#8cffe6',.38))
        legend = '<b>红色为孤立地铜</b>，相同编号属同一块。绿色短线为本轮修补。编号按本图重排。<ol>'+''.join(items)+'</ol>'
        box = '30 5 39 54'
    else:
        legend = '黄色标出从原板移除的显式地线，绿色为保留的地线。红色标出实际损失的铜面，显示时外扩 0.12 mm。'
        box = '0 0 100 60'
    notes = {'C0':'Astra C 原样重铺','C1':'短接两处，仍有断路','V0':'V245L 原样重铺',
             'Vstrip':'清空显式地线，U14 断路','V1':'按分支精简，铜面保持','Vmin':'单线对照，铜面减少'}
    lost = sum(m['lost'] for m in stats['layers'])
    text = f"""<h2>{notes[tag]}</h2><p>原生 DRC {stats['drc']} 项　飞线 {stats['ratlines']} 条<br>
    地网 {info['ground_components']} 块　GND 孔 {stats['GND']['vias']} 个<br>
    显式地线 {stats['GND']['total_mm']:.2f} mm<br>两层铜面损失 {lost:.4f} mm²</p><p>{legend}</p>"""
    if tag.startswith('V'):
        text += '<p>两层铜面与 V0 分层比较。Vmin 为诊断组。V1 保留原有过孔和未被整段覆盖的分支。</p>'
    out = []
    for l in range(2):
        scene = [path(sh.union_all(other[l]),'#475963'),path(plane[l][0],'#176967'),
                 path(sh.union_all(plane[l][1:]),'#ff715b')]
        if tag.startswith('V'):
            for k,n,L,a,b,w in tracks:
                if n=='GND' and L==l+1:
                    scene.append(stroke(a,b,'#ffcc63' if k in change['remove'] else '#8cffe6',w))
            if lost>.00001:
                ext = ['GBL' if l else 'GTL']
                loss = layers(base,ext)[0].difference(layers(folder,ext)[0])
                scene.append(path(sh.union_all([p for p in sh.get_parts(loss) if p.area>1e-7]).buffer(.12),'#ff554c'))
        if not l:
            scene.extend(markers)
        scene.extend(f'<circle cx="{x}" cy="{60-y}" r=".19" fill="#08151e"/>' for _,_,x,y in via)
        out.append(f'<svg class="layer{l}" viewBox="{box}" data-box="{box}" xmlns="http://www.w3.org/2000/svg">{"".join(scene)}</svg>')
    return '<section data-id="'+tag+'"><main>'+''.join(out)+'</main><aside>'+text+'</aside></section>'


PAGE = """<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>B10 地网实验</title>
<style>
body{background:#f2f5f5;color:#122f39;margin:3vw auto;max-width:1340px;padding:0 16px;font:16px/1.65 "Microsoft YaHei",sans-serif}
h1{font-size:28px;margin:0}h2{font-size:19px}header{color:#447575;font-weight:600;letter-spacing:2px}
button{background:white;border:1px solid #bdd0d2;border-radius:6px;padding:9px 15px;color:#183b44;font:inherit;cursor:pointer;margin:4px 3px}
.active{background:#125650;color:white}nav{display:flex;align-items:center;flex-wrap:wrap;margin:12px 0}
section{display:none;grid-template-columns:minmax(0,1fr) 300px;background:white;border-radius:10px;overflow:hidden}
section.visible{display:grid}aside{padding:8px 23px}main{background:#071920}svg{display:block;width:100%;height:67vh;cursor:grab;touch-action:none}
.layer1,.bottom .layer0{display:none}.bottom .layer1{display:block}footer{color:#486069;font-size:14px;margin-top:12px}
@media(max-width:780px){section.visible{display:block}svg{height:56vh}}
</style><header>CLAW5　/　B10　·　GROUND 01</header><h1>地网连通与显式地线对照</h1>
<nav>BUTTONS<span style="flex:1"></span><button id="flip">切换到底层</button><button id="reset">复位</button></nav>
SCENES
<footer>滚轮缩放，拖动平移。底层按顶视投影，焊盘编号仅在顶层显示。深青色为主地，灰色为其他铜。铜面来自重开后导出的 Gerber，图形已简化。所有版本均有丝印冲突，仅供研究。</footer>
<script>
const buttons=document.querySelectorAll('[data-tag]'), sections=document.querySelectorAll('section');
for(const b of buttons)b.onclick=()=>{for(const k of buttons)k.classList.toggle('active',k===b);
for(const s of sections)s.classList.toggle('visible',s.dataset.id===b.dataset.tag)};
buttons[0].click();
document.querySelector('#flip').onclick=e=>{e.target.textContent=document.body.classList.toggle('bottom')?'切换到顶层':'切换到底层'};
document.querySelector('#reset').onclick=()=>{for(const s of document.querySelectorAll('svg'))s.setAttribute('viewBox',s.dataset.box)};
for(const s of document.querySelectorAll('svg')){
const point=e=>new DOMPoint(e.clientX,e.clientY).matrixTransform(s.getScreenCTM().inverse());
const set=a=>{for(const t of s.parentNode.children)t.setAttribute('viewBox',a.join(' '))};
let p=null;
s.onwheel=e=>{e.preventDefault();const v=s.viewBox.baseVal,k=e.deltaY>0?1.18:1/1.18,c=point(e);
if(v.width*k>155||v.width*k<2)return;set([c.x+(v.x-c.x)*k,c.y+(v.y-c.y)*k,v.width*k,v.height*k])};
s.onpointerdown=e=>{p=point(e);s.setPointerCapture(e.pointerId)};
s.onpointermove=e=>{if(!p)return;const q=point(e),v=s.viewBox.baseVal;set([v.x+p.x-q.x,v.y+p.y-q.y,v.width,v.height])};
s.onlostpointercapture=()=>{p=null}};
</script></html>"""


if __name__=='__main__':
    dest = HOME/sys.argv[1]
    runs = load(dest/'comparison.json')['runs']
    tags = ['C1','C0','V1','V0','Vmin','Vstrip']
    scenes = ''.join(show(dest,t,runs[t]) for t in tags)
    buttons = ''.join(f'<button data-tag="{t}">{t}</button>' for t in tags)
    (dest/'index.html').write_text(PAGE.replace('SCENES',scenes).replace('BUTTONS',buttons),encoding='utf8')
    with zipfile.ZipFile(dest/'B10-V1-research.zip','x',compression=zipfile.ZIP_DEFLATED) as z:
        for name in ('LQ14F-B10.eprj3',PCB):
            z.write(dest/'V1/project'/name,name)
