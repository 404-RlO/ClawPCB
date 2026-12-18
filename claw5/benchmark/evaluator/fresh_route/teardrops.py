"""B10 EasyEDA Pro adapter for the default, post-routing teardrop pass."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import shutil
from validate import HOME,HERE,read,table,PCB,sha,load,save,check,evidence,geometry,check_initial
from experiment import MM
from ground_cam import features,arc_features,pads,sh,layers
from pcb_transfer import receipts,compare_verified
from pcb_accept import evaluate,metrics,checklist,summary
from pcb_teardrop import Land,plan,curve
from assess import package

PROFILE=HERE.parents[1]/'constraints/LQ14F-B10-acceptance.json'


def inputs(rows,baseline,extra=(),zones=()):
    lands=[]
    objects=[]
    # One pin number may have several physical lands, each with its own native ID.
    for part,num,n,x,y,w,h,through,kind,dw,dh,key in pads(rows,with_ids=True):
        if kind=='RECT':
            shape=sh.box(x-w/2,y-h/2,x+w/2,y+h/2)
        else:
            r=min(w,h)/2
            shape=sh.LineString([(x-w/2+r,y-h/2+r),(x+w/2-r,y+h/2-r)]).buffer(r,quad_segs=48)
        for l in range(1,2+through):
            if not n or (dw>=w-.00001 and dh>=h-.00001):
                objects.append(('',l,shape))
                continue
            lands.append(Land(key,n,l,'pad',shape))
    vias,tracks=features(rows)
    via_objects=dict(table(rows,'VIA'))
    for key,n,x,y in vias:
        obj=via_objects[key]
        for l in (1,2):
            lands.append(Land(key,n,l,'via',sh.Point(x,y).buffer(obj['viaDiameter']*MM/2,quad_segs=48),obj['locked']))
    for _,n,l,a,b,w,sweep in arc_features(rows):
        objects.append((n,l,curve(a,b,sweep).buffer(w/2)))
    # B10 fixture outline and copper rules. Generic geometry receives them as inputs.
    border=sh.box(3,3,97,57).buffer(3).boundary
    objects.extend(('',l,border.buffer(.22)) for l in (1,2))
    protected={n for group in baseline[0]['match_groups'] for n in group['nets']}|set(extra)
    protected.update(json.loads(key)[1] for key,b in table(rows,'NET') if
                     b.get('differentialName') or b.get('equalLengthGroupName'))
    locked=[k for k,b in table(rows,'LINE') if b['locked']]
    # Protect the measured ground routes in each raster model, not just their exits.
    corridors={1:[],2:[]}
    from itertools import groupby
    for model in baseline[3].values():
        for pin in model['pins'].values():
            for side,run in groupby(pin['path'],key=lambda t:t[0]):
                pts=[(x,y) for _,x,y in run]
                corridors[side+1].append(sh.LineString(pts) if len(pts)>1 else sh.Point(*pts[0]))
    keepouts={l:[('GND',sh.STRtree(items),.39)] for l,items in corridors.items()}
    # A new pad flare or tee can extend beyond its legal centreline.
    for zone in zones:
        reserve=sh.STRtree([sh.Polygon(zone['area'])])
        for layer in keepouts.values():
            layer.append((zone['ground'],reserve,.002))
    return plan(tracks,lands,objects,clearance=.26,protected=protected,locked=locked,keepouts=keepouts)


def write_board(source,out,rows,records):
    """Append native compound primitives, retaining the original line/pad and via IDs."""
    canvas=table(rows,'CANVAS')[0][1]
    def xy(point):return [round(canvas['origin'+axis]+coord/MM,5) for axis,coord in zip('XY',point)]
    raw=source.read_text(encoding='utf8')
    split=raw.rindex('{"type":"DOCHEAD"')
    lines=[s.removesuffix('|') for s in raw[split:].splitlines() if json.loads(s.split('||',1)[0])['type']!='POURED']
    ticket=max(h['ticket'] for h,b in rows)
    for item in records:
        ticket+=1
        a,b,c,d=map(xy,item['points'])
        angle=round(item['sweep'],5)
        path=[*a,'L',*b,'ARC',angle,*c,'L',*d,'ARC',angle,*a]
        key=hashlib.sha256(json.dumps([item['refs'],path]).encode()).hexdigest()[:16]
        item['id']=key
        head=dict(type='TEARDROP',ticket=ticket,id=key)
        body=dict(partitionId='',netName=item['net'],layerId=item['layer'],path=path,groupId=0,
                  refs=item['refs'],locked=False)
        lines.append('||'.join(json.dumps(obj,separators=(',',':')) for obj in [head,body]))
    out.write_text(raw[:split]+'|\n'.join(lines),encoding='utf8',newline='\n')


def prepare(root,base,extra=(),zones=()):
    verified=receipts(base)
    board=base/'project'/PCB
    rows=read(board)
    check(not table(rows,'TEARDROP'),'existing teardrops must be retained')
    proposed=inputs(rows,verified,extra,zones)
    dest=root/'teardrops'
    dest.mkdir()
    shutil.copytree(base/'project',dest/'project')
    write_board(board,dest/'project'/PCB,rows,proposed['drops'])
    proposed.update(parent=sha(board),profile=sha(PROFILE),trial=sha(dest/'project'/PCB))
    save(dest/'design.json',proposed)
    print('teardrops',proposed['counts'],proposed['skipped'],flush=True)
    check(len(proposed['drops'])>0,'no applicable contacts')
    verify_scope(rows,check_initial(dest),proposed)
    return dest


def verify_scope(before,after,proposal):
    def frozen(rows):
        return {(h['type'],h['id']):b for h,b in rows if h['type'] not in ('POURED','TEARDROP')}
    check(frozen(before)==frozen(after),'change outside teardrop scope')
    actual=dict(table(after,'TEARDROP'))
    check(len(actual)==len(proposal['drops'])==len(table(after,'TEARDROP')),'teardrop count')
    for r in proposal['drops']:
        b=actual[r['id']]
        check((b['refs'],b['netName'],b['layerId'])==(r['refs'],r['net'],r['layer']),'wrong association')


def contour(item):
    a,b,c,d=item['points']
    return sh.Polygon([a,*curve(b,c,item['sweep']).coords,*curve(d,a,item['sweep']).coords])


def copper_audit(base,dest,records):
    before=layers(base,['GTL','GBL'])
    after=layers(dest,['GTL','GBL'])
    for shape in before+after:sh.prepare(shape)
    missing=[]
    gains=[]
    for item in records:
        index=item['layer']-1
        area=contour(item).buffer(-.01)
        if area.is_empty or not after[index].covers(area):
            missing.append(item['id'])
        if not before[index].covers(area):gains.append(item['id'])
    return dict(checked=len(records),uncovered=missing,new_coverage=gains,margin_mm=.01)


def audit(source,root):
    baseline=evaluate(source,PROFILE)
    check(baseline==load(source/'checklist.json') and baseline['state']=='TARGET_MET','baseline must pass')
    return audit_finish(source,root,baseline)


def audit_finish(source,root,baseline):
    """Recheck the finish against an independently verified routing result."""
    base=source/'strict'
    dest=root/'teardrops'
    proposal=load(dest/'design.json')
    trial=dest/'trial.epcb2'
    file=dest/'project'/PCB
    check(baseline['state']=='TARGET_MET','unverified route')
    if 'co_plan' in load(root/'input.json'):
        from co_plan import verify
        check(dict(verify(root,file),gerber=sha(dest/'gerber.zip'))==load(dest/'module-audit.json'),
              'module receipt mismatch')
    if 'electrical' in baseline:
        from electrical import gate
        check(load(root/'input.json')['electrical']==baseline['electrical'],'electrical profile drift')
        report=gate(root,file)
        report.update(status='CAM_PASS',gerber=sha(dest/'gerber.zip'))
        check(json.loads(json.dumps(report))==load(dest/'electrical.json'),'stale electrical finish')
    check(baseline['board']==proposal['parent']==sha(base/'project'/PCB),'changed parent')
    check(proposal['profile']==sha(PROFILE) and proposal['trial']==sha(trial),'changed trial')
    check(proposal['drops'],'missing teardrops')
    verify_scope(read(base/'project'/PCB),read(file),proposal)
    check(dict(table(read(trial),'TEARDROP'))==dict(table(read(file),'TEARDROP')),'native teardrop drift')
    before=receipts(base)
    current=receipts(dest)
    g,cam,ink,ports=current
    def measured(board):return json.loads(json.dumps(geometry(board),allow_nan=False))
    check(measured(trial)==load(dest/'trial.json') and measured(file)==g,'stale geometry')
    check(g['geometry']=='PASS' and g['rules_sha256']==before[0]['rules_sha256'],'routing rules')
    cfg=load(PROFILE)
    native=load(dest/'native.json')
    stats=native['stats']
    check(stats['sha256']==sha(file) and stats['nets']==cam['nets']==cfg['nets']
          and stats['parts']==cfg['parts'],'coverage')
    check(len(g['match_groups'])==cfg['matched_pairs'] and all(x['within_limit'] for x in g['match_groups']),'pair skew')
    change=compare_verified(before,current)
    ground={key:summary(model,cfg,key) for key,model in ports.items()}
    checks=checklist({**metrics(g),**ground['normal']},cfg)
    failures=[r['metric'] for r in checks if not r['passed']]
    if not change['eligible']:failures.append('teardrop_regression')
    coverage=copper_audit(base,dest,proposal['drops'])
    if coverage['uncovered'] or not coverage['new_coverage']:failures.append('teardrop_copper')
    return dict(state='BLOCKED' if failures else 'TARGET_MET',board=sha(file),checks=checks,failed=failures,
                profile_sha256=sha(PROFILE),ground=ground,comparison=change,coverage=coverage,
                counts=proposal['counts'],ink=ink['status'],gerber=sha(dest/'gerber.zip'),
                source=source.name,production_approved=False)


def complete(source,root):
    result=audit(source,root)
    save(root/'teardrops/checklist.json',result)
    if result['state']=='TARGET_MET':
        package(root/'teardrops')
        viewer(source,root)
    return result


def viewer(source,root):
    """Render paired copper artwork and via holes in the same coordinate frame."""
    from view import path
    dest=root/'teardrops'
    report=load(dest/'checklist.json')
    drops=load(dest/'design.json')['drops']
    check(report['state']=='TARGET_MET' and sha(dest/'project'/PCB)==report['board'],'rejected page')
    check(sha(source/'strict/project'/PCB)==report['comparison']['base'],'wrong source')
    visible=set(report['coverage']['new_coverage'])
    rows=read(dest/'project'/PCB)
    diameter={k:b['holeDiameter']*MM for k,b in table(rows,'VIA')}
    holes=''.join(f'<circle cx="{x}" cy="{60-y}" r="{diameter[k]/2}" fill="#061722"/>'
                  for k,n,x,y in features(rows)[0])
    panels=[]
    for label,folder in [('原始走线',source/'strict'),('自动泪滴',dest)]:
        base=''.join(f'<g class="side{i}">'+path(g,'#ffa765')+'</g>'
                     for i,g in enumerate(layers(folder,['GTL','GBL']),1))
        panels.append(f'<section><h3>{label}</h3><svg xmlns="http://www.w3.org/2000/svg">'+base+holes+
                      '<g class="mark"></g></svg></section>')
    choices=[]
    for d in drops:
        g=contour(d)
        choices.append([d['net'],d['layer'],d['kind'],g.centroid.x,60-g.centroid.y,
                        d['id'] in visible,path(g,'#36e2bd'),d['scale']])
    choices.sort(key=lambda row:(not row[5],row[0],row[1],row[2],row[3]))
    first=next((i for i,v in enumerate(choices) if v[5] and v[2]=='tee'),0)
    data=json.dumps(choices,ensure_ascii=True).replace('<',r'\u003c')
    page="""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Claw5 · 泪滴铜层核对</title>
<style>
body{margin:2.5vw;background:#eef3f4;font:16px/1.6 'Microsoft YaHei',sans-serif;color:#193343}
main{display:grid;grid-template-columns:1fr 1fr;gap:16px}h1{font-size:25px}h3{margin:0 0 8px}
section{background:white;border-radius:12px;padding:12px;min-width:0}svg{width:100%;height:54vh;display:block;background:#112633;border-radius:8px}
button,select,input{font:inherit;margin:4px;padding:4px;max-width:90%;border-radius:6px;border:1px solid #bdcbd0;background:white}
button{cursor:pointer}strong{color:#007d69}.mark{opacity:.85}p{margin:10px 0}
@media(max-width:740px){main{grid-template-columns:1fr}svg{height:32vh}}
</style>
<h1>Claw5　/　国赛板泪滴对照</h1>
<p>两侧均取自实际 Gerber 铜层，叠加过孔钻孔位置。橙色为同层全部铜面，包含地铜。绿色轮廓填充用于标注选中的泪滴。</p>
<input id="net" placeholder="按网络名称筛选">
<select id="kind" aria-label="连接类型"><option value="">全部类型</option><option value="tee">T 形分支</option>
<option value="pad">焊盘</option><option value="via">过孔</option></select><select id="pick" aria-label="泪滴位置"></select>
<button id="prev">上一个</button><button id="next">下一个</button>
<button id="zin">放大</button><button id="zout">缩小</button>
<label><input type="checkbox" id="color">标记选中泪滴</label>
<p id="status"></p><main>VIEWS</main>
<script>
const rows=DATA, $=id=>document.getElementById(id), pick=$('pick'), svgs=document.querySelectorAll('svg');
let span=3.6;
function show(){
 if(pick.value===''){ $('status').textContent='没有匹配的泪滴';document.querySelector('main').style.visibility='hidden';return }
 document.querySelector('main').style.visibility='visible';
 const [n,l,k,x,y,added,poly,scale]=rows[+pick.value];
 for(const svg of svgs){
  svg.querySelector('.side1').style.display=l===1?'':'none';
  svg.querySelector('.side2').style.display=l===2?'':'none';
  svg.setAttribute('viewBox',[x-span/2,y-span*.36,span,span*.72].join(' '));
 }
 svgs[1].querySelector('.mark').innerHTML=$('color').checked?poly:'';
 $('status').textContent='共 '+rows.length+' 处　当前筛选 '+pick.length+' 处　'+n+'　'+(l===1?'顶层':'底层')+'　'+(k==='tee'?'T 形分支':k==='via'?'过孔':'焊盘')+'　尺寸系数 '+scale+'　'+(added?'有新增铜面':'原有铜面已覆盖此处');
}
function update(){
 pick.replaceChildren();
 rows.forEach(([n,l,k],i)=>{if((!$('kind').value || k===$('kind').value) && n.toLowerCase().includes($('net').value.toLowerCase()))
 pick.add(new Option((i+1)+'　'+n+' · '+(l===1?'顶':'底')+' · '+(k==='tee'?'T 形分支':k==='via'?'孔':'盘'),i))});
 show();
}
$('kind').onchange=$('net').oninput=update;pick.onchange=$('color').onchange=show;
for(const [id,dir] of [['prev',-1],['next',1]])$(id).onclick=()=>{if(pick.length){pick.selectedIndex=(pick.selectedIndex+dir+pick.length)%pick.length;show()}};
$('zin').onclick=()=>{span=Math.max(.6,span/1.5);show()};
$('zout').onclick=()=>{span=Math.min(120,span*1.5);show()};
update();pick.value=FIRST;show();
</script></html>"""
    (dest/'index.html').write_text(page.replace('VIEWS',''.join(panels)).replace('FIRST',str(first)).replace('DATA',data),encoding='utf8')


def copy_inputs(source,root):
    """Bind a separate finishing run to the same layout, mask and rule evidence."""
    shutil.copyfile(source/'input.json',root/'input.json')
    meta=load(root/'input.json')
    if 'placement' in meta:
        for name in ('Blank','D-template-cam','cam-source'):
            shutil.copytree(source/name,root/name)
        shutil.copyfile(source/'placement-cam.json',root/'placement-cam.json')
    if 'electrical' in meta:
        shutil.copyfile(source/'rules.electrical.json',root/'rules.electrical.json')
    if 'crystal_fence' in meta:
        for folder in source.glob('K*L-fence'):
            (root/folder.name).mkdir()
            for name in ('unfenced.epcb2','candidate.epcb2','plan.json'):
                shutil.copyfile(folder/name,root/folder.name/name)
    if 'co_plan' in meta or 'placement' in meta:
        for name,expected in meta['files'].items():
            check(Path(name).name==name,'unsafe manifest path')
            if not (root/name).exists():
                shutil.copyfile(source/name,root/name)
            check(sha(root/name)==expected,'changed input '+name)


def run(source,root,*,extra=(),verify_only=False):
    baseline=evaluate(source,PROFILE)
    check(baseline==load(source/'checklist.json') and baseline['state']=='TARGET_MET','baseline must pass')
    if verify_only:
        result=audit(source,root)
        check(result==load(root/'teardrops/checklist.json'),'stale finish')
        return result
    if source!=root:
        root.mkdir()
        copy_inputs(source,root)
    zones=()
    if 'electrical' in load(root/'input.json'):
        from electrical import gate
        zones=gate(root,source/'strict'/'project'/PCB)['zones']
        extra=tuple(extra)+tuple(n for z in zones for n in z['nets'])
    dest=prepare(root,source/'strict',extra,zones)
    evidence(dest)
    return complete(source,root)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('source',help='verified strict batch')
    p.add_argument('name',help='new output batch, or the current batch for the pipeline')
    p.add_argument('--protect',action='append',default=[],help='additional sensitive net (repeatable)')
    p.add_argument('--verify',action='store_true',help='recompute and verify an existing result read-only')
    args=p.parse_args()
    check(all(re.fullmatch('[A-Za-z0-9_-]+',s) for s in (args.source,args.name)),'path')
    result=run(HOME/args.source,HOME/args.name,extra=args.protect,verify_only=args.verify)
    print(result['state'],result['counts'],result['failed'],flush=True)
    raise SystemExit(0 if result['state']=='TARGET_MET' else 2)
