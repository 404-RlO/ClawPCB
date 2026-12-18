"""Bind ground-path comparisons to native receipts and original human artwork."""
import sys
import zipfile
import json
import shapely as sh
from experiment import (HOME, PCB, read, sha, load, save, check, original, frozen,
                        copper, documents, table, pinmap)
from lq14_board import REFERENCE, PINNED
from ground_cam import layers, features
from access import access, layout
from compare import counters


def verify(dest):
    check(sha(REFERENCE)==PINNED,'reference archive changed')
    with zipfile.ZipFile(REFERENCE) as z:
        name, = [p for p in z.namelist() if p.endswith('.epru')]
        ref, = [r for doc,r in documents(z.read(name).decode('utf-8-sig')) if doc['docType']=='PCB']
    first = HOME/'ground01/V1'
    refv = read(first/'project'/PCB)
    result = {}
    for tag in ('H0','V0','V1','V2','V3','V4'):
        f = (HOME/'ground01' if tag in ('V0','V1') else dest)/tag
        path = f/'project'/PCB
        rows = read(path)
        metadata,cam,ink,trial,g = [load(f/(key+'.json')) for key in ('native','cam','ink','trial','saved')]
        check(sha(f/'gerber.zip')==cam['gerber']==ink['sha256']==metadata['gerber'],'stale CAM')
        check(sha(path)==g['board_sha256'] and trial['board_sha256']==sha(f/'trial.epcb2'),'stale geometry')
        check(layout(rows)==layout(ref) and len(layout(rows))==125 and pinmap(rows)==pinmap(ref),'not comparable')
        check(sha(original(tag)/PCB)==load(f/'changes.json')['source'],'source digest mismatch')
        for step in ('save','reopen'):
            p = f/(step+'.json')
            s = load(p)
            check(sha(p)==metadata[step]['receipt'] and metadata[step]['sha']==sha(path),'stale receipt')
            d = s['drc']
            check(d['state']=='passed' and d['totalCount']==0 and not d['violations'] and not d['failedItems'],'DRC')
            check(all(not s[k]['hasMore'] and s[k]['total']==0 and not s[k]['items'] for k in ('second','ratlines')),'airwires')
        check(cam['nets']==108 and not cam['opens'] and not cam['missing'] and not cam['shorts'],'connectivity')
        check(ink['viaSubset']==g['counts']['vias'],'missing via drills')
        if tag=='H0':
            check(copper(rows)==copper(ref),'human tracks changed')
            for kind in ('POUR','RULE','RULE_SELECTOR','FILL','TEARDROP','NET','PAD_NET','POLY'):
                check(dict(table(ref,kind))==dict(table(rows,kind)),kind+' changed')
        else:
            check(g['geometry']==trial['geometry']=='PASS' and g['direction']['hv_pct']>=85,'routing gate')
            check(frozen(rows)==frozen(refv),'non-ground change')
        new = load(f/'changes.json')['vias']
        if tag in ('V2','V3','V4'):
            check(len(new)==12 and dict(table(rows,'LINE'))==dict(table(refv,'LINE')),'unexpected edits')
            old = dict(table(refv,'VIA'))
            after = dict(table(rows,'VIA'))
            check(all(after.get(k)==v for k,v in old.items()) and len(after)==len(old)+12,'via changes')
            check(load(first/'ink.json')['layers']==ink['layers'],'silk changed')
        bottom, = layers(f,['GBL'])
        patch = max(sh.get_parts(bottom),key=lambda p:p.area)
        large = max(sh.get_parts(patch.buffer(-.10)),key=lambda p:p.area)
        via = features(rows)[0]
        ground = [(x,y) for _,n,x,y in via if n=='GND']
        check(sum(patch.covers(sh.Point(p)) for p in ground)>len(ground)/2,'largest patch is not GND')
        outside = [p for p in new if not large.covers(sh.Point(p))]
        if tag=='V4':
            check(not outside,'secondary ground')
        info = dict(board=sha(path),gerber=cam['gerber'],vias=g['counts']['vias'],ground=len(ground),
                    main=sum(large.covers(sh.Point(p)) for p in ground),outside=outside,
                    route=counters(rows),overlaps=sum(h['overlap_mm2']>0 for h in ink['layers']['drill']['nearby']))
        for scope in ('slots','access','fine'):
            p = dest/(tag+'-'+scope+'.json')
            if scope=='fine' and tag=='V0':
                continue
            if scope=='fine' and not p.exists():
                save(p,access(f,step=.025,include_shells=True))
            a = load(p)
            check(a['board']==sha(path) and a['gerber']==cam['gerber'] and len(a['paths'])==68,'stale distances')
            info[scope] = {k:a[k] for k in ('median','p90','worst','over5','paths')}
        result[tag]=info
        print(tag,len(ground),info['main'],outside,
              [round(info['slots'][k],3) for k in ('median','p90','worst')],flush=True)
    check(result['V0']['slots']==result['V1']['slots'],'same copper gave different scores')
    save(dest/'comparison.json',result)


if __name__=='__main__':
    verify(HOME/sys.argv[1])
