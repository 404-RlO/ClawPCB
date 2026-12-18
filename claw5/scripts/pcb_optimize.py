"""Compose independent edit zones against a live board and enforce whole-board budgets."""
import argparse
import copy
import json
from pathlib import Path

if __package__:
    from .pcb_refine import (read, search, quality, evaluate, score, signature, prepare, propose,
                             Space, place_labels, pad_shape, Point, LineString, Reject)
else:
    from pcb_refine import (read, search, quality, evaluate, score, signature, prepare, propose,
                            Space, place_labels, pad_shape, Point, LineString, Reject)


def straighten(board, plan, spec):
    """Project a trace onto an axis only when the full new endpoint fits the same land."""
    protected=set(spec['locked_nets'])
    changes=[]
    for uid in spec.get('square_ends',[]):
        track,=[t for t in board['tracks'] if t.get('id')==uid]
        if track['net'] in protected:
            raise ValueError('Protected endpoint')
        pads=[pad_shape(p) for c in board['footprint'].values() for p in c['pins']
              if p['net']==track['net'] and p['layer'] in (track['l'],12)]
        trial=dict(track)
        del trial['id']
        axis=min(range(2),key=lambda i:abs(track['a'][i]-track['b'][i]))
        if not 0<abs(track['a'][axis]-track['b'][axis])<=spec['snap_mil']:
            raise ValueError('Outside snap tolerance')
        for end,other in [('a','b'),('b','a')]:
            xy=track[end].copy()
            xy[axis]=track[other][axis]
            if any(p.covers(Point(track[end])) and p.covers(Point(xy).buffer(track['w']/2)) for p in pads):
                trial[end]=xy
                break
        else:
            raise ValueError('Projection would detach the trace')
        space=Space(board,dict(spec,moves={}))
        space.check((LineString([trial['a'],trial['b']]).buffer(trial['w']/2),
                     track['net'],track['l'],'track'),[])
        board['tracks'].remove(track)
        board['tracks'].append(trial)
        plan['removeLines'].append(uid)
        plan['lines'].append(trial)
        changes.append(uid)
    return changes


def optimize(base,rules,spec,locks=()):
    board=copy.deepcopy(base)
    plan=dict(moves={},rotate180={},labels=dict(spec['labels']),lines=[],vias=[],removeLines=[],removeVias=[])
    old=quality(base,spec)
    report=dict(source=signature(base),spec_hash=signature(spec),rules_hash=signature(rules),
                locks=sorted(locks),baseline=old,baseline_cost=score(old,spec['weights']),
                tried=0,feasible=0,zones={},selected=None,status='KEEP_BASELINE')
    frozen=set(spec.get('locked_nets',[]))
    for name,local in spec['zones'].items():
        z=copy.deepcopy(local)
        z['locked_nets']=sorted(frozen|set(z.get('locked_nets',[])))
        z['labels']=plan['labels'].copy()
        if set(z['moves'])&set(plan['moves']) or set(z['remove_lines'])&set(plan['removeLines']):
            raise ValueError('Overlapping edit scopes')
        if z.get('remove_vias') or z.get('vias'):
            raise ValueError('Multi-zone mode requires fixed vias')
        result=search(board,rules,z,locks)
        report['tried']+=result['tried']
        report['feasible']+=result['feasible']
        report['zones'][name]={k:v for k,v in result.items() if k not in ('selected','rejected')}
        report['zones'][name]['rejections']=sorted(result['rejected'].items(),key=lambda x:-x[1])[:5]
        if not result['selected']:
            continue
        fixed=prepare(board,z)
        candidate,delta=propose(fixed,z,Space(fixed,z),result['parameters'],set(locks))
        if delta!=result['selected']:
            raise ValueError('Non-reproducible search')
        for ref,body in z.get('bodies',{}).items():
            if ref in z['moves'] and spec.get('bodies',{}).get(ref)!=body:
                raise ValueError('Missing global component envelope: '+ref)
        board=candidate
        for key in ('moves','rotate180','labels'):
            plan[key].update(delta[key])
        for key in ('lines','removeLines'):
            plan[key].extend(delta[key])
    report['squared']=straighten(board,plan,spec)
    merged=dict(spec,moves=plan['moves'],labels=plan['labels'],label_offsets={})
    for ref,(x,y) in plan['moves'].items():
        a,b=plan['labels'][ref]
        merged['label_offsets'][ref]=[[a-x,b-y]]
    # Include all actual pads and vias when rechecking merged labels.
    place_labels(board,merged,Space(board,dict(merged,moves={})),[])
    if evaluate(board,rules)['violations']:
        raise Reject('Merged layout violates electrical constraints')
    metrics=quality(board,spec)
    report['metrics']=metrics
    report['selected_cost']=score(metrics,spec['weights'])
    report['over_budget']=[k for k,v in spec.get('limits',{}).items() if metrics[k]>v]
    if not report['over_budget'] and report['selected_cost']<report['baseline_cost']:
        report.update(selected=plan,status='NEEDS_EDA_CHECK')
    return report


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    for key in ('geometry','rules','spec'):
        cli.add_argument(key,type=Path)
    cli.add_argument('--out',type=Path,required=True)
    cli.add_argument('--lock',action='append',default=[])
    a=cli.parse_args()
    result=optimize(read(a.geometry),read(a.rules),read(a.spec),a.lock)
    with a.out.open('x',encoding='utf8') as f:
        json.dump(result,f,indent=2,allow_nan=False)
    print(result['status'],result['metrics'])


if __name__=='__main__':
    main()
