"""Geometry-only postprocessing, without net-specific edits. Requires fresh native results."""
import argparse,sys,shutil,json,re,math
from validate import HERE,HOME,PCB,load,read,save,table,sha,check,geometry,evidence,check_initial
from experiment import MM
from ground_cam import topology,layers,pads,features,sh
from access import terminals
from branches import inputs
from pcb_plane import distances,visual,reassign,plane_gate
from pcb_branch import optimize
from prune import branches
from review_stages import exposed

def measure(f,step=.05,shells=True):
    rows=read(f/'project'/PCB)
    via,_=features(rows)
    info,plane,_=topology(f)
    check(info['ground_components']==1 and info['nets']==108 and not any(info[k]for k in ['shorts','opens','missing']),'CAM')
    smd,plated=terminals(shells, rows=rows)
    ground=[(x,y) for _,n,x,y in via if n=='GND']
    a=distances(plane[0][0],plane[1][0],smd,ground+plated,(0,0,100,60),step)
    a.update(board=sha(f/'project'/PCB),gerber=info['gerber'],shells=shells)
    return a

def moves(f,rows):
    info,plane,other=topology(f)
    via,tracks=features(rows)
    ink,mask=layers(f,['GTO','GTS'])
    holes=[sh.box(x-w/2,y-h/2,x+w/2,y+h/2) for r,p,n,x,y,w,h,t,*_ in pads(rows) if t]
    holes.extend(sh.Point(x,y).buffer(.3175) for k,n,x,y in via)
    bounds=(0,0,100,60)
    edge=sh.box(3,3,97,57).buffer(3).boundary.buffer(.95)
    exclude=sh.union_all([sh.union_all(holes+other[0]+other[1]).buffer(.56),
                           ink.buffer(.345),mask.buffer(.38),edge])
    smd,plated=terminals(True, rows=rows)
    ground=[(x,y) for k,n,x,y in via if n=='GND']
    reports=[load(f/('access-'+k+'.json')) for k in ('normal','fine','no_shells')]
    from pcb_transfer import receipts
    receipts(f)
    lines=[sh.LineString([a,b]).buffer(w/2) for _,n,l,a,b,w in tracks if n=='GND']
    from ground_cam import arc_features
    from pcb_fillet import curve
    lines.extend(curve(a,b,sweep).buffer(w/2) for _,n,l,a,b,w,sweep in arc_features(rows) if n=='GND')
    copper=sh.union_all(lines)
    unlocked={k for k,b in table(rows,'VIA') if not b['locked']}
    free={(x,y) for k,n,x,y in via if n=='GND' and k in unlocked and
          (copper.is_empty or copper.distance(sh.Point(x,y))>.34)}
    locked={(x,y) for k,n,x,y in via if n=='GND' and k not in unlocked}
    protected=set(ground)-free if load(f.parent/'input.json').get('electrical') else locked
    old,new=reassign(plane[0][0],plane[1][0],exclude,bounds,smd,ground,plated,reports,free=free,protected=protected)
    # Remove only a complete run from a retired hole to the next pad or via.
    removed=set()
    edges={k:(l,a,b) for k,n,l,a,b,w in tracks if n=='GND'}
    pads_at=[(sh.box(x-w/2,y-h/2,x+w/2,y+h/2),t)for r,p,n,x,y,w,h,t,*_ in pads(rows)if n=='GND']
    def fixed(l,p):
        return p in ground or any((l==1 or t) and g.covers(sh.Point(p))for g,t in pads_at)
    for group in branches(edges,fixed):
        if any(p in old for k in group for p in edges[k][1:]):
            removed.update(group)
    return list(zip(old,new)),removed


def propose(f,dest,mode):
    board=f/'project'/PCB
    rows=read(board)
    via,_=features(rows)
    planned=mode=='strict' and (f/'allocation.json').is_file()
    trans,removed=moves(f,rows) if mode!='smooth' and not planned else ([],set())
    print('automatic relocation',trans,'removed segments',len(removed),flush=True)
    canvas=table(rows,'CANVAS')[0][1]
    def xy(p):return tuple(round(canvas['origin'+k]+v/MM,5) for k,v in zip('XY',p))
    changes={}
    lines=dict(table(rows,'LINE'))
    for k in removed:
        check(not lines[k]['locked'] and lines[k]['netName']=='GND','protected branch')
        changes['LINE',k]=None
    for a,b in trans:
        k,=[k for k,n,x,y in via if n=='GND' and (x,y)==a]
        v=dict(table(rows,'VIA'))[k]
        check(not v['locked'],'protected via')
        x,y=xy(b)
        changes['VIA',k]=dict(v,centerX=x,centerY=y)
    fixed={n for g in load(f/'saved.json')['match_groups'] for n in g['nets']}
    fixed.update(b['netName'] for k,b in table(rows,'LINE') if b['locked'])
    fixed.update(b['netName'] for k,b in table(rows,'ARC'))
    proposals=[]
    if mode!='plane':
        tr,obs=inputs(rows)
        if load(f.parent/'input.json').get('electrical'):
            from electrical import gate
            zones=gate(f.parent,board)['zones']
            fixed.update(n for zone in zones for n in zone['nets'])
            obs.extend(('',l,'reserve',sh.Polygon(z['area'])) for z in zones for l in (1,2))
        eligible={n for _,n,l,a,b,w in tr}-fixed
        if mode=='signal':eligible.discard('GND')
        for change in optimize(tr,obs,eligible,taps=True,strict_style=True):
            if set(change['keys'])&removed:continue
            proposals.append(change)
            for j,k in enumerate(change['keys']):
                body=lines[k]
                check(('LINE',k) not in changes and not body['locked'] and body['netName'] in eligible,'scope')
                replacement=None
                if j+1<len(change['new']):
                    x,y=xy(change['new'][j])
                    u,v=xy(change['new'][j+1])
                    replacement=dict(body,startX=x,startY=y,endX=u,endY=v)
                changes['LINE',k]=replacement
    raw=board.read_text(encoding='utf8')
    offset=raw.rindex('{"type":"DOCHEAD"')
    dest.mkdir()
    shutil.copytree(f/'project',dest/'project')
    rejected=[]
    original_tips=exposed(rows)
    lane_guard=None
    if load(f.parent/'input.json').get('joint'):
        from pcb_channels import LaneGuard,lost_pairs
        plan=load(f.parent/'channels.json')['joint']
        lane_guard=LaneGuard(plan,[(n,l,a,b) for _,n,l,a,b,_ in features(rows)[1]],plan.get('shift_mm',.025))
    while True:
        output=[]
        for line in raw[offset:].splitlines():
            hdr=line.split('||',1)[0]
            h=json.loads(hdr)
            k=h['type'],h.get('id')
            if k[0]=='POURED':continue
            if k in changes:
                if changes[k] is None:continue
                line=hdr+'||'+json.dumps(changes[k],separators=(',',':'))
            output.append(line.removesuffix('|'))
        trial=dest/'project'/PCB
        trial.write_text(raw[:offset]+'|\n'.join(output),encoding='utf8',newline='\n')
        after=check_initial(dest)
        expected={(h['type'],h['id']):b for h,b in rows if h['type']!='POURED'}
        expected.update(changes)
        check({k:v for k,v in expected.items() if v is not None}=={(h['type'],h['id']):b for h,b in after},'unexpected edits')
        report=geometry(trial)
        issues=visual(load(f/'saved.json'),report)
        if exposed(after)>original_tips:issues.append('exposed ground tips')
        affected=set()
        if lane_guard:
            proposed=lane_guard.measure([(n,l,a,b) for _,n,l,a,b,_ in features(after)[1]])
            affected={n for pair in lost_pairs(lane_guard.before,proposed) for n in pair}
            if affected:issues.append('bus lane regression')
        if not issues or not proposals:break
        # T junctions can turn a locally valid edit into an invalid join.
        # Revert the complete affected net/layer and rebuild from the parent.
        bad={(a.get('net'),a.get('layer')) for a in report.get('issues',[])}
        discard=[item for item in proposals if item['net'] in affected or (item['net'],item['layer']) in bad]
        if not discard and 'exposed ground tips' in issues:
            discard=[item for item in proposals if item['net']=='GND']
        if not discard:discard=list(proposals)
        rejected.append(dict(issues=issues,details=report.get('issues',[]),proposals=discard))
        for item in discard:
            for key in item['keys']:del changes['LINE',key]
            proposals.remove(item)
    print(len(proposals),'paths',issues,report['counts'],report['stairs']['count'],report['direction']['hv_pct'],flush=True)
    save(dest/'policy.json',dict(mode=mode,parent=sha(board),proposals=proposals,removed=sorted(removed),moves=trans,failed=issues,rejected=rejected))
    check(not issues,'style gate')
    evidence(dest)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('batch')
    p.add_argument('mode',choices=['strict','signal','smooth','plane'])
    args=p.parse_args()
    check(re.fullmatch('[A-Za-z0-9_-]+',args.batch),'batch')
    root=HOME/args.batch
    propose(root/'Initial',root/args.mode,args.mode)
