"""Select a fresh route before opening any historical comparison results."""
import sys, shutil, argparse, re, json
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'b10_ground'))
from experiment import HOME,PCB,check,sha,read,table,load,save,pinmap,geometry,run_checked
from access import layout
from ground_cam import features,sh,artwork


from pcb_accept import measured_rank

def check_initial(folder):
    r=read(folder/'project'/PCB)
    src=HOME/'phase3/Blank'/PCB
    manifest=load(folder.parent/'input.json')
    if 'placement' in manifest:
        from pcb_accept import verify_placement
        src=verify_placement(folder.parent,manifest,folder/'project'/PCB)
    check(sha(src)==manifest['blank'] and manifest['preexisting_routes']==0,'source')
    before=read(src)
    check(pinmap(r)==pinmap(before) and layout(r)==layout(before),'fixed placement')
    for name in ('RULE','RULE_SELECTOR','PAD_NET'):
        check(dict(table(before,name))==dict(table(r,name)),name)
    return r

def evidence(f):
    board=f/'project'/PCB
    trial=f/'trial.epcb2'
    shutil.copyfile(board,trial)
    g=geometry(trial)
    save(f/'trial.json',g)
    check(g['geometry']=='PASS','trial geometry')
    from electrical import gate,cam_gate
    gate(f.parent,trial)
    coordinated = 'co_plan' in load(f.parent/'input.json')
    if coordinated:
        from co_plan import verify
        verify(f.parent,trial)
    run_checked(f,check_initial(f))
    for phase in ('save','reopen'):
        r=load(f/(phase+'.json'))
        check(r['drc']['state']=='passed' and not r['drc']['totalCount'] and not r['drc']['failedItems'],'DRC')
        check(all(not any(r[k][x] for x in ['total','items','hasMore'])for k in ('ratlines','second')),'airwires')
    check(load(f/'saved.json')['geometry']=='PASS','saved geometry')
    from ground_cam import inspect_export
    from assess import assess
    copper=inspect_export(f)
    cam=copper[0]
    check(cam['nets']==108 and cam['ground_components']==1 and not any(cam[k]for k in ['opens','shorts','missing']),'CAM')
    cam_gate(f,copper)
    if coordinated:
        save(f/'module-audit.json',dict(verify(f.parent,board),gerber=sha(f/'gerber.zip')))
    verified=assess(f,copper)
    if 'crystal_fence' in load(f.parent/'input.json'):
        from crystal_isolation import verify_native
        shield=verify_native(f,copper,verified[-1])
        save(f/'isolation.json',shield)
        print(f.name,'crystal isolation',shield['status'],shield['checks']['normal']['issues'],flush=True)
        check(shield['status']=='PASS','crystal isolation')
    return verified,copper


def choose(dest,preview=False):
    from refill import refill,prepare_design
    from pcb_transfer import receipts
    profile=load(HERE.parents[1]/'constraints/LQ14F-B10-acceptance.json')
    choices={}
    observations={}
    tested={}
    failures={}
    for path in sorted(dest.glob('K*L-quality.json')):
        tag=path.name.split('-')[0]
        g=load(path)
        check(g['board_sha256']==sha(dest/tag/PCB),'stale trial')
        if g['geometry']!='PASS':
            failures[tag]='geometry'
            continue
        # A broken native receipt is a failed run, never a reason to hide a trial.
        probe,verified,copper=refill(dest,tag,details=True)
        candidate,measured=prepare_design(dest,tag,probe,profile,verified,copper)
        saved,_,_,models=measured
        del copper,verified,measured
        tested[tag]=candidate
        observations[tag]=dict(folder=candidate.name,board=saved['board_sha256'],gerber=models['normal']['gerber'],
            raw=sha(dest/tag/PCB),models={k:dict(p90=v['p90'],worst=v['worst']) for k,v in models.items()})
        choices[tag]=measured_rank(saved,observations[tag]['models'],profile)
    check(choices,'no verified candidate')
    best=min(sorted(choices),key=choices.get)
    report=dict(candidates=choices,observations=observations,selected=best,rejected=failures)
    if preview:return report
    save(dest/'ranking.json',report)
    print(choices,best,flush=True)
    shutil.copytree(tested[best],dest/'Initial')
    check_initial(dest/'Initial')
    receipts(dest/'Initial')
    from assess import package
    package(dest/'Initial')


def diagnose(source,tag,out):
    """Measure a rejected trial in isolation. No ranking, recovery or release."""
    from teardrops import copy_inputs
    from ground_cam import inspect_export
    from electrical import inspect,cam_gate
    from transfer import measure
    from pcb_accept import _placement_inputs,_layout
    board=source/tag/PCB
    trial=load(source/(tag+'-quality.json'))
    check(load(source/'stop.json')['state']=='BLOCKED' and trial==json.loads(json.dumps(geometry(board))),
          'expected a matching rejected board')
    _placement_inputs(source,load(source/'input.json'),_layout(source/'Blank'/PCB,blank=True))
    out.mkdir()
    copy_inputs(source,out)
    f=out/('probe-'+tag)
    f.mkdir()
    shutil.copytree(source/tag,f/'project')
    shutil.copyfile(board,f/'trial.epcb2')
    save(f/'trial.json',trial)
    save(out/'stop.json',dict(state='BLOCKED',production_approved=False,diagnostic_only=True,
         source=source.name,tag=tag,board=sha(board),stop=sha(source/'stop.json')))
    run_checked(f,check_initial(f))
    check_initial(f)
    copper=inspect_export(f)
    info=copper[0]
    report=inspect(f/'project'/PCB,out/'rules.electrical.json')
    save(f/'electrical-geometry.json',report)
    if info['ground_components']==1 and not any(info[k] for k in ('missing','opens','shorts')):
        if report['status']=='GEOMETRY_PASS':cam_gate(f,copper)
        for mode,step,shells in [('normal',.05,True),('fine',.025,True),('no_shells',.05,False)]:
            result=measure(f,step,shells)
            save(f/('access-'+mode+'.json'),result)
            print(mode,result['p90'],result['worst'],flush=True)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('batch')
    p.add_argument('--diagnose',nargs=2,metavar=('REJECTED_TAG','NEW_BATCH'),help='isolated native measurements, always blocked')
    args=p.parse_args()
    check(re.fullmatch('[A-Za-z0-9_-]+',args.batch),'batch')
    if args.diagnose:
        tag,dest=args.diagnose
        check(re.fullmatch('K[0-9]+L',tag) and re.fullmatch('[A-Za-z0-9_-]+',dest),'diagnostic paths')
        diagnose(HOME/args.batch,tag,HOME/dest)
    else:
        choose(HOME/args.batch)
