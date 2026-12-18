"""Validate a fixed-layout routing experiment against a versioned acceptance profile."""
import argparse
from collections import Counter
import json
import math
from pathlib import Path
import re
import sys
import numpy as np

if __package__:
    from .pcb_transfer import compare_verified, digest, read, receipts, require
else:
    from pcb_transfer import compare_verified, digest, read, receipts, require

GOALS={'bends','stairs','short_between_bends','p90_mm','worst_mm'}
GUARD={'segments','short','vias','total_mm','via_short'} | {
    layer+'.'+k for layer in ('all','top','bottom')
    for k in ('hv_pct','long_count','long_mm','oblique_mm','longest_mm','excess_1mm')}
MODES={'normal','fine','no_shells'}
BENCHMARK=Path(__file__).resolve().parents[1]/'benchmark'
B10_PROFILE=BENCHMARK/'constraints/LQ14F-B10-acceptance.json'
B10_SOURCE=BENCHMARK/'cases/LQ14F-B10/pcb/PCB.epcb2'
B10_SOURCE_SHA='dc41162d71408e0f20d4f413e051df8747efe96a7fd386a43185fe5c8be5cdf8'


def _layout(path,*,blank=False):
    """Capture electrical and mechanical identity, ignoring only movable label styling."""
    sys.path.insert(0,str(BENCHMARK/'evaluator'))
    try:
        from lq14_board import KEEP,documents,designators,pinmap,table
    finally:
        sys.path.pop(0)
    docs=documents(path.read_text(encoding='utf-8-sig'))
    head,rows=docs[-1]
    if blank:
        require(all(h['type'] in KEEP for h,_ in rows) and
                all(b['layerId']==11 for _,b in table(rows,'POLY')),'input copper or unknown primitive')
    refs=designators(rows)
    components=table(rows,'COMPONENT')
    require(len(components)==len(refs) and {uid for uid,_ in components}==refs.keys(),'component coverage')
    poses={refs[uid]:(b['x'],b['y'],b['angle'],b['layerId'],b['locked']) for uid,b in components}
    fixed={name:p for name,p in poses.items() if p[-1]}
    require(all(p[3]==1 and not p[2]%90 and type(p[4]) is bool for p in poses.values()),'unsupported placement')
    invariants={}
    for kind in ('NET','PAD_NET','RULE_TEMPLATE','RULE','RULE_SELECTOR','LAYER','LAYER_PHYS','CANVAS','POLY'):
        pairs=table(rows,kind)
        require(len(pairs)==len(dict(pairs)),'duplicate '+kind)
        invariants[kind]=dict(pairs)
    invariants['ATTR']=sorted((b['parentId'],b['key'],b['value']) for _,b in table(rows,'ATTR'))
    # Native saves may renumber bookkeeping tickets, including ACTIVE_LAYER.
    invariants['FOOTPRINT']={h['uuid']:[(m['type'],m['id'],b) for m,b in r]
                             for h,r in docs if h['docType']=='FOOTPRINT'}
    invariants['COMPONENT']={uid:{k:v for k,v in b.items() if k not in ('x','y','angle')} for uid,b in components}
    invariants.update(uuid=head['uuid'],fixed=fixed,pins=pinmap(rows))
    return invariants,poses


def verify_placement(batch,manifest,board=None):
    """Bind an exported placement to its native source, this run's blank and masks."""
    meta=manifest['placement']
    require(isinstance(meta,dict) and re.fullmatch('[A-Za-z0-9_-]+',meta['batch']),'invalid placement source')
    source=batch.parent/meta['batch']
    require(source.resolve().parent==batch.parent.resolve() and source.resolve()!=batch.resolve(),'invalid placement path')
    report=source/'placement.json'
    require(digest(report)==meta['report'],'placement report changed')
    data=read(report)
    profile=read(B10_PROFILE)
    require(data['format']=='claw5.placement/v1' and data['units']=='mm' and data['status']=='UNROUTED'
            and data['source']==B10_SOURCE_SHA==digest(B10_SOURCE)
            and data.get('routing',profile['rules'])==profile['rules'],'wrong placement source or rules')
    blank=batch/'Blank/pcb/PCB.epcb2'
    stamp=digest(blank)
    require(manifest['unrouted'] is True and manifest['preexisting_routes']==0
            and stamp==manifest['blank']==data['board']==digest(source/'project/pcb/PCB.epcb2'),'placement board changed')
    for folder in (source/'project',batch/'Blank'):
        projects=list(folder.glob('*.eprj3'))
        require(len(projects)==1 and digest(projects[0])==meta['project'],'placement project changed')
    masks=[p for p in (batch/'D-template-cam').iterdir() if p.suffix.upper() in ('.GTO','.GTS')]
    require(sorted(p.suffix.upper() for p in masks)==['.GTO','.GTS'] and
            {p.name:digest(p) for p in masks}==meta['cam'],'placement CAM changed')
    identity,poses=_layout(blank,blank=True)
    require(identity==_layout(B10_SOURCE,blank=True)[0],'B10 netlist, footprint, lock, outline or rule drift')
    require(sorted(identity['fixed'])==data['locks'] and len(poses)==profile['parts'],'placement locks')
    chosen=data['selected']
    require(type(chosen) is int and 0<=chosen<len(data['candidates']),'invalid placement selection')
    selected=data['candidates'][chosen]['parts']
    canvas,=identity['CANVAS'].values()
    require(poses.keys()==selected.keys() and all(a%360==selected[name][2] and
            math.dist(((x-canvas['originX'])*.0254,(y-canvas['originY'])*.0254),selected[name][:2])<1e-5
            for name,(x,y,a,_,_) in poses.items()),'placement candidate mismatch')
    native=data['native']
    require(native and native['save']==native['reopen'] and native['reopen']['sha256']==stamp,'placement reopen mismatch')
    for phase in ('save','reopen'):
        raw=read(source/(phase+'.json'))
        rat,drc=raw['ratlines'],raw['drc']
        summary=native[phase]
        require(raw['count']==summary['count']==len(poses) and rat['hasMore'] is False
                and rat['total']==len(rat['items'])==summary['ratlines']
                and not drc['failedItems'] and drc['state']==summary['state']
                and drc['totalCount']==len(drc['violations'])==summary['drc']
                and dict(Counter(v['errorType'] for v in drc['violations']))==summary['by_type']
                and not set(summary['by_type'])-{'No Connection'},'invalid native placement receipt')
        parts=json.loads(raw['netlist'])['components']
        require(len(parts)==len(poses) and identity['pins']=={
            b['props']['Designator']:{k:v['net'] for k,v in b['pinInfoMap'].items()}
            for b in parts.values()},'native placement netlist drift')
    if board is not None:
        require(_layout(board)==(identity,poses),'routed placement drift')
    return blank


def _grid_segments(root,manifest,zones):
    """Only the computed pairs and regenerated guards may precede negotiation."""
    shift=manifest['shift_mm']
    origin=read(root/'grid-origin.json')
    require(0<=shift<.1 and shift==origin['shift_mm']
            and next((p['shift_mm'] for p in origin['phases'] if not p['blocked']),None)==shift,
            'grid origin mismatch')
    if manifest.get('joint'):
        require(read(root/'channels.json')['joint']['shift_mm']==shift,'channel grid origin')
    pads=(root/'pads-only.txt').read_text().splitlines()
    rows=(root/'grid.txt').read_text().splitlines()
    require(len(pads)==manifest['pads'] and rows[:len(pads)]==pads
            and all(p.startswith('P ') for p in pads),'pad grid mismatch')
    numbers={int(p.split()[1]):p.split()[2] for p in pads if p.split()[1]!='-1'}
    pairs=read(root/'computed-pairs.json')
    config=read(BENCHMARK/'constraints/LQ14F-B10-routing.json')
    require(set(pairs)=={n for g in config['match_groups'] for n in g['nets']},'unexpected pair grid')
    def segments(net,points):
        for (x,y),(u,v) in zip(points,points[1:]):
            yield net,round(x,6),round(y,6),round(u,6),round(v,6)
    expected=Counter(p for z in zones for p in segments(z['ground'],z['guard']))
    for net,points in pairs.items():
        require(len(points)>1,'empty pair')
        expected.update(segments(net,points))
    actual=Counter()
    for line in rows[len(pads):]:
        tag,number,x,y,u,v=line.split()
        require(tag=='L' and int(number) in numbers,'unknown grid record')
        actual.update(segments(numbers[int(number)],[(float(x)+shift,float(y)),(float(u)+shift,float(v))]))
    require(expected==actual,'unaccounted grid copper')


def _continued_grid(root,manifest):
    """Keep failed negotiation evidence distinct from the conflict-free reroute."""
    record=manifest.get('continued_grid')
    if not record:
        require(not {'conflicts.txt','close.c'}.intersection(manifest['files']),'missing continuation')
        return
    require({'conflicts.txt','close.c'}<=manifest['files'].keys() and
            re.fullmatch('[A-Za-z0-9_-]+',record['batch']) and re.fullmatch('[0-9]+',record['key']),
            'invalid continued solve')
    source=root.parent/record['batch']
    key=record['key']
    require(source.resolve().parent==root.resolve().parent and source.resolve()!=root.resolve(),
            'invalid negotiation source')
    for k,name in dict(manifest='input.json',stop='stop.json',run=f'runY{key}.json',
                       log=f'logY{key}.txt',routes=f'rY{key}.txt').items():
        require(digest(source/name)==record[k],'changed parent '+k)
    original=read(source/'input.json')
    require('continued_grid' not in original and original['blank']==manifest['blank']
            and original['placement']['report']==manifest['placement']['report']
            and read(source/'stop.json')['state']=='BLOCKED' and read(source/f'runY{key}.json')['status']==1,
            'invalid failed negotiation')
    if __package__:
        from .pcb_crystal_place import grid_equivalent
    else:
        from pcb_crystal_place import grid_equivalent
    for k,v in original['files'].items():
        require(Path(k).name==k and digest(source/k)==v and (k=='placement-cam.json'
                or manifest['files'][k]==v or (manifest.get('crystal_fence')
                and grid_equivalent(source,root,k))),'changed grid input '+k)
    def totals(batch):
        rows=re.findall(r'^(\d+): (\d+) nets (\d+) conflicts',(batch/f'logY{key}.txt').read_text(),re.M)
        require([int(r[0]) for r in rows]==list(range(1,len(rows)+1)),'nonconsecutive negotiation')
        return [int(row[2]) for row in rows]
    initial=totals(source)
    require(len(initial)==160 and min(initial)==record['conflicts']>0 and record['extra_passes']==24,
            'wrong conflict checkpoint')
    if manifest.get('replayed_from'):
        prior=manifest['replayed_from']
        require(re.fullmatch('[A-Za-z0-9_-]+',prior['batch']),'invalid replay')
        root=root.parent/prior['batch']
        require(digest(root/'input.json')==prior['manifest'],'changed replay')
    final=totals(root)
    require(2<=len(final)<=25 and final[0]==min(initial) and final[-1]==0
            and read(root/f'runY{key}.json')['status']==0,'incomplete conflict closure')


def verify_clock_reservation(source,report,profile,lanes):
    """Bind the early geometry search to the placement and the routed bottom lane."""
    if 'crystal_preflight' not in report:
        return
    plan=report['crystal_preflight']
    trace=source/'clock-search.json'
    require(plan['status']=='PLANNED' and profile and plan['profile']==profile
            and digest(trace)==plan['search'],'changed crystal preflight')
    options=read(trace)['options']
    index=plan['rank']
    require(type(index) is int and 0<=index<len(options)==report['crystal_options'],
            'invalid crystal rank')
    chosen=options[index]
    result=report['candidates'][report['selected']]
    proposal=result['isolation_plan']
    expected={p for zone in report['electrical']['zones'] for p in zone['parts']}
    require(chosen['parts']=={k:result['parts'][k] for k in expected}
            and chosen['probe']['status']==proposal['status']=='PLANNED'
            and chosen['probe']['lanes']==proposal['lanes'],'crystal candidate drift')
    # Native poses are quantized in mil. Do not accept another exit or bridge.
    require(len(lanes)==len(proposal['lanes'])>0,'reference lane count')
    for before,after in zip(proposal['lanes'],lanes):
        a,b=before['points']
        c,d=after['points']
        require(before['zones']==after['zones'] and math.dist(a,c)<.0001
                and math.dist(b,d)<.0001,'changed crystal reference lane')


def _placement_inputs(root,manifest,placement):
    """Recheck the native mask export and the files consumed by the routing grid."""
    require({'placement-cam.json','poses.json','pos9.json','electrical-plan.json','rules.electrical.json'}
            <=manifest['files'].keys(),'incomplete placement inputs')
    original_path=sys.path.copy()
    sys.path.insert(0,str(BENCHMARK/'evaluator/fresh_route'))
    try:
        from placement_cam import verify_cam
    finally:
        sys.path[:]=original_path
    cam=verify_cam(root)
    meta=manifest['placement']
    require(cam['blank']==manifest['blank'] and cam['project']==meta['project'],'wrong CAM source')
    report=read(root.parent/meta['batch']/'placement.json')
    if 'crystal_preflight' in report:
        verify_clock_reservation(root.parent/meta['batch'],report,manifest.get('crystal_fence'),
                                 read(root/'reference-lanes.json'))
    electrical=read(root/'electrical-plan.json')
    require(report['electrical']==electrical and electrical['board']==manifest['blank']
            and electrical['profile']==manifest['electrical'],'wrong placement electrical plan')
    require('grid-origin.json' in manifest['files'],'grid origin missing')
    _grid_segments(root,manifest,electrical['zones'])
    _continued_grid(root,manifest)
    identity,poses=placement
    canvas,=identity['CANVAS'].values()
    require(read(root/'poses.json')=={name:list(p[:4]) for name,p in poses.items()}
            and read(root/'pos9.json')=={name:[(x-canvas['originX'])*.0254,(y-canvas['originY'])*.0254,a]
                 for name,(x,y,a,_,_) in poses.items()},'router placement mismatch')


def valid_number(x):
    return type(x) in (float,int) and math.isfinite(x) and x>=0


def checklist(actual,profile):
    """Each row is a veto. No averaging or score offsets."""
    rows=[]
    for section,keys in [('goals',GOALS),('guard',GUARD)]:
        require(set(profile[section])==keys,'missing or unexpected targets')
        for key,limit in profile[section].items():
            value=actual[key]
            require(valid_number(value) and valid_number(limit),'invalid metric: '+key)
            minimum=key.endswith('.hv_pct')
            gap=limit-value if minimum else value-limit
            rows.append(dict(section=section,metric=key,actual=value,limit=limit,
                             op='>=' if minimum else '<=',passed=gap<=1e-8,gap=round(max(0,gap),6)))
    return rows


def summary(p,profile,mode):
    require(p['step']==profile['grids'][mode] and p['erosion']==profile['erosion'],'wrong plane model')
    lengths=[v['mm'] for v in p['pins'].values()]
    require(len(lengths)==profile['pins']>0 and all(map(valid_number,lengths)),'pin data')
    p90=float(np.percentile(lengths,90))
    require(abs(p90-p['p90'])<1e-7 and max(lengths)==p['worst'],'inconsistent pin summary')
    return dict(p90_mm=p90,worst_mm=max(lengths))


def metrics(g):
    data={**g['counts'],'stairs':g['stairs']['count'],'via_short':g['stairs']['via_short']}
    direction=g['direction']
    for layer in ('all','top','bottom'):
        values=direction if layer=='all' else direction[layer]
        data.update({layer+'.'+k:v for k,v in values.items() if layer+'.'+k in GUARD})
    return data


def measured_rank(geo,models,profile):
    require(set(models)==MODES and all(valid_number(a[k]) for a in models.values()
            for k in ('p90','worst')),'incomplete measurements')
    normal=models['normal']
    count=geo['counts']
    rows=checklist(dict(metrics(geo),p90_mm=normal['p90'],worst_mm=normal['worst']),profile)
    guard=[r['metric'] for r in rows if r['section']=='guard' and not r['passed']]
    # Both groups are hard limits for acceptance. Prioritise drafts that
    # already meet both, then remediable deficits in a measured draft.
    ratios=[max(v['p90']/profile['goals']['p90_mm'],v['worst']/profile['goals']['worst_mm']) for v in (models[k] for k in ('normal','fine','no_shells'))]
    return [int(bool(guard) or ratios[0]>1), int(ratios[0]>1),len(guard),
            max(1.,max(ratios)),count['short_between_bends'],geo['stairs']['count'],
            count['bends'],count['vias'],count['total_mm']]


def check_joint(report):
    """Require an unambiguous set of lanes tied to the recorded grid."""
    plan=report['joint']
    n,h,w=report['shape']
    pitch=report['pitch']
    step=plan['spacing']
    require(all(type(i) is int and i>0 for i in (n,h,w,pitch,step)),'invalid bus grid')
    assigned=set()
    for band in plan['bundles']:
        axis=band['axis']
        require(axis in (0,1) and 0<=band['start']<band['end']<(h if axis else w)*pitch,
                'invalid bus span')
        lanes=band['lanes']
        require(len(lanes)>=2,'singleton bus')
        last=None
        for lane in lanes:
            i,pos=lane['id'],lane['position']
            require(type(i) is int and 0<i<n and str(i) in plan['names'] and
                    plan['names'][str(i)] not in assigned,'invalid bus member')
            require(0<=pos<(w if axis else h)*pitch and (last is None or pos-last==step),
                    'invalid lane order')
            assigned.add(plan['names'][str(i)])
            last=pos


def _crystal_check(root,folder,manifest,board,gerber,tag):
    """A top-layer CAM_PASS alone cannot satisfy a fenced experiment."""
    required={'fence-rules.json','reference-lane.bin','reference-lanes.json'}
    if not ('crystal_fence' in manifest or required.intersection(manifest['files']) or
            (root/'fence-rules.json').exists() or (folder/'isolation.json').exists()):
        return
    require(required<=manifest['files'].keys() and
            manifest.get('crystal_fence')==manifest['files']['fence-rules.json'],'missing fence manifest')
    cfg=read(root/'fence-rules.json')
    if cfg.get('reserve_rails'):
        require({'crystal-rails.json','fence-keep.bin'}<=manifest['files'].keys(),'missing rail reservation')
    receipt=read(folder/'isolation.json')
    require(receipt['status']=='PASS' and receipt['board']==board and receipt['gerber']==gerber
            and receipt['tag']==tag and receipt['profile']==manifest['crystal_fence'] and
            receipt['plan']==digest(root/(tag+'-fence')/'plan.json') and set(receipt['checks'])==MODES,
            'stale crystal isolation')
    # Recompute the guard geometry, via contacts and actual return paths from this export.
    old=sys.path[:]
    try:
        sys.path.insert(0,str(BENCHMARK/'evaluator/fresh_route'))
        from crystal_isolation import verify_native
        from ground_cam import topology
        models={key:read(folder/('access-'+key+'.json')) for key in MODES}
        actual=verify_native(folder,topology(folder),models)
        require(receipt==json.loads(json.dumps(actual)),'crystal metrics drift')
    finally:
        sys.path[:]=old


def evaluate(root,profile_path):
    profile=read(profile_path)
    manifest=read(root/'input.json')
    placement=None
    if 'placement' in manifest:
        require(digest(profile_path)==digest(B10_PROFILE),'placement requires the frozen B10 profile')
        placement=_layout(verify_placement(root,manifest),blank=True)
    else:
        require(manifest['unrouted'] is True and manifest['preexisting_routes']==0 and
                manifest['blank']==profile['blank'],'wrong blank or pre-routed input')
    require({'grid.txt','pads-only.txt','route.c','local.c','computed-pairs.json'}<=manifest['files'].keys(),
            'incomplete input manifest')
    for name,expected in manifest['files'].items():
        require(Path(name).name==name and digest(root/name)==expected,'input changed: '+name)
    if placement:
        _placement_inputs(root,manifest,placement)
    if manifest.get('channels'):
        require(manifest.get('guidance') and {'channels.bin','channels.json'}<=manifest['files'].keys(),
                'missing channel guidance')
    if manifest.get('joint'):
        require(manifest.get('channels'),'missing joint guidance')
        check_joint(read(root/'channels.json'))
    ranking=read(root/'ranking.json')
    tag=ranking['selected']
    require(tag==min(sorted(ranking['candidates']),key=ranking['candidates'].get) and
            Path(tag).name==tag,'selection')
    base,end=root/'Initial',root/'strict'
    if manifest.get('selection')=='refilled-v1' or (base/'allocation.json').exists():
        require('observations' in ranking,'missing measured selection')
    if 'observations' in ranking:
        qualified={p.name.split('-')[0] for p in root.glob('K*L-quality.json') if read(p)['geometry']=='PASS'}
        require(qualified==set(ranking['observations']),'missing qualified trial')
        observations=ranking['observations']
        require(set(observations)==set(ranking['candidates']),'trial coverage')
        for key,record in observations.items():
            require(Path(key).name==key and record['folder'] in ('probe-'+key,'placed-'+key),'candidate name')
            raw=root/key/'pcb/PCB.epcb2'
            probe=root/('probe-'+key)
            tested=root/record['folder']
            require(digest(raw)==record['raw']==digest(probe/'trial.epcb2'),'trial lineage')
            if placement:
                for pcb in {raw,probe/'project/pcb/PCB.epcb2',tested/'project/pcb/PCB.epcb2'}:
                    require(_layout(pcb)==placement,'candidate placement drift')
            tested_receipts=receipts(tested)
            actual,_,_,models=tested_receipts
            require(record['board']==actual['board_sha256'] and record['gerber']==models['normal']['gerber'],'stale observation')
            require(record['models']=={k:dict(p90=v['p90'],worst=v['worst']) for k,v in models.items()},'metrics changed')
            for k,v in models.items():summary(v,profile,k)
            require(measured_rank(actual,record['models'],profile)==ranking['candidates'][key],'ranking drift')
            if tested!=probe:
                original_receipts=receipts(probe)
                original=original_receipts[0]
                decision=read(tested/'allocation.json')
                require(decision['board']==original['board_sha256'] and decision['profile']==digest(profile_path)
                        and decision['achievable'] and decision==read(probe/'proposal.json'),'allocation lineage')
                require(decision['gerber']==digest(probe/'gerber.zip') and
                        actual['counts']['vias']==decision['final_vias'],'allocation inputs')
                errors={k:max(abs(port['mm']-decision['models'][k]['pins'][pin])
                              for pin,port in model['pins'].items()) for k,model in models.items()}
                require(errors==read(tested/'prediction-error.json'),'prediction mismatch')
                transition=compare_verified(original_receipts,tested_receipts)
                require(not (set(transition['style_issues'])-{'vias'}) and not any(transition['plane_issues'].values())
                        and actual['counts']['vias']<=profile['guard']['vias'],'allocation violation')
        selected=root/observations[tag]['folder']
        require(digest(selected/'trial.epcb2')==digest(base/'trial.epcb2') and
                observations[tag]['board']==digest(base/'project/pcb/PCB.epcb2'),'selection lineage')
    else:
        require(digest(root/tag/'pcb/PCB.epcb2')==digest(base/'trial.epcb2'),'selection lineage')
    evidence={f:receipts(f) for f in (base,end)}
    result=compare_verified(evidence[base],evidence[end])
    require(result==read(end/'acceptance.json'),'stale comparison')
    require(read(end/'policy.json')['parent']==result['base'],'unrelated base')
    require(set(profile['grids'])==MODES,'incomplete grids')
    samples={}
    for f in [base,end]:
        g,cam,ink,ports=evidence[f]
        if placement:
            for pcb in (f/'trial.epcb2',f/'project/pcb/PCB.epcb2'):
                require(_layout(pcb)==placement,'routed placement drift')
        trial=read(f/'trial.json')
        require(trial['geometry']=='PASS' and trial['board_sha256']==digest(f/'trial.epcb2'),'trial')
        stats=read(f/'native.json')['stats']
        if 'co_plan' in manifest or 'modules.json' in manifest['files'] or (root/'modules.json').exists():
            binding=manifest.get('co_plan',{})
            require({'modules.json','corridors.json','reserved.bin','dispatch.c'}<=manifest['files'].keys()
                    and binding.get('plan')==manifest['files']['corridors.json']
                    and binding.get('contract')==manifest['files']['modules.json'],'missing module plan')
            modules=read(root/'modules.json')
            graph=read(root/'corridors.json')
            parts=[r for block in modules['modules'].values() for r in block['members']]
            require(len(set(parts))==len(parts)==profile['parts'] and
                    modules['nets'].keys()==graph['nets'].keys() and len(graph['nets'])==profile['nets']
                    and modules['electrical']==read(root/'rules.electrical.json'),'module coverage')
            require(read(f/'module-audit.json')==dict(contract=binding['contract'],plan=binding['plan'],
                    modules=len(modules['modules']),nets=profile['nets'],parts=profile['parts'],
                    gerber=cam['gerber'],board=g['board_sha256']),'stale module receipt')
        if 'electrical' in manifest or 'rules.electrical.json' in manifest['files'] or (root/'rules.electrical.json').exists():
            require({'rules.electrical.json','electrical-plan.json','electrical.bin'}<=manifest['files'].keys()
                    and manifest.get('electrical')==manifest['files']['rules.electrical.json'],'missing electrical profile')
            receipt=read(f/'electrical.json')
            require(receipt['profile']==manifest['electrical'] and receipt['status']=='CAM_PASS' and
                    receipt['board']==digest(f/'project/pcb/PCB.epcb2')==g['board_sha256'] and
                    receipt['gerber']==cam['gerber'] and receipt['issues']==[],'stale electrical review')
        _crystal_check(root,f,manifest,g['board_sha256'],cam['gerber'],tag)
        require(g['rules_sha256']==profile['rules']==trial['rules_sha256'],'wrong rules')
        require(cam['nets']==stats['nets']==manifest['nets']==profile['nets'] and
                stats['parts']==manifest['parts']==profile['parts'] and
                stats['sha256']==g['board_sha256'],'coverage')
        for a in [trial,g]:
            require(len(a['match_groups'])==profile['matched_pairs'] and all(
                group['within_limit'] is True and 0<=group['skew_mil']<=group['max_skew_mil']
                for group in a['match_groups']),'pair skew')
        samples[f.name]={k:summary(v,profile,k) for k,v in ports.items()}
    current=samples[end.name]
    rows=checklist({**metrics(g),**current['normal']},profile)
    # Gates for alternate raster/shell models are relative to the same run's initial board.
    failures=[r['metric'] for r in rows if not r['passed']]
    if not result['eligible']:
        failures.append('same_run_regression')
    state='TARGET_MET' if not failures else 'CONTINUE'
    return dict(state=state,profile=profile['name'],profile_sha256=digest(profile_path),
                **({'crystal_fence':manifest['crystal_fence'],'isolation':digest(end/'isolation.json')}
                   if 'crystal_fence' in manifest else {}),
                **({'placement':manifest['placement'],'blank':manifest['blank']} if placement else {}),
                **({'continued_grid':manifest['continued_grid']} if 'continued_grid' in manifest else {}),
                **({'electrical':manifest['electrical']} if 'electrical' in manifest else {}),
                selected=tag,board=result['candidate'],comparison=result,ground=samples,
                checks=rows,failed=failures,ink=ink['status'],production_approved=False)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('batch',type=Path)
    p.add_argument('profile',type=Path)
    a=p.parse_args()
    try:
        result=evaluate(a.batch,a.profile)
    except (OSError,KeyError,ValueError,TypeError,IndexError) as exc:
        result=dict(state='BLOCKED',error=str(exc),production_approved=False)
    print(json.dumps(result,indent=2,allow_nan=False))
    return {'TARGET_MET':0,'CONTINUE':1,'BLOCKED':2}[result['state']]


if __name__=='__main__':
    raise SystemExit(main())
