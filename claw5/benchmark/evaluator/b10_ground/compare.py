"""Compare the pinned native runs, keeping CAM, geometry and assembly decisions separate."""
import json
import math
import sys
import zipfile
from collections import defaultdict, Counter

from experiment import (HOME, PCB, MM, check, sha, save, load, read, table,
                        original, frozen, geometry, copper)
from ground_cam import pads, features, layers
from repair import plan, reachable
from space import regions
from lq14_quality import PROFILE, audit, metrics, measure_steps


def counters(rows,nets=('GND',)):
    # Diagnostic counters only. The unmodified USB gate stays in trial.json / saved.json.
    pins = defaultdict(list)
    for r,p,n,x,y,w,h,t,shape,*_ in pads(rows):
        for l in range(1+t):
            pins[n,l+1].append((x,y,w/2,h/2,shape))
    def on_pad(n,l,pos):
        for x,y,w,h,shape in pins[n,l]:
            dx,dy = abs(x-pos[0]),abs(y-pos[1])
            r = min(w,h)
            if ((shape=='RECT' and dx<=w and dy<=h)
                or (shape=='ELLIPSE' and (dx/w)**2+(dy/h)**2<=1)
                or (shape=='OVAL' and max(0,dx-w+r)**2+max(0,dy-h+r)**2<=r*r)):
                return True
        return False
    c = table(rows,'CANVAS')[0][1]
    def xy(b,key):
        return tuple(round((b[key+d]-c['origin'+d])*MM,5) for d in 'XY')
    tracks = [dict(net=b['netName'],layer=b['layerId'],width=b['width'],angle=b.get('angle',0),
                   a=xy(b,'start'),b=xy(b,'end')) for kind in ('LINE','ARC') for _,b in table(rows,kind)
              if b['layerId'] in (1,2)]
    vias = [dict(net=b['netName'],at=xy(b,'center')) for _,b in table(rows,'VIA')]
    spec = dict(load(PROFILE),match_groups=[])
    stats = {}
    for name in ('all',*nets):
        tr = [t for t in tracks if name=='all' or t['net']==name]
        vi = [v for v in vias if name=='all' or v['net']==name]
        stats[name] = audit(tr,vi,spec,on_pad)['counts'] if tr else dict(total_mm=0,bends=0,segments=0,vias=len(vi))
    stats['hv'] = metrics(tracks)['hv_pct']
    stats['stairs'] = measure_steps(tracks,vias,on_pad)['count']
    return stats


def compare(dest,tag):
    f = dest/tag
    board = f/'project'/PCB
    rows = read(board)
    ref = read(original(tag)/PCB)
    meta,cam,ink = [load(f/(n+'.json')) for n in ('native','cam','ink')]
    check(sha(f/'gerber.zip')==cam['gerber']==meta['gerber']==ink['sha256'],'archive mismatch')
    check(frozen(rows)==frozen(ref) and copper(rows)==copper(read(f/'trial.epcb2')),'frozen geometry mismatch')
    check(sha(board)==meta['reopen']['sha']==meta['save']['sha'],'wrong board')
    for name in ('save','reopen'):
        check(sha(f/(name+'.json'))==meta[name]['receipt'],'wrong receipt')
    check(cam['nets']==108 and not cam['shorts'] and not cam['missing'],'unexpected copper')
    check(cam['ground_components']==1+meta['reopen']['ratlines'],'native and CAM differ')
    stats = counters(rows)
    for n in ('trial','saved'):
        g = load(f/(n+'.json'))
        check(g['board_sha256']==sha(board if n=='saved' else f/'trial.epcb2'),'stale quality receipt')
        if 'counts' in g:
            check(g['counts']==stats['all'],'inconsistent counters')
    stats.update(board=sha(board),archive=cam['gerber'],geometry=g['geometry'],
                 drc=meta['reopen']['drc'],ratlines=meta['reopen']['ratlines'],
                 ground_components=cam['ground_components'],silk=ink['status'],
                 overlaps=sum(h['overlap_mm2']>0 for h in ink['layers']['drill']['nearby']))
    stats['layers'] = []
    for a,b in zip(layers(dest/(tag[0]+'0'),['GTL','GBL']),layers(f,['GTL','GBL'])):
        loss = a.difference(b)
        stats['layers'].append(dict(lost=loss.area,added=b.difference(a).area,
                                    lost_outside_2um=a.difference(b.buffer(.002)).area))
    return stats


if __name__=='__main__':
    root = HOME/sys.argv[1]
    results = {}
    for name in ('C0','C1','V0','Vstrip','Vmin','V1'):
        info = compare(root,name)
        results[name] = info
        print(name,info['GND'],info['all']['bends'],info['hv'],info['stairs'],
              [(round(t['lost'],6),round(t['added'],6)) for t in info['layers']],flush=True)
    replay = json.loads(json.dumps(plan(root/'C0')))
    changes = load(root/'C1/changes.json')
    check(all(replay[k]==changes[k] for k in ('lines','vias')),'bridge replay failed')
    _,_,cells,via,_ = regions(root/'C0',.281)
    replay['exploratory_8mil'] = reachable(cells,via)
    print('C0 reachability',replay['reachable'],replay['exploratory_8mil'])
    save(root/'comparison.json',dict(runs=results,replay=replay))
