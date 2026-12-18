"""Audit staged B10 results using the native receipts and independent CAM outputs."""
from collections import Counter
import sys
import math
import zipfile
import shapely as sh
from stage import HOME,PCB,BASE,BASE_SHA,read,load,save,table,sha,check,allowed
from experiment import frozen,copper,pinmap
from access import layout
from compare import counters
from ground_cam import features,layers,pads


def exposed(rows):
    via,tracks=features(rows)
    plated=[sh.Point(x,y).buffer(.3175) for k,n,x,y in via if n=='GND']
    lands=[(sh.box(x-w/2,y-h/2,x+w/2,y+h/2),th) for r,p,n,x,y,w,h,th,*_ in pads(rows) if n=='GND']
    ends=[]
    for k,n,l,a,b,w in tracks:
        if n!='GND':
            continue
        for pt in (a,b):
            point=sh.Point(pt)
            if (not any(point.distance(g)<w/2 for g in plated)
                and not any(point.distance(g)<w/2 for g,th in lands if th or l==1)
                and not any(point.distance(sh.LineString([u,z]))<(w+s)/2 for i,m,ll,u,z,s in tracks
                            if i!=k and m==n and l==ll)):
                ends.append(pt)
    return len(ends)


def check_edit(parent,rows,changes):
    old=frozen(parent)
    new=frozen(rows)
    paths=changes['paths']
    stage=changes['stage']
    modified={k for a in paths for k in a['keys']}
    left=dict(table(parent,'LINE'))
    right=dict(table(rows,'LINE'))
    check(not set(right)-set(left),'unexpected lines')
    for k,b in left.items():
        if k not in modified:
            check(right.get(k)==b,'other line changed')
            continue
        check(not b['locked'] and allowed(b['netName'],stage if stage!='feed' else 'supply'),'protected line')
        if k in right:
            v=right[k]
            check(v['width']==b['width'] and v['netName']==b['netName'],'width or net change')
            check(stage=='feed' or v['layerId']==b['layerId'],'layer change')
    for k in old.keys()|new.keys():
        if old.get(k)!=new.get(k):
            typ,key=k
            check((typ=='LINE' and key in modified) or
                  (typ=='VIA' and stage=='feed' and k not in old and new[k]['netName']=='VDD'),'out of scope')
    vs=dict(table(parent,'VIA'))
    after=dict(table(rows,'VIA'))
    for k,b in vs.items():
        if stage=='ground' and b['netName']=='GND' and not b['locked']:
            check({**b,'centerX':after[k]['centerX'],'centerY':after[k]['centerY']}==after[k],'via edit')
        else:
            check(after.get(k)==b,'unexpected via shift')
    check(len(after)==len(vs)+(stage=='feed'),'hole count')


def verify(dest,tag):
    f=dest/tag
    pcb=f/'project'/PCB
    rows=read(pcb)
    change=load(f/'changes.json')
    previous=BASE if change['parent']=='V6' else dest/change['parent']
    check(sha(previous/'project'/PCB)==change['source'],'parent hash')
    ref=read(previous/'project'/PCB)
    check(layout(rows)==layout(ref) and pinmap(rows)==pinmap(ref),'layout or pins')
    check_edit(ref,rows,change)
    meta,g,trial,cam,ink=[load(f/(name+'.json')) for name in ('native','saved','trial','cam','ink')]
    check(sha(f/'gerber.zip')==cam['gerber']==meta['gerber']==ink['sha256'],'stale CAM')
    check(sha(pcb)==g['board_sha256'] and sha(f/'trial.epcb2')==trial['board_sha256'],'stale geometry')
    for step in ('save','reopen'):
        resp=load(f/(step+'.json'))
        drc=resp['drc']
        check(sha(f/(step+'.json'))==meta[step]['receipt'] and meta[step]['sha']==sha(pcb),'wrong receipt')
        check(drc['state']=='passed' and drc['totalCount']==0 and not drc['violations'] and not drc['failedItems'],'DRC')
        check(all(not resp[k]['hasMore'] and not resp[k]['items'] and resp[k]['total']==0 for k in ('second','ratlines')),'airwire')
    check(not(cam['opens'] or cam['shorts'] or cam['missing']) and cam['nets']==108,'copper disconnect')
    check(ink['viaSubset']==g['counts']['vias'] and ink['layers']==load(BASE/'ink.json')['layers'],'ink/drill change')
    check(g['geometry']==trial['geometry']=='PASS' and g['direction']['hv_pct']>=85,'routing gate')
    check(g['match_groups']==load(BASE/'saved.json')['match_groups'],'USB changed')
    stats=counters(rows,['GND','VDD','0'])
    check(stats['all']==g['counts']==trial['counts'],'counter mismatch')
    bottom,=layers(f,['GBL'])
    primary=max(sh.get_parts(max(sh.get_parts(bottom),key=lambda p:p.area).buffer(-.10)),key=lambda p:p.area)
    added=change['vias']
    v=features(rows)[0]
    base=features(read(HOME/'ground01/V1/project'/PCB))[0]
    check(sorted((x,y) for _,n,x,y in v if n=='GND')==sorted(
          [(x,y) for _,n,x,y in base if n=='GND']+list(map(tuple,added))),'ground hole mismatch')
    check(len(added)==12 and all(primary.covers(sh.Point(p)) for p in added),'lost ground reference')
    stats.update(long_count=g['direction']['long_count'],ends=exposed(rows),board=sha(pcb),gerber=meta['gerber'],
                 primary_area=primary.area,gnd_area=cam['groups'][0]['area'])
    for mode in ('slots','access'):
        a=load(dest/(tag+'-'+mode+'.json'))
        check(a['board']==sha(pcb) and a['gerber']==meta['gerber'] and len(a['paths'])==68,'wrong distances')
        stats[mode]={k:a[k] for k in ('median','p90','worst','over5','paths')}
    return stats


if __name__=='__main__':
    dest=HOME/sys.argv[1]
    check(sha(BASE/'project'/PCB)==BASE_SHA,'changed baseline')
    results={}
    for name in sys.argv[2:]:
        s=verify(dest,name)
        print(name,s['all']['bends'],s['hv'],s['ends'],s['long_count'],round(s['primary_area'],2),flush=True)
        results[name]=s
    for a,b in [('V9','V10'),('V14','V12')]:
        if a in results and b in results:
            delta=[x.symmetric_difference(y).area for x,y in zip(layers(dest/a,['GTL','GBL']),layers(dest/b,['GTL','GBL']))]
            print(a,b,delta)
            check(max(delta)<1e-8,'material change after pruning')
            results[b]['copper_delta']=delta
    save(dest/'summary.json',results)
