"""Jointly choose landing sites for unlocked ground stitches from a measured refill."""
from validate import HOME,PCB,check,load,save,sha,read,table,features,sh,HERE
from ground_cam import pads,arc_features
from pcb_fillet import curve
from access import terminals
from ground_cam import topology,layers
from pcb_transfer import receipts
from pcb_ground_plan import matrix,allocation,budget_floor
from pcb_plane import sites,distances
import argparse
import numpy as np
import re

PROFILE=HERE.parents[1]/'constraints/LQ14F-B10-acceptance.json'


def plan(f,verified=None,copper=None):
    verified=verified or receipts(f)
    copper=copper or topology(f)
    return prepare(f,verified,copper)


def choose_model(solve):
    # Prefer a design that remains within the same limits without connector shells.
    # If this is not possible, keep the measured ordinary candidate for comparison.
    robust=solve('no_shells')
    if robust['achievable']:return robust
    ordinary=solve('normal')
    ordinary['independent_lower']=robust['lower']
    return ordinary


def prepare(f,verified,copper):
    g,cam,ink,models=verified
    cfg=load(PROFILE)
    bounds=(0,0,100,60)
    rows=read(f/'project'/PCB)
    via,tracks=features(rows)
    info,plane,other=copper
    check(cam['gerber']==info['gerber'] and g['board_sha256']==sha(f/'project'/PCB),'stale planning inputs')
    top,bottom=plane[0][0],plane[1][0]
    main=max(sh.get_parts(bottom),key=lambda p:p.area)
    ink,mask=layers(f,['GTO','GTS'])
    smd,plated=terminals(True, rows=rows)
    _,safe=terminals(False, rows=rows)
    ground=[(x,y) for k,n,x,y in via if n=='GND']
    lines=sh.union_all([sh.LineString([a,b]).buffer(w/2) for _,n,l,a,b,w in tracks if n=='GND']+
                       [curve(a,b,angle).buffer(w/2) for _,n,l,a,b,w,angle in arc_features(rows) if n=='GND'])
    unlocked={k for k,b in table(rows,'VIA') if not b['locked']}
    movable=[(x,y) for k,n,x,y in via if n=='GND' and k in unlocked and
             main.covers(sh.Point(x,y)) and (lines.is_empty or lines.distance(sh.Point(x,y))>.34)]
    fixed=[p for p in ground if p not in movable]
    base=dict(board=g['board_sha256'],gerber=info['gerber'],profile=sha(PROFILE),movable=len(movable),
                vias=len(via),fixed=len(fixed),models={},moves=[],achievable=False)
    holes=[sh.box(x-w/2,y-h/2,x+w/2,y+h/2)for r,p,n,x,y,w,h,t,*_ in pads(rows) if t]
    plated_holes=holes.copy()
    holes.extend(sh.Point(x,y).buffer(.3175) for k,n,x,y in via)
    edge=sh.box(3,3,97,57).buffer(3).boundary.buffer(.95)
    exclusion=sh.union_all([sh.union_all(holes+other[0]+other[1]).buffer(.56),
                            ink.buffer(.35),mask.buffer(.39),edge])
    candidates=sites(top,bottom,exclusion,bounds,.2,.16)
    pts=np.vstack([np.asarray(movable).reshape(-1,2),candidates])
    size=len(movable)
    base['sites']=len(candidates)
    targets=cfg['goals']
    def solve(mode):
        record=dict(base,planning_mode=mode,models={},moves=[])
        normal=models[mode]
        limits=np.array([normal['pins'][k]['mm'] for k in smd])
        anchors,costs=matrix(top,bottom,bounds,list(smd.values()),fixed+(safe if mode=='no_shells' else plated),pts,limits)
        predicted=np.minimum(anchors,costs[:,:size].min(axis=1)) if size else anchors
        check(np.allclose(predicted,limits,atol=.00011,rtol=0),'forward/reverse inconsistency')
        record['max_discrepancy']=float(abs(predicted-limits).max())
        cap=targets['worst_mm']
        p90=targets['p90_mm']
        # An alternative exit needs clearance for raster rounding on the finer grid.
        # Only original positions may tie the original path at the planning step.
        guarded=costs.copy()
        guarded[:,size:]+=.12
        for k in range(size):
            alternate=(costs[:,k]!=limits)
            guarded[alternate,k]+=.12
        lower=np.minimum(anchors,costs.min(axis=1))
        record['lower']={'p90':float(np.percentile(lower,90)),'worst':float(max(lower)),
            'tail':{k:float(x) for k,x in zip(smd,lower) if x>p90}}
        print('lower',f.name,mode,record['lower']['p90'],record['lower']['worst'],flush=True)
        # Even granting every possible exit cannot beat these distances.
        if record['lower']['p90']>p90+1e-7 or record['lower']['worst']>cap+1e-7:
            return record
        maximum=size+cfg['guard']['vias']-len(via)
        floor=budget_floor(anchors,guarded,limits,p90,cap) if maximum>size else 0
        for bound in range(max(floor,min(size,maximum)),maximum+1):
            chosen=allocation(anchors,guarded,pts,bound,limits,p90,cap)
            if chosen is None:continue
            # Preserve unused stitches if there is no need to change their position.
            source=[j for j in range(size) if j not in chosen]
            target=[j for j in chosen if j>=size]
            old=[movable[j] for j in source]
            new=[tuple(pts[j]) for j in target]
            drop=max(0,size-bound)
            if len(old)+max(0,bound-size)<len(new)+drop:continue
            # Preserve old stitches only when their spacing to new holes is legal.
            def conflict(p):
                return any(np.linalg.norm(np.subtract(p,q))<1.2-1e-7 for q in new)
            old.sort(key=lambda p:not conflict(p))
            retired=old[:len(new)+drop]
            remaining=[p for p in ground if p not in retired]
            if any(conflict(p) for p in remaining):continue
            changed=remaining+new
            reports={}
            for key in ('normal','no_shells','fine'):
                r=models[key]
                try:
                    q=distances(top,bottom,smd,changed+(safe if key=='no_shells' else plated),bounds,r['step'],r['erosion'])
                except ValueError:break
                worse=[n for n,v in q['pins'].items() if v['mm']>r['pins'][n]['mm']+.00001]
                reports[key]=dict(p90=q['p90'],worst=q['worst'],worse=worse,
                                  pins={n:v['mm'] for n,v in q['pins'].items()})
                if worse:break
            record['models']=reports
            if len(reports)!=3 or any(v['worse'] for v in reports.values()):continue
            if any(reports[k]['p90']>p90 or reports[k]['worst']>cap for k in {mode,'normal'}):continue
            record.update(achievable=True,moves=list(zip(retired+[None]*len(new),new+[None]*drop)),final_vias=len(via)-len(retired)+len(new))
            break
        return record
    proposed=choose_model(solve)
    if not (proposed['achievable'] and load(f.parent/'input.json').get('co_plan')):
        return proposed
    from pcb_ground_zoom import refine
    # An old movable hole does not block its own replacement. Keep all remaining
    # drills, solder-mask windows, silk and signal copper out of the new lattice.
    plated_holes.extend(sh.Point(x,y).buffer(.3175) for _,n,x,y in via
                        if n!='GND' or (x,y) not in movable)
    forbidden=sh.union_all([sh.union_all(plated_holes+other[0]+other[1]).buffer(.56),
                            ink.buffer(.35),mask.buffer(.39),edge])
    contacts={'normal':plated,'fine':plated,'no_shells':safe}
    refined=refine(proposed,top,bottom,bounds,smd,movable,fixed,contacts,models,forbidden)
    print('ground refinement',f.name,refined.get('zoom',{}).get('status'),
          {k:(v['p90'],v['worst']) for k,v in refined['models'].items()},flush=True)
    return refined


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('batch')
    p.add_argument('tags',nargs='+')
    a=p.parse_args()
    for tag in a.tags:
        check(all(re.fullmatch('[A-Za-z0-9_-]+',s)for s in (a.batch,tag)),'path')
        f=HOME/a.batch/tag
        r=plan(f)
        save(f/'plan.json',r)
        print(tag,r['achievable'],r['movable'],len(r['moves']),[(k,v['p90'],v['worst'],v['worse'])for k,v in r['models'].items()],flush=True)
