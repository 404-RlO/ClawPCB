"""Local, evidence-bound refinement of routed B10 copies."""
import argparse,hashlib,shutil,json,re
from validate import HOME,PCB,check_initial,evidence,geometry,load,save,sha,read,table,check
from branches import inputs
from ground_cam import sh,features,arc_features,topology
from experiment import MM
from pcb_sweep import optimize,windows
from pcb_transfer import receipts,compare_verified
from pcb_accept import metrics

def emit(src,dest,changes,moves):
    rows=read(src)
    canvas=table(rows,'CANVAS')[0][1]
    def xy(p):return [round(canvas['origin'+k]+v/MM,5) for k,v in zip('XY',p)]
    raw=src.read_text(encoding='utf8')
    offset=raw.rindex('{"type":"DOCHEAD"')
    ticket=max(h['ticket']for h,b in rows)
    remove={key for change in changes.values() for key in change['ids']}
    output=[]
    for record in raw[offset:].splitlines():
        h,b=map(json.loads,record.removesuffix('|').split('||',1))
        kind,key=h['type'],h.get('id')
        if kind=='POURED':continue
        if kind=='VIA' and key in moves:
            check(not b['locked'],'via lock')
            b['centerX'],b['centerY']=xy(moves[key])
            output.append('||'.join(json.dumps(t,separators=(',',':'))for t in (h,b)))
        elif kind in ('LINE','ARC') and key in remove:
            check(not b['locked'],'lock')
            remove.remove(key)
            if key not in changes:continue
            for i,(_,n,l,p,q,w,r) in enumerate(changes[key]['route']):
                check(n==b['netName'] and l==b['layerId'] and abs(b['width']*MM-w)<1e-6,'scope')
                x,y=xy(p)
                a,z=xy(q)
                obj=dict(b,startX=x,startY=y,endX=a,endY=z)
                head=dict(h,type='ARC' if r else 'LINE')
                if r:obj.update(arcType='DOT',angle=r)
                else:
                    obj.pop('arcType',None)
                    obj.pop('angle',None)
                if i:
                    ticket+=1
                    head.update(ticket=ticket,id=hashlib.sha256(f'{key}-{ticket}'.encode()).hexdigest()[:16])
                    obj['zIndex']=ticket
                output.append('||'.join(json.dumps(t,separators=(',',':'))for t in (head,obj)))
        else:output.append(record.removesuffix('|'))
    check(not remove,'unknown track')
    with dest.open('x',encoding='utf8',newline='\n')as f:f.write(raw[:offset]+'|\n'.join(output))

def complexity(g,rows):
    return round(g['counts']['bends']+sum(abs(v['angle'])for _,v in table(rows,'ARC'))/45,5)

from pcb_sweep import nudge,retap,supported
from ground_cam import layers
from pcb_accept import checklist,summary
from pcb_channels import lost_pairs
import teardrops as td

PROFILE=td.PROFILE
STEPS=('corridor','cover','lanes','escape','bridge','ease','balance','ease','face','fanout','cleanup')

def proposal(rows,models,cover,bundle,avoid,old,mode):
    tracks,objects=inputs(rows)
    objects=[o for o in objects if o[2]!='arc']
    edges=[(*t,0) for t in tracks]+list(arc_features(rows))
    fixed={n for pair in old['match_groups'] for n in pair['nets']}
    fixed.update(b['netName']for kind in ('LINE','ARC','VIA') for k,b in table(rows,kind) if b['locked'])
    guard=windows(models.values())
    diam=dict(table(rows,'VIA'))
    via=[(*v,diam[v[0]]['viaDiameter']*MM/2) for v in features(rows)[0]]
    moves={}
    shift=bundle.get('shift_mm',.025)
    if mode in ('lanes','balance'):
        changes,moves,_=retap(edges,objects,fixed,guard,'GND',bundle,via,avoid,shift=shift,
                              phase='corridor' if mode=='lanes' else 'balance')
    elif mode=='cleanup':
        from pcb_cleanup import simplify
        pours={v['layerId'] for _,v in table(rows,'POUR') if v.get('netName')=='GND'}
        changes=simplify(edges,objects,fixed,'GND',guard,gap=.18,via_gap=.207,margin=.32,pour_layers=pours)
    elif mode=='fanout':
        from pcb_fanout_style import fanouts
        changes=fanouts(edges,objects,fixed,guard,'GND',gap=.18,via_gap=.207,margin=.32,bundle=bundle,shift=shift)
    elif mode=='face':
        from pcb_sweep import face_entries
        changes=face_entries(edges,objects,fixed,guard,'GND',bundle)
    elif mode in ('cover','bridge'):
        changes=supported(edges,objects,cover,guard,'GND',trim=mode=='bridge') if 'GND' not in fixed else {}
    else:
        changes,_=optimize(edges,objects,fixed,cover,guard,'GND',bundle,shift=shift,phase=mode)
        if mode=='corridor' and 'GND' not in fixed:
            moves=nudge(via,edges,objects,'GND',list(models.values()),set(diam))
    return changes,moves

def make_probe(root,source):
    """Isolated bare-pour measurement. Never a selectable board."""
    from experiment import run_checked
    root.mkdir()
    td.copy_inputs(source,root)
    f=root/'strip'
    shutil.copytree(source/'strict/project',f/'project')
    file=f/'project'/PCB
    rows=read(file)
    edits={k:dict(route=[],ids=[k]) for kind in ('LINE','ARC') for k,v in table(rows,kind)
           if v['netName']=='GND' and not v['locked']}
    emit(file,f/'trial.epcb2',edits,{})
    shutil.copyfile(f/'trial.epcb2',file)
    save(f/'trial.json',geometry(file))
    run_checked(f,check_initial(f))
    info=topology(f)[0]
    check(not info['shorts'] and not info['missing'] and set(info['opens'])<={'GND'},'bad control')
    print('Probe only, never eligible',info['opens'])


def resources(ref,probe,guide):
    old,_,_,models=receipts(ref)
    info,plane,_=topology(probe)
    check(not info['shorts'] and not info['missing'] and set(info['opens'])<={'GND'},'invalid pour probe')
    cover={i:sh.union_all(a).buffer(.002) for i,a in enumerate(plane,1)}
    for p in cover.values():sh.prepare(p)
    bundle=load(guide/'channels.json')['joint']
    avoid=sh.union_all(layers(ref,['GTO','GTS']))
    return models,cover,bundle,avoid,old

def generate(root,source,ref,probe,guide):
    """All search passes use the input and its bare-pour control, never a target drawing."""
    root.mkdir()
    file=source/'strict/project'/PCB
    check(load(ref/'design.json')['parent']==sha(file),'wrong pre-finish source')
    rows=read(file)
    control=read(probe/'trial.epcb2')
    for kind in ('LINE','ARC','VIA'):
        expected={k:v for k,v in table(rows,kind) if kind=='VIA' or v['netName']!='GND' or v['locked']}
        check(expected==dict(table(control,kind)),'different probe')
    resources_in=resources(ref,probe,guide)
    td.copy_inputs(source,root)
    steps=[]
    for i,mode in enumerate(STEPS,1):
        changes,moves=proposal(read(file),*resources_in,mode)
        out=root/(str(i)+'-'+mode+'.epcb2')
        emit(file,out,changes,moves)
        g=geometry(out)
        check(g['geometry']=='PASS' and g['match_groups']==resources_in[-1]['match_groups'],'geometry')
        record=dict(mode=mode,source=sha(file),output=sha(out),changes=changes,moves=moves,
                    equivalent=complexity(g,read(out)),total_mm=g['counts']['total_mm'])
        save(out.with_suffix('.json'),record)
        print(i,mode,record['equivalent'],record['total_mm'],len(changes),flush=True)
        file=out
        steps.append(record['output'])
    f=root/'strict'
    shutil.copytree(source/'strict/project',f/'project',ignore=shutil.ignore_patterns('PCB.epcb2'))
    shutil.copyfile(file,f/'project'/PCB)
    check_initial(f)
    save(root/'generation.json',dict(steps=steps,profile=sha(PROFILE),ref=sha(ref/'project'/PCB),
         probe=sha(probe/'gerber.zip'),guide=sha(guide/'channels.json'),source=sha(source/'strict/project'/PCB)))
    return f

def turns(rows):
    return sum(abs(e[-1]) for e in arc_features(rows))

def detours(rows):
    """Relative length screen for two-terminal nets. Not a shortest routable path."""
    from collections import defaultdict
    from math import dist
    from pcb_sweep import length
    from ground_cam import pads
    endpoints=defaultdict(list)
    for r,k,n,x,y,*_ in pads(rows):
        if n:endpoints[n].append((x,y))
    lengths=defaultdict(float)
    for e in features(rows)[1]:lengths[e[1]]+=dist(*e[3:5])
    for e in arc_features(rows):lengths[e[1]]+=length(e)
    return {n:round(max(0,lengths[n]-dist(*pts)),5) for n,pts in endpoints.items()
            if len(pts)==2 and lengths[n]}

def scope(before,after,fixed):
    def preserved(rows):
        return {(h['type'],h['id']):b for h,b in rows if h['type'] not in ('POURED','TEARDROP') and
                (h['type'] not in ('LINE','ARC','VIA') or b.get('locked') or b.get('netName') in fixed)}
    def drills(rows):
        return {k:{f:v for f,v in b.items() if f not in ('centerX','centerY')} for k,b in table(rows,'VIA')}
    check(preserved(before)==preserved(after) and drills(before)==drills(after),'changed protected geometry')

def signature(rows):
    # CAD assigns fresh tickets on each native refill. Compare physical objects independently.
    def record(t,b):
        return t,json.dumps({k:v for k,v in b.items() if k!='zIndex'},sort_keys=True)
    return sorted(record(t,b) for t in ('LINE','ARC','VIA') for _,b in table(rows,t))

def measure(folder,ref,bundle):
    from viewer import lane_measurement
    before=receipts(ref)
    current=receipts(folder)
    g,cam,ink,models=current
    cfg=load(PROFILE)
    rows=check_initial(folder)
    baseline=read(ref/'project'/PCB)
    trial=folder/'trial.epcb2'
    check(signature(rows)==signature(read(trial)),'native geometry drift')
    check(sha(trial)==load(folder/'trial.json')['board_sha256'],'trial')
    check(json.loads(json.dumps(geometry(folder/'project'/PCB)))==g,'geometry evidence')
    check(g['rules_sha256']==cfg['rules'] and len(g['match_groups'])==cfg['matched_pairs']
          and all(v['within_limit'] for v in g['match_groups']),'protected rules')
    stats=load(folder/'native.json')['stats']
    check(stats['sha256']==g['board_sha256'] and stats['parts']==cfg['parts']
          and stats['nets']==cam['nets']==cfg['nets'],'native coverage')
    fixed={n for pair in before[0]['match_groups'] for n in pair['nets']}
    fixed.update(b['netName'] for k in ('LINE','ARC','VIA') for _,b in table(baseline,k) if b['locked'])
    scope(baseline,rows,fixed)
    ground={k:summary(m,cfg,k) for k,m in models.items()}
    actual={**metrics(g),**ground['normal'],'equivalent':complexity(g,rows)}
    checks=checklist(actual,cfg)
    change=compare_verified(before,current)
    extra=dict(equivalent=600,total_mm=3050,stairs=8,p90_mm=9.12,worst_mm=17.90,vias=116)
    goals=[dict(metric=k,actual=actual[k],limit=v,passed=actual[k]<=v) for k,v in extra.items()]
    bad=[v['metric']for v in checks+goals if not v['passed']]
    if not change['eligible']:bad.append('reference regression')
    pair0,pair1=(lane_measurement(f,bundle)for f in (ref,folder))
    if not pair0['pairs'] or lost_pairs(pair0,pair1):bad.append('bundle regression')
    old,new=map(detours,(baseline,rows))
    check(old.keys()==new.keys(),'different two-terminal coverage')
    changes={k:round(new[k]-old[k],5) for k in old}
    return dict(state='BLOCKED' if bad else 'TARGET_MET',failed=bad,board=sha(folder/'project'/PCB),
                profile_sha256=sha(PROFILE),checks=checks,goals=goals,comparison=change,
                ground=ground,lanes=[pair0,pair1],angle_deg=turns(rows),
                detours=dict(previous=old,current=new,delta=changes),production_approved=False)

def release(root,source,ref,guide,replay,*,verify=False,run=False):
    from assess import package
    from viewer import render,PAGE
    td.run(source,ref.parent,verify_only=True)
    check(sha(guide/'channels.json')==load(guide/'input.json')['files']['channels.json'],'changed lane plan')
    bundle=load(guide/'channels.json')['joint']
    chain=load(replay/'generation.json')
    check(chain['source']==sha(source/'strict/project'/PCB) and chain['ref']==sha(ref/'project'/PCB)
          and chain['profile']==sha(PROFILE) and chain['guide']==sha(guide/'channels.json'),'replay manifest')
    phases=STEPS
    # Historical manifests support verification only. Never skip phases in new runs.
    count=len(chain['steps'])
    if verify and count in (9,10) and not (replay/f'{count+1}-{STEPS[count]}.epcb2').exists():
        phases=STEPS[:count]
    check(len(chain['steps'])==len(phases),'step count')
    for i,phase in enumerate(phases,1):
        check(chain['steps'][i-1]==sha(replay/(str(i)+'-'+phase+'.epcb2')),'changed replay')
    f=root/'strict'
    check(signature(read(replay/(str(len(phases))+'-'+phases[-1]+'.epcb2')))==signature(read(f/'trial.epcb2')),'different replay')
    strict=measure(f,ref,bundle)
    check(strict['state']=='TARGET_MET',str(strict['failed']))
    dest=root/'teardrops'
    if run:
        td.prepare(root,f,())
        evidence(dest)
    result=td.audit_finish(root,root,strict)
    report=measure(dest,ref,bundle)
    check(result['state']==report['state']=='TARGET_MET','finish regression')
    names=['上一版 · '+ref.parent.name,'联合优化 · '+root.name,'人工参考 H0']
    images=[]
    stats=[]
    for i,(folder,model) in enumerate([(ref,ref/'access-normal.json'),(dest,dest/'access-normal.json'),
                                       (HOME/'ground02/H0',HOME/'ground-audit/H0.json')]):
        m,v=render(folder,load(model),bundle)
        stats.append(m)
        images.append(f'<g id="b{i}">'+v+'<g class="focus"></g></g>')
    check(stats[1]['arc_cam']==stats[1]['arcs'],'incomplete Gerber arcs')
    report.update(arc_cam=stats[1]['arc_cam'],replay=chain,finish=result['counts'],
                  human=stats[-1]['parallel'],gerber=sha(dest/'gerber.zip'))
    def store(path,data):
        if verify:check(load(path)==json.loads(json.dumps(data)),'changed evidence '+str(path))
        else:save(path,data)
    store(root/'checklist.json',strict)
    store(dest/'checklist.json',result)
    store(root/'comparison.json',report)
    page=PAGE.replace('IMAGES',''.join(images)).replace('NAMES',json.dumps(names)).replace('STATS',json.dumps(stats))
    page=page.replace('固定布局重新布线','联合优化与人工板对照').replace("$('mode').value='bus';","$('mode').value='both';").replace('if(grouping)focusBus();',"if(grouping && $('mode').value==='bus')focusBus();")
    archive=root/('B10-'+root.name+'-teardrops.zip')
    if not verify:
        (root/'index.html').write_text(page,encoding='utf8')
        td.viewer(root,root)
    else:check(archive.exists() and (root/'index.html').read_text(encoding='utf8')==page,'missing package or stale view')
    package(dest)
    stop=dict(state=report['state'],selected=root.name+'/teardrops',archive=archive.name,archive_sha256=sha(archive),
              board=result['board'],checklist=sha(dest/'checklist.json'),comparison=sha(root/'comparison.json'),
              baseline=ref.parent.name,production_approved=False)
    store(root/'stop.json',stop)
    print(stop['state'],len(result['checks']),result['counts'],report['arc_cam'],report['angle_deg'])

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('batch')
    p.add_argument('--source',default='planeTrial01')
    p.add_argument('--baseline',default='tee01')
    p.add_argument('--probe',default='sweepProbe')
    p.add_argument('--guide',default='planeFresh01')
    p.add_argument('--replay',help='independently generated search result for local experiments')
    p.add_argument('--mode',choices=['probe','draft','run','finish','verify'],default='draft')
    args=p.parse_args()
    def folder(name):
        check(re.fullmatch('[A-Za-z0-9_-]+',name),'invalid batch')
        return HOME/name
    root,source,baseline,probe,guide=map(folder,[args.batch,args.source,args.baseline,args.probe,args.guide])
    ref=baseline/'teardrops'
    if args.mode=='probe':
        td.run(source,baseline,verify_only=True)
        make_probe(root,source)
        raise SystemExit(0)
    if args.mode in ('draft','run'):
        td.run(source,baseline,verify_only=True)
        strict=generate(root,source,ref,probe/'strip',guide)
        if args.mode=='run':evidence(strict)
    if args.mode!='draft':
        release(root,source,ref,guide,folder(args.replay) if args.replay else root,
                verify=args.mode=='verify',run=args.mode=='run')
