"""Screen alternative routing grids for reference-plane cuts before building a PCB."""
import argparse
import hashlib
from itertools import pairwise
from pathlib import Path
import json
import math
import re
import tempfile
import numpy as np
from scipy.ndimage import distance_transform_edt, label


def estimate(free,terminals,bridges,step,via_radius):
    """Predict direct connections to the largest opposite-side component.

    Free is a two-layer boolean mask. Coordinates of ports are integer cells.
    Four-way connectivity disallows diagonal shortcuts across obstructed corners.
    """
    if free.ndim!=3 or free.shape[0]!=2 or not terminals or not step>0 or via_radius<=0:
        raise ValueError('invalid grid or reference terminals')
    top,bottom=free
    for x,y in [*terminals,*bridges]:
        if not(0<=x<top.shape[1] and 0<=y<top.shape[0]):raise ValueError('port outside grid')
    components,count=label(bottom)
    if not count:raise ValueError('blocked reference layer')
    sizes=np.bincount(components.ravel())[1:]
    main=components==(np.argmax(sizes)+1)
    direct=[(x,y) for x,y in bridges if main[y,x] and top[y,x]]
    free_radius=distance_transform_edt(main & top)*step
    sites=(free_radius>=via_radius)
    for x,y in direct:sites[y,x]=True
    projected,num=label(top)
    reachable=set(projected[sites])-{0}
    contacts={projected[y,x] for x,y in direct}-{0}
    # Only the path to a direct via is credited. Explicit trees and indirect
    # bottom fragments can rescue a site at refill, hence this is advisory.
    ports=[projected[y,x] for x,y in terminals]
    distance=distance_transform_edt(~main)*step
    gaps=[round(float(distance[y,x]),4) for x,y in terminals]
    return dict(no_site=sum(int(c not in reachable) for c in ports),
                no_direct=sum(int(c not in contacts) for c in ports),
                off_plane=len(bridges)-len(direct),gap_mm=gaps,
                main_area=round(float(main.sum())*step*step,4))


def project(grid,routes,widths,reference,shape,step=.1,clearance=.2,via_radius=.32):
    """Geometry-only projector. Does not consult a board name or a past solution."""
    h,w=shape
    if min(h,w,step,clearance)<=0:raise ValueError('invalid geometry')
    free=np.ones((2,h,w),bool)
    boundary=math.ceil(clearance/step)
    free[:,:boundary]=free[:,-boundary:]=False
    free[:,:,:boundary]=free[:,:,-boundary:]=False
    masks={}
    def paint(layer,radius):
        key=layer,round(radius,5)
        if key not in masks:masks[key]=np.zeros((h,w),bool)
        return masks[key]
    def line(mask,a,b):
        n=max(abs(i-j) for i,j in zip(a,b))
        x,y=np.rint(np.linspace(a,b,n+1)).astype(int).T
        mask[np.clip(y,0,h-1),np.clip(x,0,w-1)]=True
    def cell(x,y):return (round(float(x)/step),round(float(y)/step))
    signals={}
    pins=[]
    bridges=set()
    for row in grid:
        kind,key,*data=row.split()
        if kind=='L':
            x,y,u,v=data
            line(paint(0,widths[signals[key]]/2),cell(x,y),cell(u,v))
            continue
        name,x,y,dx,dy,through,active,part=data
        signals[key]=name
        if name==reference and active=='1':
            if int(through):bridges.add(cell(x,y))
            else:pins.append(cell(x,y))
            continue
        x,y,dx,dy=map(float,(x,y,dx,dy))
        for l in range(1+int(through)):
            a,b=cell(x-dx/2,y-dy/2)
            c,d=cell(x+dx/2,y+dy/2)
            paint(l,0)[max(0,b):d+1,max(0,a):c+1]=True
    for row in routes:
        if not row.strip():continue
        name,*points=row.split()
        for (x,y,l),(u,v,m) in pairwise(tuple(map(int,p.split(','))) for p in points):
            if not (l in (1,2) and m in (1,2) and 0<=min(x,u)<=max(x,u)<w and 0<=min(y,v)<=max(y,v)<h):
                raise ValueError('route outside grid')
            if l!=m:
                if (x,y)!=(u,v):raise ValueError('nonvertical transition')
                if name==reference:bridges.add((x,y))
                else:
                    for layer in range(2):paint(layer,via_radius)[y,x]=True
            elif name!=reference:
                line(paint(l-1,widths[name]/2),(x,y),(u,v))
    for (layer,radius),image in masks.items():
        free[layer]&=distance_transform_edt(np.asarray(image)==0)*step>radius+clearance
    return estimate(free,pins,bridges,step,via_radius)


def regressions(before,after):
    if len(before['gap_mm'])!=len(after['gap_mm']):raise ValueError('different port sets')
    issues=[k for k in ('no_site','no_direct','off_plane') if after[k]>before[k]]
    if any(b>a+1e-6 for a,b in zip(before['gap_mm'],after['gap_mm'])):issues.append('port gap')
    if after['main_area']<before['main_area']:issues.append('main area')
    return issues


def screen(folder,files,shape,reference):
    grid=(folder/'grid.txt').read_text().splitlines()
    ids={s[1]:s[2] for row in grid if (s:=row.split())[0]=='P' and s[1]!='-1'}
    widths={ids[k]:float(w)*.0254 for k,w in map(str.split,(folder/'width.txt').read_text().splitlines())}
    return [project(grid,f.read_text().splitlines(),widths,reference,shape) for f in files]


def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def load(p):return json.loads(p.read_text(encoding='utf8'))
def check(ok,msg):
    if not ok:raise ValueError(msg)


def _initial(root,seed):
    """The via cost is recorded by the solver, not in the pre-routing manifest."""
    runs=[r for p in root.glob(f'runY{seed}*.json') if (r:=load(p)).get('seed')==seed and 'via' in r]
    check(len(runs)==1 and runs[0]['status']==0,'missing or ambiguous negotiation run')
    settings={k:runs[0][k] for k in ('seed','price','cap','via')}
    check(all(type(v) is int and v>0 for v in settings.values()),'invalid negotiation settings')
    key=''.join(map(str,settings.values()))
    check(runs[0]==load(root/f'runY{key}.json') and
          '0 nets 0 conflicts' in (root/f'logY{key}.txt').read_text().splitlines()[-1],
          'initial negotiation failed')
    return dict(settings,raw=digest(root/f'rY{key}.txt'),warm=digest(root/f'warm{seed}.txt'),
                dispatch_start=digest(root/f'warmm{seed}.txt'))


def _dispatch(root,tag,selection,chosen):
    """The first selection precedes the atomic dispatch. Check both decisions."""
    if __package__:
        from . import co_plan
    else:
        import co_plan
    from pcb_channels import alignment,lost_pairs
    alternative=root/(tag+'-dispatch.txt')
    plan=load(root/'channels.json')['joint']
    paths=[chosen,alternative]
    lanes=[alignment(plan,co_plan.tracks(path)) for path in paths]
    models=screen(root,paths,(601,1001),load(root/'rules.electrical.json')['ground'])
    bad=lost_pairs(*lanes)
    issues=regressions(*models)
    accepted=not (bad or issues) and digest(chosen)!=digest(alternative)
    expected=dict(original=digest(chosen),proposed=digest(alternative),alignment=lanes,
                  plane=models,regressions=bad,plane_issues=issues,accepted=accepted)
    check(expected==load(root/(tag+'-negotiation.json')),'dispatch decision drift')
    prior=root/(tag+'-original.txt')
    check(prior.exists()==accepted and (not accepted or digest(prior)==selection['chosen']),
          'dispatch rollback mismatch')
    check(digest(root/f"rY{selection['seed']}.txt")==digest(paths[int(accepted)]),
          'different dispatched route')
    check('0 nets 0 conflicts' in alternative.with_suffix('.log').read_text().splitlines()[-1],
          'dispatch failed')
    return expected


def _exchange(root,tag,source,binding,required):
    """Check the recorded exchange, including a rejected or empty proposal."""
    work=root/(tag+'-exchange')
    if not required and not work.exists():
        return source,None
    decision=load(work/'decision.json')
    check(decision['binding']==dict(binding,board=source),'exchange parent drift')
    if decision['changes']:
        check(digest(work/'candidate.epcb2')==decision['candidate'],'changed exchange trial')
    if decision['accepted']:
        check(decision['changes'] and digest(work/'original.epcb2')==source,'wrong exchange source')
        from pcb_channels import lost_pairs
        check(not lost_pairs(decision['before'],decision['after']) and
              decision['after']['ordered']>decision['before']['ordered'],'invalid exchange')
        return decision['candidate'],decision
    return source,decision


def _module_finish(root,tag,profile,binding):
    stages=root/(tag+'-modules')
    result=load(stages/'selection.json')
    check(result['profile']==digest(profile),'changed acceptance profile')
    name=result['stage']
    if name=='PCB.epcb2':
        check(result['source']==result['selected'],'wrong unmodified source')
    else:
        check(Path(name).name==name and digest(stages/name)==result['selected'] and
              digest(stages/'original.epcb2')==result['source'],'wrong module stage')
        check(any(row['accepted'] and row['board']==result['selected']
                  for row in load(stages/'steps.json')),'unaccepted module stage')
    if (root/(tag+'-coverage.json')).exists():
        coverage=load(root/(tag+'-coverage.json'))
        check(coverage['trial' if coverage['selected'] else 'original']==result['source'],
              'coverage parent drift')
    # Initial coordinated batches predate the slab planner and lane exchange.
    slabs=load(root/'input.json')['co_plan'].get('obstacles')=='slabs'
    board,decision=_exchange(root,tag,result['selected'],binding,slabs)
    check(board==digest(root/tag/'pcb/PCB.epcb2')==load(root/(tag+'-quality.json'))['board_sha256'],
          'changed final module geometry')
    return dict(stages=result,exchange=decision,board=board)


def _parent(root,manifest,profile):
    """Resolve only a same-workspace resume with the original input and stop receipt."""
    prior=manifest.get('replayed_from')
    if not prior:
        return root
    check(re.fullmatch('[A-Za-z0-9_-]+',prior['batch']),'invalid resume parent')
    parent=root.parent/prior['batch']
    check(parent.resolve().parent==root.resolve().parent and parent.resolve()!=root.resolve() and
          digest(parent/'input.json')==prior['manifest'] and digest(parent/'stop.json')==prior['stop']
          and load(parent/'stop.json')['profile_sha256']==digest(profile),'changed resume parent')
    check(load(parent/'input.json')=={k:v for k,v in manifest.items() if k!='replayed_from'},
          'resume changed inputs')
    return parent


def _resume(parent,root,tag,board,profile):
    """Replay returned-plane edits against the original measured copper only."""
    if __package__:
        from . import co_plan
    else:
        import co_plan
    trial=root/tag/'pcb/PCB.epcb2'
    binding=co_plan.verify(root,trial)
    relief=root/(tag+'-relief')
    repair=decision=None
    if relief.exists():
        # No native calls or edits to either batch. Re-emit only into a scratch directory.
        from module_finish import emit,gate,geometry,lanes,limits,read,scope
        from ground_cam import topology
        from pcb_channels import lost_pairs
        from pcb_plane_relief import proposals
        from pcb_transfer import receipts
        repair=load(relief/'repair.json')
        before=relief/'original.epcb2'
        probe=parent/('probe-'+tag)
        check(digest(before)==repair['source']==board,'relief parent drift')
        _,cam,_,_=receipts(probe)
        info,planes,_=topology(probe)
        check(info['gerber']==cam['gerber']==repair['gerber']==digest(probe/'gerber.zip')
              and info['ground_components']==1 and not any(info[k] for k in ('missing','opens','shorts')),
              'changed relief copper')
        rows=read(before)
        bundle=load(root/'channels.json')['joint']
        zones=gate(root,before)['zones']
        changes=proposals(*scope(rows,geometry(before),zones),planes[1][0],2,
                          load(root/'rules.electrical.json')['ground'])
        with tempfile.TemporaryDirectory() as tmp:
            for i,(edit,via) in enumerate(changes):
                test=Path(tmp)/f'{i}.epcb2'
                emit(before,test,edit,{})
                g=geometry(test)
                if g['geometry']!='PASS' or limits(g,load(profile)) or lost_pairs(
                        lanes(rows,bundle),lanes(read(test),bundle)):
                    continue
                gate(root,test)
                check(json.loads(json.dumps([edit,via]))==[repair['changes'],repair['via']] and
                      digest(test)==repair['candidate']==digest(relief/test.name),'relief replay drift')
                break
            else:
                raise ValueError('no matching return channel')
            board,decision=_exchange(root,tag,repair['candidate'],binding,True)
            if decision['changes']:
                target=Path(tmp)/'candidate.epcb2'
                emit(test,target,decision['changes'],{})
                check(digest(target)==decision['candidate'],'changed exchange edits')
    check(board==digest(trial)==digest(root/('probe-'+tag)/'trial.epcb2')==
          load(root/(tag+'-quality.json'))['board_sha256'],'resumed CAD input mismatch')
    return dict(board=board,parent=parent.name,repair=repair,exchange=decision,
                reused_measured_copper=repair is not None)


def same_inputs(first, second, *, grid_only=False):
    """Match fresh inputs while verifying independently exported mask geometry."""
    a,b=(load(p/'input.json') for p in (first,second))
    if 'placement' not in a or 'placement' not in b:
        return a==b
    # Native exports can reorder aperture IDs and include session timestamps.
    # Verify each complete export first, then compare the resolved artwork.
    if __package__:
        from .placement_cam import verify_cam
        from scripts.pcb_accept import verify_placement
        from .validate import artwork
    else:
        from validate import artwork
        from placement_cam import verify_cam
        from pcb_accept import verify_placement
    for root,record in ((first,a),(second,b)):
        verify_placement(root,record)
        verify_cam(root)
        check(record['files'].pop('placement-cam.json')==digest(root/'placement-cam.json'),'CAM receipt drift')
        record['placement'].pop('cam')
    if grid_only and a.get('crystal_fence'):
        from pcb_crystal_place import POLISHERS, grid_equivalent
        for name in POLISHERS:
            if a['files'][name]!=b['files'][name]:
                if not grid_equivalent(first,second,name):return False
                if any(record['files'][name]!=digest(root/name) for root,record in ((first,a),(second,b))):
                    return False
                b['files'][name]=a['files'][name]
    if a!=b:return False
    return all(artwork(first/'D-template-cam'/name).equals(artwork(second/'D-template-cam'/name))
               for name in ('placement.GKO','placement.GTS','placement.GTO'))


def verify_reproduction(verified,replayed,profile):
    """Bind a fresh, pre-native reproduction to the exact trials tested by the CAD tool."""
    a,b=(load(p/'input.json') for p in (verified,replayed))
    coordinated='co_plan' in a or 'co_plan' in b
    native=verified
    if coordinated:
        if __package__:
            from . import co_plan
        else:
            import co_plan
        verified=_parent(native,a,profile)
        a=load(verified/'input.json')
        check(verified.resolve()!=replayed.resolve() and 'replayed_from' not in b and
              a.get('co_plan') and same_inputs(verified,replayed),'expected a separate matching blank-board run')
    check(b.get('return_aware') and b['joint'] and not b['early'],'wrong reproduction mode')
    for root,record in [(verified,a),(replayed,b)]:
        if 'placement' in record:
            if __package__:
                from scripts.pcb_accept import verify_placement
            else:
                from pcb_accept import verify_placement
            verify_placement(root,record)
        else:
            check(record['blank']==load(profile)['blank'] and record['preexisting_routes']==0,'wrong starting board')
        for name,value in record['files'].items():
            check(Path(name).name==name and digest(root/name)==value,'changed inputs')
    for key in ['grid.txt','pads-only.txt','width.txt','computed-pairs.json','route.c','ink-mask.bin','risk.bin']:
        check(a['files'][key]==b['files'][key],'different negotiated input')
    tags=sorted(p.name.split('-')[0] for p in replayed.glob('K*L-quality.json'))
    check(tags and tags==sorted(load(verified/'ranking.json')['candidates']),'different trial set')
    if native!=verified:
        check(tags==sorted(p.name.split('-')[0] for p in native.glob('K*L-quality.json')),
              'different resumed trials')
    summary={}
    for tag in tags:
        check(re.fullmatch(r'K[0-9]+L',tag),'invalid trial tag')
        selection=load(replayed/(tag+'-selection.json'))
        paths=[replayed/(tag+'-'+s+'.txt') for s in ['control','joint']]
        check(selection['routes']=={p.name:digest(p) for p in paths},'changed routing grid')
        base,trial=screen(replayed,paths,(601,1001),'GND')
        issues=regressions(base,trial)
        check(selection['control']==base and selection['joint']==trial and selection['issues']==issues,'screen drift')
        winner='control' if issues else 'joint'
        check(selection['selected']==winner and selection['seed']==int(tag[1:-1]),'wrong grid selected')
        chosen=paths[0 if issues else 1]
        check(digest(chosen)==selection['chosen'],'different route')
        if coordinated:
            initial=_initial(verified,selection['seed'])
            check(initial==_initial(replayed,selection['seed']),'different negotiation run')
            board=digest(replayed/tag/'pcb/PCB.epcb2')
            check(board==digest(verified/tag/'pcb/PCB.epcb2')==digest(verified/('probe-'+tag)/'trial.epcb2'),
                  'reproduction differs from CAD input')
            binding=co_plan.verify(verified,verified/tag/'pcb/PCB.epcb2')
            dispatch=_dispatch(replayed,tag,selection,chosen)
            finish=_module_finish(replayed,tag,profile,binding)
            check(finish==_module_finish(verified,tag,profile,binding),'module decisions differ')
            for filename in [p.name for p in paths]+[tag+s for s in (
                    '-selection.json','-negotiation.json','-dispatch.txt','-dispatch.log')]+['rY'+tag[1:-1]+'.txt']:
                check(digest(verified/filename)==digest(replayed/filename),'dispatch records differ')
            if dispatch['accepted']:
                check(digest(verified/(tag+'-original.txt'))==selection['chosen'],'changed dispatch source')
            record=dict(selected=winner,issues=issues,board=board,initial=initial,dispatch=dispatch,finish=finish)
            if native!=verified:
                record['resume']=_resume(verified,native,tag,board,profile)
            summary[tag]=record
            continue
        check(selection['chosen']==digest(replayed/('rY'+tag[1:-1]+'.txt')),'different route')
        finish=load(replayed/(tag+'-finish.json'))
        check(finish['profile']==digest(profile),'changed acceptance profile')
        board=digest(replayed/tag/'pcb/PCB.epcb2')
        check(board==digest(verified/tag/'pcb/PCB.epcb2')==digest(verified/('probe-'+tag)/'trial.epcb2'),
              'reproduction differs from CAD input')
        check(board==finish['candidate' if finish['selected'] else 'source'],'changed final geometry')
        if finish['selected']:check(finish['source']==digest(replayed/(tag+'-straight.epcb2')),'wrong parent')
        summary[tag]=dict(selected=winner,issues=issues,board=board,finish=finish)
    return dict(verified=native.name,reproduction=replayed.name,profile=digest(profile),candidates=summary)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('grid',type=Path)
    parser.add_argument('routes',type=Path,nargs=2)
    parser.add_argument('--reference',default='GND')
    parser.add_argument('--shape',type=int,nargs=2,required=True)
    a=parser.parse_args()
    x,y=screen(a.grid,a.routes,a.shape,a.reference)
    print(json.dumps(dict(control=x,trial=y,regressions=regressions(x,y))))

