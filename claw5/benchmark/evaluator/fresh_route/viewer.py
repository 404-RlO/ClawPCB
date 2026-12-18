"""Offline paired route views. Historical projects are read only by this post-run viewer."""
import argparse,json,re
from validate import HOME,HERE,PCB,features,read,sha,load,check
from ground_cam import topology,layers,sh,arc_features
import math
from view import path,stroke
import html

from pcb_channels import alignment
from pcb_fillet import curve


def lane_measurement(folder,bundle):
    board=folder/'project'/PCB
    _,tr=features(read(board))
    shift=bundle.get('shift_mm',.025)
    result=alignment(bundle,[(n,l,(p[0]-shift,p[1]),(q[0]-shift,q[1])) for _,n,l,p,q,_ in tr])
    return dict(result,board=sha(board))


def audit_comparison(before,after,bundle):
    """Read two verified batches after selection only. No changes to either PCB."""
    from pcb_transfer import compare
    from pcb_channels import compare_lanes
    left,right=[load(d/'input.json') for d in (before,after)]
    check(left['blank']==right['blank'],'different blank')
    common=['pads-only.txt','grid.txt','width.txt','computed-pairs.json']
    check(all(left['files'][k]==right['files'][k] for k in common),'different routing inputs')
    def audit(a,b):
        first,second=[lane_measurement(p,bundle) for p in (a,b)]
        board=compare(a,b)
        check(first['board']==board['base'] and second['board']==board['candidate'],'comparison lineage')
        return dict(before=first,after=second,changes=compare_lanes(first,second),board=board)
    tags=[set(load(d/'ranking.json')['candidates']) for d in (before,after)]
    probes={t:audit(before/('probe-'+t),after/('probe-'+t)) for t in sorted(tags[0]&tags[1])}
    final=audit(before/'strict',after/'strict')
    return dict(control=before.name,trial=after.name,same_candidates=tags[0]==tags[1],
                probes=probes,final=final,production_approved=False)


def pair_panel(data):
    rows=[]
    for label,sample in [('整理后',data['final']),*data['probes'].items()]:
        for pair in sample['changes']['pairs']:
            color='#a04021' if pair['regression'] else '#117065'
            names=html.escape(' / '.join(pair['pair']))
            cells=''.join(f'<td>{pair[k]:+.2f}</td>' for k in ('ordered','reverse','tight'))
            verdict='退步' if pair['regression'] else '无退步'
            rows.append(f'<tr><td>{html.escape(label)}</td><td>{names}</td>{cells}<td style="color:{color}">{verdict}</td></tr>')
    failures=len(data['final']['changes']['regressions'])
    return f"""<section><details open><summary><strong>相邻线对变化　{failures} 对退步</strong>　{html.escape(data['trial'])} 相对 {html.escape(data['control'])}</summary>
    <p>固定对照。正值表示增加，单位 mm。若同序减少、逆序增加或偏近增加，单独标出该线对。K 开头的行比较同种子草板重铺后的结果。</p>
    <table><thead><tr><th>阶段</th><th>线对</th><th>同序</th><th>逆序</th><th>偏近</th><th>判断</th></tr></thead>
    <tbody>{''.join(rows)}</tbody></table></details></section>"""


def render(f,a,bundle=None):
    check(a['board']==sha(f/'project'/PCB) and a['gerber']==sha(f/'gerber.zip'),'stale artwork')
    board_rows=read(f/'project'/PCB)
    via,tr=features(board_rows)
    arcs=list(arc_features(board_rows))
    info,plane,_=topology(f)
    g=load(f/'saved.json')
    order=[] if not bundle else [[bundle['names'][str(m['id'])] for m in b['lanes']] for b in bundle['bundles']]
    colors={n:(i,j) for i,row in enumerate(order) for j,n in enumerate(row)}
    def style(name):
        if name not in colors:return ''
        i,j=colors[name]
        return f' band band{i} member{j}'
    verified_arcs=0
    picture=[]
    for j,cu in enumerate(layers(f,['GTL','GBL'])):
        if arcs:sh.prepare(cu)
        color=['#ffa660','#6bbbf9'][j]
        picture.append(f'<g class="side s{j}"><g class="base">'+path(cu,'#334c59')+'</g>')
        gg=plane[j][0]
        if j:
            main=max(sh.get_parts(gg),key=lambda p:p.area)
            fill=path(main,'#1f786a')+path(gg.difference(main),'#995a86')
        else:fill=path(gg,'#416956')
        picture.append('<g class="ground">'+fill+'</g>')
        for _,n,l,p,q,w in tr:
            if l!=j+1:continue
            cls='g' if n=='GND' else 'p' if n=='VDD' else 'u' if n.startswith('USB_D') else 'a'
            picture.append('<g class="trace '+cls+style(n)+'"><title>'+html.escape(n)+'</title>'+stroke(p,q,color,w)+'</g>')
        for _,n,l,p,q,w,angle in arcs:
            if l!=j+1:continue
            cls='g' if n=='GND' else 'p' if n=='VDD' else 'u' if n.startswith('USB_D') else 'a'
            if abs(angle)<=180 and w>.02 and cu.covers(curve(p,q,angle).buffer(w/2-.01,quad_segs=24)):
                verified_arcs+=1
            r=math.dist(p,q)/(2*math.sin(math.radians(abs(angle)/2)))
            arc=f'M{p[0]} {60-p[1]} A{r} {r} 0 {int(abs(angle)>180)} {int(angle<0)} {q[0]} {60-q[1]}'
            picture.append(f'<g class="trace {cls}{style(n)}"><title>{html.escape(n)}</title><path d="{arc}" fill="none" stroke="{color}" stroke-width="{w}" stroke-linecap="round"/></g>')
        picture.append('</g>')
    for _,n,x,y in via:
        cls='g' if n=='GND' else 'p' if n=='VDD' else 'a'
        picture.append(f'<circle class="hole {cls}{style(n)}" cx="{x}" cy="{60-y}" r=".268" fill="#112736" stroke="#ffe08b" stroke-width=".12"><title>{html.escape(n)}</title></circle>')
    parallel=None
    if order:
        shift=bundle.get('shift_mm',.025)
        parallel=alignment(bundle,[(n,l,(p[0]-shift,p[1]),(q[0]-shift,q[1])) for _,n,l,p,q,_ in tr])
        box=sh.union_all([sh.LineString([p,q]) for _,n,l,p,q,_ in tr if n in colors]).bounds
        parallel['bounds']=[box[0]-2,60-box[3]-2,box[2]-box[0]+4,box[3]-box[1]+4]
        parallel['order']=order
        parallel['board']=a['board']
    return dict(parallel=parallel,arcs=len(arcs),arc_cam=verified_arcs,
                sweep=round(sum(abs(a[-1]) for a in arcs),3),arc_mm=g['direction']['arc_mm'],bends=g['counts']['bends'],stairs=g['stairs']['count'],via=len(via),hv=g['direction']['hv_pct'],
                p90=round(a['p90'],2),pins=a['pins']),''.join(picture)


PAGE="""<!DOCTYPE html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Claw5 · B10 从空板重新布线</title>
<style>
body{background:#eef3f4;color:#163343;max-width:1680px;margin:auto;padding:22px;font:15px/1.6 'Microsoft YaHei',sans-serif}
h1{font-size:25px;margin:0 0 6px}select,button{border:1px solid #bed0d5;padding:7px 10px;border-radius:6px;background:white;color:#173f51;font:inherit;cursor:pointer;margin:4px}
main{display:grid;grid-template-columns:1fr 1fr;gap:14px;margin:14px 0}section{background:white;border-radius:12px;min-width:0;padding:12px}
svg{display:block;background:#0b1c28;width:100%;height:55vh;touch-action:none;cursor:move;border-radius:6px}
strong{color:#007667}p{margin:5px 0}.ground,.focus,.both .base,.top .s1,.bottom .s0,.only .trace,.only .hole{display:none}
.only .base{display:block}.only:not(.usb):not(.power) .ground,.only:not(.usb):not(.power) .focus,.only:not(.usb):not(.power) .g.hole,.power .p,.usb .u{display:block}
.both .s1{opacity:.78}.only .s1{opacity:1}.only .g.hole{stroke:#e7c15a}.both .s0{opacity:.88}
@media(max-width:780px){main{grid-template-columns:1fr}svg{height:36vh}}
.bus .base{opacity:.26}.bus .trace:not(.band),.bus .hole:not(.band){display:none}
.bus .band{opacity:.2}.bus .active{opacity:1}
.bus .side.s0 .active :is(line,path){stroke-dasharray:.55 .18}
#legend{display:flex;flex-wrap:wrap;gap:5px;margin:8px 0}#legend span{padding:4px 8px;background:#102333;border-radius:4px}
</style>
<h1>Claw5　/　B10 固定布局重新布线</h1>
<p>左、右两图同步缩放。滚轮放大，拖动平移。橙线为顶层，蓝线为底层。历史板只用于事后对照。</p>
<select id="mode"><option value="both">双层走线</option><option value="top">顶层</option><option value="bottom">底层</option><option value="only">接地路径</option><option value="only power">VDD</option><option value="only usb">USB 差分线</option></select>
<select id="pin"></select><button id="all">查看整板</button><button id="local">定位地脚</button>
<select id="bank" hidden></select><div id="legend"></div><main></main><p>接地模式下绿色为底层主地铜，紫色为其他底层地铜。白点为地脚，橙、蓝路径表示到达主地铜的几何最短路，按 0.05 mm 网格估算。指标仅供研究，丝印检查未通过。</p>
<template id="images"><svg xmlns="http://www.w3.org/2000/svg">IMAGES</svg></template><script>
const stats=STATS, names=NAMES, $=id=>document.getElementById(id), main=document.querySelector('main');
const choices=names.map((s,i)=>'<option value="'+i+'">'+s+'</option>').join('');
$('pin').innerHTML=Object.keys(stats[1].pins).sort((a,b)=>stats[1].pins[b].mm-stats[1].pins[a].mm).map(p=>'<option>'+p+'</option>').join('');
function view(v){for(const s of main.querySelectorAll('svg'))s.setAttribute('viewBox',v.join(' '))}
const grouping=stats[1].parallel;
if(grouping){
 $('mode').add(new Option('总线排布','bus'));$('mode').value='bus';
 $('bank').add(new Option('全部并行子组','all'));
 grouping.order.forEach((row,i)=>$('bank').add(new Option('子组 '+(i+1)+' · '+row.length+' 条',i)));
}
function tint(i,j){return 'hsl('+((i*127+j*47+165)%360)+' 88% 72%)'}
function refresh(){
 main.className=$('mode').value;
 const bus=main.className==='bus',bank=$('bank').value;
 $('bank').hidden=!bus;$('legend').replaceChildren();
 if(bus)grouping.order.forEach((row,i)=>{
  if(bank!=='all'&&+bank!==i)return;
  row.forEach((name,j)=>{
   const tag=document.createElement('span');tag.style.color=tint(i,j);tag.textContent=name;
   $('legend').append(tag);
  });
 });
 for(const box of main.children){
 const i=box.querySelector('select').value,m=stats[i],r=m.pins[$('pin').value],g=box.querySelector('.focus');
 box.querySelector('p').innerHTML=m.bends+' 折点　'+m.arcs+' 圆弧（'+m.arc_mm.toFixed(1)+' mm，累计 '+m.sweep+'°）　'+m.stairs+' 阶梯　'+m.via+' 孔　横竖 '+m.hv+'%　地脚 P90 '+m.p90+' mm<br><strong>'+$('pin').value+'　'+r.mm.toFixed(2)+' mm</strong>';
 if(!bus)for(const node of box.querySelectorAll('.band line,.band path,.hole.band'))node.style.removeProperty('stroke');
 if(bus){
  const groups=m.parallel.order;
  let index=0,ordered=0,reverse=0,tight=0;
  groups.forEach((row,a)=>{
   const active=bank==='all'||+bank===a;
   for(let j=0;j<row.length;j++){
    for(const node of box.querySelectorAll('.band'+a+'.member'+j)){
     node.classList.toggle('active',active);
     (node.querySelector('line,path')||node).style.stroke=tint(a,j);
    }
    if(j>0){
     const p=m.parallel.pairs[index++];
     if(active){ordered+=p.ordered;reverse+=p.reverse;tight+=p.tight}
    }
   }
  });
  box.querySelector('strong').textContent='同序 '+ordered.toFixed(2)+' mm　逆序 '+reverse.toFixed(2)+' mm　偏近 '+tight.toFixed(2)+' mm';
 }
 let d='',l=0;
 for(let k=0;k<r.path.length;k++){
 const [layer,x,y]=r.path[k];if(!k||layer!==l){if(d)d+='" fill="none" stroke-width=".27"/>';l=layer;d+='<path stroke="'+(l?'#8cd5ff':'#ffa84c')+'" d="M'}else d+=' L';d+=x+','+(60-y)}
 d+='" fill="none" stroke-width=".27"/>';
 const [_,x,y]=r.path[0];g.innerHTML=d+'<circle cx="'+x+'" cy="'+(60-y)+'" r=".4" fill="white"/>';
 }}
for(const id of [0,1]){
 const box=document.createElement('section');main.append(box);
 box.innerHTML='<select>'+choices+'</select><p></p><svg xmlns="http://www.w3.org/2000/svg"></svg>';
 const sel=box.querySelector('select'),s=box.querySelector('svg');sel.value=id;
 function load(){s.replaceChildren($('images').content.querySelector('#b'+sel.value).cloneNode(true));}
 load();sel.onchange=()=>{load();refresh()};
 const coord=e=>new DOMPoint(e.clientX,e.clientY).matrixTransform(s.getScreenCTM().inverse());let pos;
 s.onwheel=e=>{e.preventDefault();const p=coord(e),v=s.viewBox.baseVal,k=e.deltaY>0?1.16:1/1.16;
 if(v.width*k>=1&&v.width*k<=180)view([p.x+(v.x-p.x)*k,p.y+(v.y-p.y)*k,v.width*k,v.height*k])};
 s.onpointerdown=e=>{pos=coord(e);s.setPointerCapture(e.pointerId)};s.onlostpointercapture=()=>pos=null;
 s.onpointermove=e=>{if(pos){const p=coord(e),v=s.viewBox.baseVal;view([v.x+pos.x-p.x,v.y+pos.y-p.y,v.width,v.height])}};
}
$('all').onclick=()=>view([-1,-1,102,62]);
$('local').onclick=$('pin').onchange=()=>{const [l,x,y]=stats[1].pins[$('pin').value].path[0];$('mode').value='only';refresh();view([x-16,60-y-12,32,24])};
$('bank').onchange=refresh;
function focusBus(){
 const a=stats.map(x=>x.parallel.bounds);
 const left=Math.min(...a.map(b=>b[0])),top=Math.min(...a.map(b=>b[1]));
 view([left,top,Math.max(...a.map(b=>b[0]+b[2]))-left,Math.max(...a.map(b=>b[1]+b[3]))-top]);
}
$('mode').onchange=()=>{refresh();if($('mode').value==='bus')focusBus();else $('all').click()};
refresh();if(grouping)focusBus();else $('all').click();
</script></html>"""

def progress(report,batch):
    columns={'bends':'转弯','stairs':'短阶梯','short_between_bends':'两弯间短段','p90_mm':'GND 路径 P90 (mm)',
             'worst_mm':'最远 GND (mm)','vias':'过孔','total_mm':'总长 (mm)','segments':'线段','short':'短段',
             'via_short':'过孔附近短段','hv_pct':'横竖比例 (%)','long_count':'长斜线','long_mm':'长斜线总长 (mm)',
             'oblique_mm':'斜线总长 (mm)','longest_mm':'最长斜线 (mm)','excess_1mm':'斜线超出 1 mm 总量 (mm)'}
    layers={'all':'全板','top':'顶层','bottom':'底层','':'全板'}
    rows=[]
    for c in sorted(report['checks'],key=lambda c:c['passed']):
        layer,_,key=c['metric'].rpartition('.')
        color='#117065' if c['passed'] else '#a04021'
        label='通过' if c['passed'] else f"差 {c['gap']:.6g}"
        rows.append(f"""<tr style="color:{color}"><td>{layers[layer]} · {columns[key]}</td>
        <td>{c['actual']:.7g}</td><td>{html.escape(c['op'])} {c['limit']:.8g}</td><td>{label}</td></tr>""")
    failed=sum(not c['passed'] for c in report['checks'])
    status='布线达标' if report['state']=='TARGET_MET' else '未达标'
    return f"""<section><style>table{{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}}
    td,th{{padding:5px;text-align:right;border-bottom:1px solid #dae1e4}}td:first-child,th:first-child{{text-align:left}}</style>
    <details open><summary><strong>{html.escape(batch)} · {status}　{failed} / {len(rows)} 项数值未达标</strong>
    · 丝印 {html.escape(report['ink'])} · 未放行生产</summary>
    <p>以下固定为本批次整理后的检查值。切换上方对照图不会改动验收对象。</p>
    <table><thead><tr><th>项目</th><th>实测</th><th>目标</th><th>判定</th></tr></thead>
    <tbody>{''.join(rows)}</tbody></table></details></section>"""


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('batch')
    parser.add_argument('--reproduction',help='verify an independent return-aware build against native input')
    parser.add_argument('--compare',help='open with an independently verified prior batch on the left')
    args=parser.parse_args()
    check(re.fullmatch('[A-Za-z0-9_-]+',args.batch),'batch')
    d=HOME/args.batch
    rejected=not load(d/'strict/acceptance.json')['eligible']
    if rejected:
        check(load(d/'stop.json')['state']=='BLOCKED','unqualified board')
    items=[(d/t,d/t/'access-normal.json')for t in ('Initial','strict')]
    items.extend([(HOME/'ground05/V17',HOME/'ground05/V17/plane-normal.json'),(HOME/'ground02/H0',HOME/'ground-audit/H0.json')])
    panel=''
    if rejected or (d/'checklist.json').exists():
        from pcb_accept import evaluate
        profile=HERE.parents[1]/'constraints/LQ14F-B10-acceptance.json'
        report=evaluate(d,profile)
        if rejected:
            check('same_run_regression' in report['failed'],'wrong rejection')
        else:
            check(report==load(d/'checklist.json'),'checklist mismatch')
        control=HOME/'general03/strict'
        items.append((control,control/'access-normal.json'))
        panel=progress(report,d.name)
        if rejected:
            panel='<strong>已拒绝 · 仅供诊断。该版本有同轮退步，不能替换初版。</strong>'+panel
    if args.compare:
        check(panel and re.fullmatch('[A-Za-z0-9_-]+',args.compare) and args.compare!=args.batch,'comparison')
        prior=HOME/args.compare
        check(evaluate(prior,profile)==load(prior/'checklist.json'),'comparison checklist mismatch')
        items.append(items[0])
        items[0]=(prior/'strict',prior/'strict/access-normal.json')
    bundle=load(d/'channels.json')['joint'] if load(d/'input.json').get('joint') else None
    if args.reproduction:
        from return_map import verify_reproduction
        check(panel and re.fullmatch('[A-Za-z0-9_-]+',args.reproduction) and args.reproduction!=args.batch,'reproduction')
        replay=HOME/args.reproduction
        record=verify_reproduction(d,replay,profile)
        bundle=load(replay/'channels.json')['joint']
        (d/'reproduction.json').write_text(json.dumps(record,indent=2),encoding='utf8')
    if bundle and bundle['bundles'] and args.compare:
        delta=audit_comparison(prior,d,bundle)
        panel+=pair_panel(delta)
        (d/'comparison.json').write_text(json.dumps(delta,indent=2,ensure_ascii=False),encoding='utf8')
    stats,images=[],[]
    for i,(f,src) in enumerate(items):
        m,v=render(f,load(src),bundle)
        images.append(f'<g id="b{i}">'+v+'<g class="focus"></g></g>')
        stats.append(m)
    settings=load(d/'input.json')
    if stats[1]['arcs'] and (settings.get('return_aware') or settings.get('finish')=='tangent'):
        check(stats[1]['arc_cam']==stats[1]['arcs'],'arc missing from manufacturing copper')
        details={key:[s[key] for s in stats] for key in ['arcs','arc_cam','arc_mm','sweep','bends']}
        details.update(board=stats[1]['parallel']['board'] if stats[1]['parallel'] else sha(d/'strict/project'/PCB),
                       gerber=sha(d/'strict/gerber.zip'),index=1,radial_allowance_mm=.01)
        panel='<section><strong>布线研究版 · 圆弧单列</strong><p>相切圆弧没有尖折点，仍然改变走向。请结合圆弧数量、长度及实际走线比较。已核对本轮整理版各圆弧与制造铜面，径向留量 0.01 mm。</p></section>'+panel
    names=['新布线 · 初版','新布线 · 通用优化','历史 V17 · 专项优化','人工参考 H0']
    if panel:names.append('上轮通用版 general03')
    if args.compare:
        names.append(names[0])
        names[0]='对照 · '+args.compare
        names[1]='本轮 · '+args.batch
    if rejected:names[1]+=' · 拒绝'
    if stats[1]['arcs'] and (settings.get('return_aware') or settings.get('finish')=='tangent'):
        details['names']=names
        (d/'arc-audit.json').write_text(json.dumps(details,indent=2,ensure_ascii=False),encoding='utf8')
    page=PAGE.replace('<main></main>','<main></main>'+panel).replace('IMAGES',''.join(images)).replace('STATS',json.dumps(stats)).replace('NAMES',json.dumps(names))
    if settings.get('return_aware') or settings.get('finish')=='tangent':
        page=page.replace("$('mode').value='bus';", "$('mode').value='both';").replace('if(grouping)focusBus();',"if(grouping && $('mode').value==='bus')focusBus();")
    if bundle:
        page=page.replace('橙线为顶层，蓝线为底层。','总线模式按信号着色，顶层虚线、底层实线。其他模式以橙、蓝区分顶底层。')
        page=page.replace('接地模式下绿色', '总线统计限定共同通道内的相邻线对。同层同向轴线重叠至少 1 mm 才计入，按节距区分同序、逆序和偏近。几何并行长度不代表串扰合格。接地模式下绿色')
        (d/'bus-audit.json').write_text(json.dumps(dict(zip(names,[v['parallel'] for v in stats])),indent=2,ensure_ascii=False),encoding='utf8')
    (d/'index.html').write_text(page,encoding='utf8')
