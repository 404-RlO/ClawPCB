"""B10 profile and transfer checks on verified Claw6 evidence. No search provenance emulation."""
import json, os, sys
from pathlib import Path

home=Path(os.environ['CLAW5_HOME'])
sys.path.insert(0,str(home/'scripts'))
import pcb_accept as accept
from pcb_transfer import compare_verified, read, digest, require

def metrics(d,local,profile):
    cam=d/'cam'
    g=read(d/'reopened-quality.json')
    pcb=digest(cam/'project/pcb/PCB.epcb2')
    gerber=digest(cam/'gerber.zip')
    require(pcb==g['board_sha256']==digest(d/'review/board/pcb/PCB.epcb2'),'PCB')
    require(g['rules_sha256']==profile['rules'] and g['geometry']=='PASS','rules')
    source=read(d/'result.json')
    require(source['native']['pcb']==pcb and gerber==source['cam']['gerber'],'native')
    for name in ('save','reopen'):
        r=read(d/'review'/(name+'.json'))
        require(r['after']==pcb and r['drc']['state']=='passed' and not r['drc']['totalCount']
                and not r['drc']['failedItems'] and not r['drc']['violations'],'native DRC')
        for key in ('ratlines','second'):
            w=r[key]
            require(not w['total'] and not w['items'] and w['hasMore'] is False,'ratlines')
    net=read(cam/'cam.json')
    ink=read(cam/'ink.json')
    require(net['gerber']==gerber==ink['sha256'] and ink['viaSubset']==g['counts']['vias'],'ink')
    require(net['nets']==profile['nets'] and net['ground_components']==1 and
            not any(net[k] for k in ('opens','shorts','missing')),'CAM')
    planes={}
    for key in ('normal','fine','no_shells'):
        p=planes[key]=read(local/('access-'+key+'.json'))
        require(p['board']==pcb and p['gerber']==gerber and p['shells']==(key!='no_shells'),'plane')
        accept.summary(p,profile,key)
    return g,net,ink,planes

def evaluate(root,folder,profiles):
    origin=root/'runs/gnd01'
    profile_path=root/'rules/LQ14F-B10-acceptance.json'
    require(digest(profile_path)==digest(accept.B10_PROFILE),'B10 acceptance profile drift')
    profile=read(profile_path)
    base=metrics(origin/'attempts/bridge01',origin/'report/bridge01',profile)
    target=metrics(folder,profiles,profile)
    g,net,ink,planes=target
    rows=accept.checklist({**accept.metrics(g),**accept.summary(planes['normal'],profile,'normal')},profile)
    require(len(rows)==28,'B10 checklist changed')
    transfer=compare_verified(base,target)
    return dict(profile=digest(profile_path),board=g['board_sha256'],gerber=net['gerber'],
                geometry=digest(folder/'reopened-quality.json'),checks=rows,passed=sum(r['passed'] for r in rows),
                transfer=transfer,full_pipeline='NOT_RUN',release=False,
                sources={n:digest(home/'scripts'/n) for n in ('pcb_accept.py','pcb_transfer.py','pcb_plane.py')})

if __name__=='__main__':
    print(json.dumps(evaluate(*(Path(x).resolve() for x in sys.argv[1:])),allow_nan=False))

