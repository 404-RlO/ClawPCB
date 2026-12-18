"""Run finite blank-to-native trials. Passing the routing checklist never releases production."""
import argparse
import json
import re
import sys
import subprocess
import shutil
from pathlib import Path

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
HOME=ROOT/'benchmark/results/LQ14F'
PROFILE=ROOT/'benchmark/constraints/LQ14F-B10-acceptance.json'
sys.path.insert(0,str(ROOT/'scripts'))
from pcb_accept import evaluate,read,digest


def save(path,data):
    with path.open('x',encoding='utf8') as file:
        json.dump(data,file,indent=2,allow_nan=False)


def schedule(batch,seeds,rounds):
    if not re.fullmatch('[A-Za-z0-9_-]+',batch) or not seeds or rounds<1 or len(set(seeds))!=len(seeds):
        raise ValueError('use a new batch, distinct seeds, and positive rounds')
    span=max(seeds)-min(seeds)+1
    if min(seeds)<1 or max(seeds)+(rounds-1)*span>=2**31:
        raise ValueError('invalid seed range')
    return [(batch if i==0 else f'{batch}-r{i+1}',[n+i*span for n in seeds]) for i in range(rounds)]


def decide(states,budget):
    if not states or not 1<=len(states)<=budget:
        raise ValueError('invalid round count')
    if states[-1]=='TARGET_MET':return 'TARGET_MET'
    if states[-1]!='CONTINUE':return 'BLOCKED'
    return 'PAUSED_BUDGET' if len(states)==budget else 'CONTINUE'


def restore_trials(source,out,seeds,stamp,*,relief=False):
    """Copy only raw trials, never prior native receipts, to a separate output tree."""
    retryable={'transfer returned 1'}
    if not relief:retryable.add('validate returned 1')
    stop=read(source/'stop.json')
    last=stop['runs'][-1]
    interrupted=stop['state']=='BLOCKED' and last.get('error') in retryable
    ground_failure=(relief and stop['state']=='PAUSED_BUDGET' and last['state']=='CONTINUE'
                    and bool({'p90_mm','worst_mm'}.intersection(last['failed'])))
    if (not (interrupted or ground_failure) or last['batch']!=source.name or
        last['seeds']!=seeds or stamp!=stop['profile_sha256']):
        raise ValueError('not a matching interrupted validation')
    manifest=read(source/'input.json')
    if 'placement' in manifest:
        from pcb_accept import verify_placement
        verify_placement(source,manifest)
    elif manifest['blank']!=read(PROFILE)['blank'] or manifest['preexisting_routes']!=0:
        raise ValueError('wrong route input')
    if relief and not (manifest.get('electrical') and manifest.get('return_aware') and len(seeds)==1):
        raise ValueError('plane relief requires one measured electrical route')
    files={}
    for key,expected in manifest['files'].items():
        if Path(key).name!=key or digest(source/key)!=expected:raise ValueError('changed input')
        files[key]=expected
    tags={f'K{seed}L' for seed in seeds}
    if {p.name.split('-')[0] for p in source.glob('K*L-quality.json')}!=tags:
        raise ValueError('incomplete trial set')
    for tag in sorted(tags):
        name=tag+'-quality.json'
        key=tag+'/pcb/PCB.epcb2'
        report=read(source/name)
        if digest(source/key)!=report['board_sha256'] or report['rules_sha256']!=read(PROFILE)['rules']:
            raise ValueError('changed trial')
        files[key]=report['board_sha256']
        files[name]=digest(source/name)
        project,=(source/tag).glob('*.eprj3')
        files[tag+'/'+project.name]=digest(project)
    out.mkdir()
    if 'placement' in manifest:
        for folder in ('Blank','D-template-cam','cam-source'):
            shutil.copytree(source/folder,out/folder)
    if 'crystal_fence' in manifest:
        for tag in tags:
            folder=tag+'-fence'
            (out/folder).mkdir()
            for name in ('unfenced.epcb2','candidate.epcb2','plan.json'):
                shutil.copyfile(source/folder/name,out/folder/name)
    for key,expected in files.items():
        target=out/key
        target.parent.mkdir(exist_ok=True,parents=True)
        shutil.copyfile(source/key,target)
        if digest(target)!=expected:raise ValueError('restore mismatch')
    manifest['replayed_from']=dict(batch=source.name,manifest=digest(source/'input.json'),
                                  stop=digest(source/'stop.json'),reuse='raw trials only')
    save(out/'input.json',manifest)
    if relief:
        from module_finish import relieve
        for tag in sorted(tags):relieve(source,out,tag)


def trial(name,seeds,stamp,channels=False,resume=None,joint=False,early=False,aware=False,electrical=None,via_cost=None,relief=False,co_plan=None,module_contract=None,placement=None,unguided=False,ramp=None,continued=None,fence=None):
    out=HOME/name
    def run(script,*params):
        print(name,script,*params,flush=True)
        subprocess.run([sys.executable,'-B',HERE/(script+'.py'),name,*params],check=True,cwd=ROOT)
    if resume is not None:
        restore_trials(HOME/resume,out,seeds,stamp,relief=relief)
    else:
        mode=['--return-aware'] if aware else ['--joint-early'] if early else ['--joint'] if joint else ['--channels'] if channels else []
        if placement:mode.extend(['--placement',placement])
        if fence:mode.extend(['--crystal-fence',str(fence.resolve())])
        if unguided:mode.append('--unguided')
        if ramp is not None:mode.extend(['--congestion-ramp',str(ramp)])
        if continued:mode.extend(['--continue-grid',continued])
        if electrical:mode.extend(['--electrical',str(electrical.resolve())])
        if co_plan:mode.extend(['--co-plan',co_plan])
        if module_contract:mode.extend(['--module-contract',str(module_contract.resolve())])
        if via_cost is not None:mode.extend(['--via-cost',str(via_cost)])
        run('fresh',*mode,'--seeds',*map(str,seeds))
        if fence:run('crystal_isolation',*map(str,seeds))
    run('validate')
    return finish_ranked(name,seeds,stamp)


def finish_ranked(name,seeds,stamp):
    out=HOME/name
    if digest(PROFILE)!=stamp or (out/'strict').exists():raise ValueError('changed profile or closed batch')
    ranking=read(out/'ranking.json')
    if set(ranking['candidates'])|set(ranking['rejected'])!={f'K{s}L' for s in seeds}:
        raise ValueError('incomplete trials')
    for tag in ranking['candidates']:
        if read(out/('probe-'+tag)/'proposal.json')['profile']!=stamp:raise ValueError('stale ground plan')
    def run(script,*params):
        print(name,script,*params,flush=True)
        subprocess.run([sys.executable,'-B',HERE/(script+'.py'),name,*params],check=True,cwd=ROOT)
    run('transfer','strict')
    run('assess','strict')
    if digest(PROFILE)!=stamp:
        raise ValueError('profile changed during search')
    result=evaluate(out,PROFILE)
    save(out/'checklist.json',result)
    files=[*HERE.glob('*.py'),*HERE.glob('*.h'),*(ROOT/'scripts').glob('pcb_*.py')]
    save(out/'complete.json',dict(seeds=seeds,versions={str(p.relative_to(ROOT)):digest(p) for p in files},
             selection=read(out/'ranking.json'),acceptance=read(out/'strict/acceptance.json'),checklist=result))
    return result


def run_search(plan,runner=trial):
    runs=[]
    stamp=digest(PROFILE)
    for name,seeds in plan:
        try:
            result=runner(name,seeds,stamp)
            row=dict(batch=name,seeds=seeds,state=result['state'],failed=result['failed'],ink=result['ink'])
        except (subprocess.CalledProcessError,ValueError,OSError,KeyError,TypeError,IndexError) as exc:
            error=f'{Path(exc.cmd[2]).stem} returned {exc.returncode}' if isinstance(exc,subprocess.CalledProcessError) else str(exc)
            row=dict(batch=name,seeds=seeds,state='BLOCKED',error=error)
        runs.append(row)
        state=decide([r['state'] for r in runs],len(plan))
        print(name,state,row,flush=True)
        if state!='CONTINUE':break
    return dict(state=state,profile_sha256=stamp,budget=len(plan),runs=runs,production_approved=False)


def apply_teardrops(result,*,output=None,protect=(),disabled=False):
    """Only the winning, verified routing batch enters finishing. Keep its strict ZIP."""
    if result['state']!='TARGET_MET':return result
    source=result['runs'][-1]['batch']
    name=output or source
    if disabled:
        return dict(result,finish='disabled',selected=source+'/strict')
    cmd=[sys.executable,'-B',HERE/'teardrops.py',source,name]
    for net in protect:cmd.append('--protect='+net)
    try:
        subprocess.run(cmd,check=True,cwd=ROOT)
        path=HOME/name/'teardrops'
        report=read(path/'checklist.json')
        folder=path/'project/pcb/PCB.epcb2'
        archive=path.parent/('B10-'+name+'-teardrops.zip')
        if (report['profile_sha256']!=result['profile_sha256'] or report['source']!=source or
                report['state']!='TARGET_MET' or report['failed'] or
                report['board']!=digest(folder) or report['comparison']['base']!=digest(HOME/source/'strict/project/pcb/PCB.epcb2')):
            raise ValueError('invalid post-route receipt')
        return dict(result,finish='teardrops',selected=name+'/teardrops',board=report['board'],
                    checklist=digest(path/'checklist.json'),archive=archive.name,archive_sha256=digest(archive))
    except (subprocess.CalledProcessError,OSError,ValueError,KeyError,TypeError) as exc:
        print('teardrop verification blocked',exc,flush=True)
        return dict(result,state='BLOCKED',finish='rejected',retained=source+'/strict')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('batch',help='new local batch id, no existing results')
    parser.add_argument('--placement',help='native-reopened placement batch under LQ14F, e.g. regions03')
    parser.add_argument('--continue-grid',help='recount and renegotiate the best grid of a blocked 160-pass solve')
    parser.add_argument('--unguided',action='store_true',help='same electrical constraints without risk/channel guidance')
    parser.add_argument('--congestion-ramp',type=int,help='negotiated occupancy price increment after pass 25 (1..50, default 4)')
    parser.add_argument('--co-plan',choices=['early','staged'],help='module reservations and transactional rerouting')
    parser.add_argument('--module-contract',type=Path,help='verify and consume an exported placement graph')
    parser.add_argument('--electrical',type=Path,help='v1 crystal profile, retained for all trials and CAM checks')
    parser.add_argument('--crystal-fence',type=Path,help='reserve bottom reference, synthesize and audit crystal fences')
    parser.add_argument('--via-cost',type=int,help='transition cost for fresh negotiation (100..5000)')
    parser.add_argument('--seeds',nargs='+',type=int,default=[101,102,103])
    parser.add_argument('--teardrops-from',help='finish an existing verified batch in a new directory without rerouting')
    parser.add_argument('--no-teardrops',action='store_true',help='keep the verified strict routing as the final output')
    parser.add_argument('--protect',action='append',default=[],help='exclude an additional sensitive net from teardrops')
    parser.add_argument('--relieve-plane',action='store_true',help='with --resume after a blocked transfer or failed ground target, open a measured ground channel')
    parser.add_argument('--resume',help='revalidate raw trials in a new batch after blocked validation or transfer')
    parser.add_argument('--return-aware',action='store_true',help='compare ground maps and build tangent corners')
    parser.add_argument('--joint-early',action='store_true',help='also steer the initial negotiated search (experimental)')
    parser.add_argument('--joint',action='store_true',help='joint corridor, bus heading and lane-order experiment')
    parser.add_argument('--channels',action='store_true',help='experimental global channel guidance')
    parser.add_argument('--rounds',type=int,default=2,help='maximum batches with distinct seed sets')
    args=parser.parse_args()
    if args.crystal_fence and (not args.placement or not args.electrical or args.resume or args.teardrops_from):
        parser.error('crystal fence requires a fresh placement and electrical rules')
    if args.continue_grid and (not re.fullmatch('[A-Za-z0-9_-]+',args.continue_grid) or not args.placement
                               or len(args.seeds)!=1 or args.rounds!=1 or args.resume or args.teardrops_from):
        parser.error('grid continuation requires one placement, one seed and one round')
    if args.congestion_ramp is not None and (not args.electrical or not 1<=args.congestion_ramp<=50):
        parser.error('use --electrical with a congestion ramp of 1..50')
    if args.placement and (not re.fullmatch('[A-Za-z0-9_-]+',args.placement) or not args.electrical):
        parser.error('use a local --placement batch with --electrical')
    if args.unguided and (args.channels or args.joint or args.joint_early or args.return_aware or args.resume or args.teardrops_from):
        parser.error('--unguided requires a new route without guidance')
    if args.co_plan and not (args.return_aware and args.electrical):parser.error('co-planning requires --return-aware and --electrical')
    if args.module_contract and not args.co_plan:parser.error('provide --co-plan')
    if args.relieve_plane and not args.resume:parser.error('plane relief requires --resume')
    if args.via_cost is not None and (not 100<=args.via_cost<=5000 or args.resume or args.teardrops_from):
        parser.error('via cost applies only to new routes and must be in 100..5000')
    if args.electrical and (args.resume or args.teardrops_from):
        parser.error('resumed trials and finish-only use their original electrical profile')
    if args.return_aware and args.joint_early:parser.error('use a common negotiation for both controls')
    try:plan=schedule(args.batch,args.seeds,args.rounds)
    except ValueError as exc:parser.error(str(exc))
    if args.placement:
        receipt=HOME/args.placement/'placement.json'
        if receipt.exists() and read(receipt).get('single_pass') and (len(plan)!=1 or len(args.seeds)!=1):
            parser.error('single-pass placement requires exactly one seed and round, no restart')
    if any((HOME/name).exists() for name,_ in plan):
        parser.error('choose an unused batch id')
    if args.resume is not None and (not re.fullmatch('[A-Za-z0-9_-]+',args.resume)
                                    or args.rounds!=1 or args.channels or args.joint or args.joint_early or args.return_aware):
        parser.error('resume requires a local batch and --rounds 1, retaining the original guidance')
    if args.teardrops_from is not None:
        source=args.teardrops_from
        if (not re.fullmatch('[A-Za-z0-9_-]+',source) or args.no_teardrops or args.resume or
            args.joint or args.channels or args.joint_early or args.return_aware):
            parser.error('finish-only requires a verified batch without routing flags')
        previous=evaluate(HOME/source,PROFILE)
        if previous!=read(HOME/source/'checklist.json') or previous['state']!='TARGET_MET':
            parser.error('source did not pass the frozen profile')
        result=dict(state='TARGET_MET',profile_sha256=digest(PROFILE),budget=0,production_approved=False,
                    runs=[dict(batch=source,state='TARGET_MET',reused_routing=True,ink=previous['ink'])])
    else:
        result=run_search(plan,lambda name,seeds,stamp:trial(name,seeds,stamp,args.channels,args.resume,args.joint,args.joint_early,args.return_aware,args.electrical,args.via_cost,args.relieve_plane,args.co_plan,args.module_contract,args.placement,args.unguided,args.congestion_ramp,args.continue_grid,args.crystal_fence))
        if args.continue_grid:result['continued_grid']=args.continue_grid
        if args.placement:
            result['placement']=args.placement
    result=apply_teardrops(result,output=args.batch if args.teardrops_from else None,
                           protect=args.protect,disabled=args.no_teardrops)
    out=HOME/args.batch
    out.mkdir(exist_ok=True)
    save(out/'stop.json',result)
    return {'TARGET_MET':0,'PAUSED_BUDGET':1,'BLOCKED':2}[result['state']]


if __name__=='__main__':
    raise SystemExit(main())
