"""Independently recompute the KiCad copper comparisons on saved work copies."""
from collections import Counter
from replay import Path,check,load,sha,replay,argparse,json


def counts(rows):
    return Counter(map(tuple,rows))


def inspect(folder,step):
    report=load(folder/('replay-'+str(step)+'.json'))
    check(report==replay(folder,step),'stale copper report')
    drc=load(folder/'drc.json')
    check(drc['source']=='board.kicad_pcb' and 'error' in drc['included_severities']
          and not drc['violations'] and not drc['unconnected_items'],'native error or open')
    report['drc_sha256']=sha(folder/'drc.json')
    return report


def audit(folder,refs,step):
    check(sha(folder/'board.kicad_pcb')==sha(refs/folder.name/'board.kicad_pcb'),'wrong reference')
    control=load(folder/'control.json')
    for key,val in load(folder/'ports.json').items():
        check(control[key]==val,'control ports changed')
    before=inspect(folder,step)
    summary=dict(name=folder.name,pins=before['pins'],ground_vias=len(control['vias']),
                 before=before,changed=False)
    updated=folder/'changed'
    if not updated.exists():
        check(not (folder/'move.json').exists(),'move not tested')
        return summary
    plan=load(folder/'move.json')
    check(plan['old'] in control['unlocked'],'locked stitch')
    ports=load(updated/'ports.json')
    check(control['smd']==ports['smd'] and control['net']==ports['net'],'terminals changed')
    for key in ('tracks','plated'):
        check(counts(control[key])==counts(ports[key]),'other ground features changed')
    for key in ('vias','unlocked'):
        check(counts(control[key]+[plan['new']])==counts(ports[key]+[plan['old']]),'unexpected via change')
    after=inspect(updated,step)
    a,b=before['comparison'],after['comparison']
    check(a.keys()==b.keys()==plan['expected'].keys(),'pin set')
    delta={k:round(b[k]['measured']-a[k]['measured'],5) for k in a}
    error=max(abs(b[k]['measured']-plan['expected'][k]) for k in b)
    check(max(delta.values())<=0 and min(delta.values())<0 and error<=.0001,'regression or prediction drift')
    summary.update(changed=True,after=after,changed_pins={k:v for k,v in delta.items() if v},
                   max_prediction_error=error,move_sha256=sha(folder/'move.json'))
    return summary


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('folders',nargs='+',type=Path)
    p.add_argument('--refs',type=Path,default=Path(__file__).resolve().parents[2]/'references')
    p.add_argument('--step',type=float,default=.05)
    p.add_argument('--output',required=True,type=Path)
    args=p.parse_args()
    boards=[audit(f,args.refs,args.step) for f in args.folders]
    check(len({a['before']['source']['board.kicad_pcb'] for a in boards})==len(boards),'duplicate input')
    result=dict(boards=boards,total_pins=sum(a['pins'] for a in boards),
                modified_pins_checked=sum(a['pins'] for a in boards if a['changed']),
                native_scope='errors and unconnected items',production_approved=False)
    with args.output.open('x',encoding='utf8') as out:json.dump(result,out,indent=2,allow_nan=False)
    print(result['total_pins'],result['modified_pins_checked'])

