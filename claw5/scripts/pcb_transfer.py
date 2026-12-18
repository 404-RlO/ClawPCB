"""Compare two post-reopen PCB evidence directories. No manufacturing approval."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
if __package__:
    from .pcb_plane import visual,plane_gate
else:
    from pcb_plane import visual,plane_gate


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_text(encoding='utf8'))


def require(ok,reason):
    if not ok:
        raise ValueError(reason)


def receipts(folder):
    meta=read(folder/'native.json')
    pcb=digest(folder/'project/pcb/PCB.epcb2')
    archive=digest(folder/'gerber.zip')
    saved=read(folder/'saved.json')
    require(pcb==saved['board_sha256'] and saved['geometry']=='PASS','stale or failing geometry')
    for name in ('save','reopen'):
        path=folder/(name+'.json')
        require(meta[name]['receipt']==digest(path) and meta[name]['sha']==pcb,'stale native receipt')
        data=read(path)
        drc=data['drc']
        require(drc['state']=='passed' and drc['totalCount']==0 and not drc['violations'] and not drc['failedItems'],'DRC')
        for entry in ('ratlines','second'):
            wires=data[entry]
            require(wires['total']==0 and not wires['items'] and wires['hasMore'] is False,'incomplete or nonzero ratlines')
    cam,ink=read(folder/'cam.json'),read(folder/'ink.json')
    require(meta['gerber']==archive==cam['gerber']==ink['sha256'],'stale manufacturing data')
    require(cam['nets']>0 and cam['ground_components']==1 and not any(cam[k] for k in ('opens','shorts','missing')),'CAM topology')
    require(ink['viaSubset']==saved['counts']['vias'],'via drill count')
    ports={}
    for key in ('normal','fine','no_shells'):
        p=read(folder/('access-'+key+'.json'))
        require(p['board']==pcb and p['gerber']==archive and p['smd']==len(p['pins'])>0,'stale or incomplete plane metrics')
        require(p['shells']==(key!='no_shells'),'terminal policy')
        ports[key]=p
    require(ports['fine']['step']<ports['normal']['step'],'missing finer grid')
    require(all(p['pins'].keys()==ports['normal']['pins'].keys() for p in ports.values()),'pin coverage')
    return saved,cam,ink,ports


def compare(base,candidate):
    return compare_verified(receipts(base),receipts(candidate))


def compare_verified(first,second):
    # Reuse only within the call that read both evidence directories.
    a,cam0,ink0,p=first
    b,cam1,ink1,q=second
    require(cam0['nets']==cam1['nets'],'different net coverage')
    require(a['rules_sha256']==b['rules_sha256'],'different routing rules')
    style=visual(a,b)
    if ink0['layers']!=ink1['layers']:style.append('silkscreen changed: review required')
    failures={key:plane_gate(p[key],q[key]) for key in p}
    changed={key:[v['mm'],q['normal']['pins'][key]['mm']] for key,v in p['normal']['pins'].items()
             if v['mm']!=q['normal']['pins'][key]['mm']}
    ok=not style and not any(failures.values())
    return dict(eligible=ok,base=a['board_sha256'],candidate=b['board_sha256'],
                style_issues=style,plane_issues=failures,changed=changed,
                ink_status=ink1['status'],production_approved=False)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('baseline',type=Path)
    parser.add_argument('candidate',type=Path)
    args=parser.parse_args()
    result=compare(args.baseline,args.candidate)
    print(json.dumps(result,indent=2))
    raise SystemExit(0 if result['eligible'] else 1)

