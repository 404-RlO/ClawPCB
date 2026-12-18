"""Search local EasyEDA layout and routing alternatives. Input coordinates in mil, distances in mm."""
import argparse
import copy
import hashlib
import itertools
import json
import math
from collections import defaultdict
from pathlib import Path

from shapely import STRtree, affinity
from shapely.geometry import LineString, Point, box

if __package__:
    from .pcb_constraints import MM, evaluate, read
else:
    from pcb_constraints import MM, evaluate, read


class Reject(ValueError):
    """A candidate violates a constraint. Do not ignore invalid configuration errors."""


def signature(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, allow_nan=False).encode()).hexdigest()


def bends(tracks):
    """Count real changes of direction at degree-two vertices, not editor line splits."""
    rays = defaultdict(list)
    for t in tracks:
        for a, b in [(t['a'], t['b']), (t['b'], t['a'])]:
            key = (t['net'], t['l'], *(round(x, 4) for x in a))
            rays[key].append(math.atan2(b[1]-a[1], b[0]-a[0]))
    return sum(len(r) == 2 and math.cos(r[1]-r[0]) > -.999999 for r in rays.values())


def options(a, b):
    """Shortest horizontal/vertical and 45-degree alternatives, without zero-length stubs."""
    dx, dy = b[0]-a[0], b[1]-a[1]
    d = min(abs(dx), abs(dy))
    if math.dist(a, b) < .0001:
        raise Reject('coincident endpoints')
    if d < .0001 or abs(abs(dx)-abs(dy)) < .0001:
        return [[a, b]]
    u, v = math.copysign(d, dx), math.copysign(d, dy)
    return [[a, (a[0]+u, a[1]+v), b], [a, (b[0]-u, b[1]-v), b]]


def paths(a, b, step=0):
    # Slide the diagonal or split it at both ends without increasing octilinear length.
    yield from options(a, b)
    if not step:
        return
    if type(step) is not int or step < 1:
        raise ValueError('Invalid routing grid')
    dx,dy=(round(y-x,5) for x,y in zip(a,b))
    i=int(abs(dy)>abs(dx))
    long,short=abs((dx,dy)[i]),abs((dy,dx)[i])
    if not short or long==short:
        return
    for axis,span in [(i,long-short),(1-i,short)]:
        unit=[math.copysign(1,dx),math.copysign(1,dy)]
        if axis==i:
            unit[1-i]=0
        for offset in sorted({span/2,*range(step,math.ceil(span),step)}):
            if not 0<offset<span:
                continue
            yield [a,tuple(round(x+offset*u,4) for x,u in zip(a,unit)),
                   tuple(round(x-(span-offset)*u,4) for x,u in zip(b,unit)),b]


def quality(board, spec):
    parts = board['footprint']
    metrics = {}
    for group in spec['align']:
        values = [parts[ref][group['axis']] for ref in group['refs']]
        metrics[group['id']] = round((max(values)-min(values))*MM, 5)
    for group in spec.get('pitch', []):
        values = sorted(parts[ref][group['axis']] for ref in group['refs'])
        gaps = [b-a for a, b in itertools.pairwise(values)]
        metrics[group['id']] = round((max(gaps)-min(gaps))*MM, 5)
    for group in spec.get('symmetry', []):
        a, b = [parts[r][group['axis']] for r in group['refs']]
        metrics[group['id']] = round(abs(a+b-2*group['center'])*MM, 5)
    for name, refs in spec.get('clusters', {}).items():
        coords = [[parts[r][axis] for r in refs] for axis in ('x','y')]
        metrics[name] = round(sum(max(c)-min(c) for c in coords)*MM, 5)
    tracks = [t for t in board['tracks'] if t['net'] in spec['signal_nets']]
    if {t['net'] for t in tracks} != set(spec['signal_nets']):
        raise Reject('missing signal')
    metrics.update(bends=bends(tracks),
                   board_mm=round(sum(math.dist(t['a'], t['b']) for t in board['tracks'])*MM, 5),
                   length_mm=round(sum(math.dist(t['a'], t['b']) for t in tracks)*MM, 5),
                   signal_vias=sum(v['net'] in spec['signal_nets'] for v in board['vias']))
    if spec.get('whole_board'):
        metrics['board_bends']=bends(board['tracks'])
        metrics['short_segments']=sum(math.dist(t['a'],t['b'])<spec['min_segment_mil'] for t in board['tracks'])
    return metrics


def score(metrics, weights):
    if not weights or any(not math.isfinite(w) or w < 0 for w in weights.values()):
        raise ValueError('Expected finite non-negative weights')
    return round(sum(metrics[k]*w for k, w in weights.items()), 6)


def pad_shape(p):
    x, y = p['x'], p['y']
    _, w, h = p['pad'][:3]
    if min(w,h) <= 0:
        if p.get('hole'):
            return Point(x,y).buffer(max(p['hole'][1:])/2)
        raise ValueError('Missing pad extent')
    return affinity.rotate(box(x-w/2,y-h/2,x+w/2,y+h/2),p['rotation'],origin=(x,y))


def obstacles(board, moving):
    """Use bounding rectangles for lands, including holes. Layers 12 and 0 block both sides."""
    for ref, item in board['footprint'].items():
        if ref in moving:
            continue
        for p in item['pins']:
            yield (pad_shape(p), p['net'], 12 if p.get('hole') else p['layer'], 'pad')
    for t in board['tracks']:
        yield (LineString([t['a'],t['b']]).buffer(t['w']/2), t['net'], t['l'], 'track')
    for v in board['vias']:
        yield (Point(v['x'],v['y']).buffer(v['diameter']/2),v['net'],12,'via')


class Space:
    def __init__(self, board, spec):
        self.fixed = list(obstacles(board, spec['moves']))
        self.tree = STRtree([o[0] for o in self.fixed])
        self.region = box(*spec['window'])
        self.margin = spec['clearance_mm']/MM
        if self.margin <= 0:
            raise ValueError('Positive clearance required')
        self.blocks = [box(*r) for r in spec.get('keepouts', [])]

    def check(self, obj, extra):
        geom, net, layer, kind = obj
        if not self.region.covers(geom) or any(geom.intersects(b) for b in self.blocks):
            raise Reject('outside editable region or in keepout')
        indices = self.tree.query(geom, predicate='dwithin', distance=self.margin)
        for shape, other, side, role in itertools.chain((self.fixed[i] for i in indices), extra):
            if layer != side and not {0,12}.intersection((layer,side)):
                continue
            if kind=='track' and role in ('pad','via') and shape.covers(geom):
                raise Reject('trace hidden in land')
            if net and other == net and 'track' in (kind, role):
                continue
            if geom.distance(shape) < self.margin - 1e-5:
                raise Reject(kind+' vs '+role)


def rectangles(board, spec):
    for ref, (w,h) in spec.get('bodies', {}).items():
        item = board['footprint'][ref]
        x,y = item['x'],item['y']
        yield ref, box(x-w/2,y-h/2,x+w/2,y+h/2)


def place_labels(board, spec, space, extra):
    bodies = dict(rectangles(board,spec))
    for (a, left), (b, right) in itertools.combinations(bodies.items(),2):
        if (a in spec['moves'] or b in spec['moves']) and left.distance(right)*MM < spec['body_gap_mm']:
            raise Reject('body:'+a+'/'+b)
    labels = dict(spec.get('labels', {}))
    def area(ref, xy):
        x,y = xy
        return box(x-4,y-4,x+27*len(ref)+2,y+32)
    occupied = list(bodies.values()) + [area(k,v) for k,v in labels.items() if k not in spec['moves']]
    occupied += [o[0] for o in space.fixed+extra if o[3] in ('via','pad')]
    occupied += [box(*r) for r in spec.get('no_text', [])]
    tree = STRtree(occupied)
    placed = []
    for ref in spec['moves']:
        item = board['footprint'][ref]
        for dx,dy in spec['label_offsets'][ref]:
            xy = [item['x']+dx,item['y']+dy]
            region = area(ref,xy).buffer(spec['text_gap_mm']/MM)
            if not space.region.covers(region) or len(tree.query(region,predicate='intersects')):
                continue
            if any(region.intersects(x) for x in placed):
                continue
            labels[ref] = xy
            placed.append(region)
            break
        else:
            raise Reject('label:'+ref)
    return labels


def point_map(board):
    points = {}
    for ref,c in board['footprint'].items():
        for p in c['pins']:
            if p['padNumber']:
                key = ref+'.'+p['padNumber']
                points[key] = (p['net'],(p['x'],p['y']),12 if p.get('hole') else p['layer']) if key not in points else None
    return points


def prepare(base,spec):
    if spec.get('rotate180'):
        raise ValueError('Only translations supported')
    removed = set(spec['remove_lines'])
    drills = set(spec['remove_vias'])
    old = [t for t in base['tracks'] if t.get('id') in removed]
    holes = [v for v in base['vias'] if v['primitiveId'] in drills]
    if len(old)!=len(removed) or len(holes)!=len(drills):
        raise ValueError('Stale edit scope')
    affected = {t['net'] for t in old+holes}
    if affected & set(spec.get('locked_nets', [])):
        raise ValueError('Edit scope includes locked nets')
    if affected != {r['net'] for r in spec['links']}:
        raise ValueError('All affected nets need replacement links')
    if any(v.get('primitiveLock') for v in holes):
        raise ValueError('Cannot move locked vias')
    used = set()
    edges = defaultdict(lambda: defaultdict(set))
    for link in spec['links']:
        pts = link['points']
        if len(pts) < 2:
            raise ValueError('Missing link endpoints')
        used.update(pts)
        graph = edges[link['net']]
        for a, b in itertools.pairwise(pts):
            graph[a].add(b)
            graph[b].add(a)
    for name,anchor in spec.get('junctions',{}).items():
        if len(edges[anchor['net']].get(name,()))<2:
            raise ValueError('Orphan junction: '+name)
    for ref in spec['moves']:
        for p in base['footprint'][ref]['pins']:
            if p['net'] and (ref+'.'+p['padNumber'] not in used or p['net'] not in affected):
                raise ValueError('Unplanned moved pin: '+ref)
    for name in spec['signal_nets']:
        required = {k for k,v in point_map(base).items() if v and v[0]==name}
        graph = edges[name]
        stack = list(required)[:1]
        seen = set()
        while stack:
            node = stack.pop()
            if node not in seen:
                seen.add(node)
                stack.extend(graph.get(node, ()))
        if not required or not required.issubset(seen) or seen != set(graph):
            raise ValueError('Missing signal endpoint: '+name)
    return dict(footprint=base['footprint'],
                tracks=[t for t in base['tracks'] if t.get('id') not in removed],
                vias=[v for v in base['vias'] if v['primitiveId'] not in drills])


def propose(fixed, spec, space, params, locks):
    board = dict(fixed,footprint=dict(fixed['footprint']))
    extra, moves, vias, tracks = [], {}, [], []
    for ref, axes in spec['moves'].items():
        part = copy.deepcopy(fixed['footprint'][ref])
        x,y = [params[a] if isinstance(a,str) else a for a in axes]
        if ref in locks and (x,y)!=(part['x'],part['y']):
            raise Reject('locked:'+ref)
        if any(p.get('hole') or p['layer']!=1 for p in part['pins']):
            raise ValueError('Only top SMD translations supported')
        for p in part['pins']:
            p.update(x=round(x+(p['x']-part['x']),4),y=round(y+(p['y']-part['y']),4))
            obj = (pad_shape(p),p['net'],1,'pad')
            space.check(obj,extra)
            extra.append(obj)
        part.update(x=x,y=y)
        board['footprint'][ref]=part
        moves[ref]=[x,y]
    points = point_map(board)
    for name,anchor in spec.get('junctions',{}).items():
        if name in points:
            raise ValueError('Duplicate junction')
        points[name]=(anchor['net'],tuple(anchor['xy']),anchor['layer'])
    for name,key in spec.get('fixed_vias',{}).items():
        matches=[v for v in fixed['vias'] if v['primitiveId']==key]
        if len(matches)!=1 or name in points:
            raise ValueError('Invalid via anchor: '+name)
        v=matches[0]
        points[name]=(v['net'],(v['x'],v['y']),12)
    for name,via in spec['vias'].items():
        net, (x,y), _ = points[via['anchor']]
        dx,dy = via['offset']
        x,y = round(x+dx,4),round(y+dy,4)
        obj = (Point(x,y).buffer(via['diameter']/2),net,12,'via')
        space.check(obj,extra)
        extra.append(obj)
        if name in points or not 0 < via['holeDiameter'] < via['diameter']:
            raise ValueError('Invalid via')
        points[name]=(net,(x,y),12)
        vias.append(dict(x=x,y=y,net=net,diameter=via['diameter'],holeDiameter=via['holeDiameter']))
    for link in spec['links']:
        n,w,l = link['net'],link['width'],link['layer']
        if w<=0 or l not in (1,2):
            raise ValueError('Invalid trace')
        route=[]
        for key in link['points']:
            if not points.get(key):
                raise ValueError('Unknown or ambiguous pad: '+key)
            net,xy,side=points[key]
            if net!=n or side not in (12,l):
                raise ValueError('Net or layer mismatch: '+key)
            route.append(xy)
        for start,end in itertools.pairwise(route):
            choices=[]
            for path in paths(start,end,link.get('slide_mil',0)):
                if choices and len(path)>3:
                    break
                trial=[]; shapes=[]
                for a,b in itertools.pairwise(path):
                    if math.dist(a,b)<spec['min_segment_mil']:
                        break
                    obj=(LineString([a,b]).buffer(w/2),n,l,'track')
                    try:
                        space.check(obj,extra)
                    except Reject:
                        break
                    trial.append(dict(net=n,w=w,l=l,a=list(a),b=list(b)))
                    shapes.append(obj)
                else:
                    choices.append(((bends(tracks+trial),-min(math.dist(t['a'],t['b']) for t in trial)),trial,shapes))
            if not choices:
                raise Reject('no legal escape:'+n+' '+str(start)+' '+str(end))
            _,trial,shapes=min(choices,key=lambda row:row[0])
            tracks.extend(trial);extra.extend(shapes)
    board.update(tracks=fixed['tracks']+tracks,vias=fixed['vias']+vias)
    labels=place_labels(board,spec,space,extra)
    return board,dict(moves=moves,rotate180=spec.get("rotate180",{}),lines=tracks,vias=vias,labels=labels,
                      removeLines=spec['remove_lines'],removeVias=spec['remove_vias'])


def search(base,rules,spec,locks=()):
    if not set(locks).issubset(base['footprint']):
        raise ValueError('Unknown locked reference')
    fixed=prepare(base,spec)
    space=Space(fixed,spec)
    old=quality(base,spec)
    best=score(old,spec['weights'])
    report=dict(source=signature(base),spec_hash=signature(spec),rules_hash=signature(rules),
                locks=sorted(locks),baseline=old,baseline_cost=best,
                tried=0,feasible=0,rejected={},selected=None)
    for values in itertools.product(*spec['domains'].values()):
        params=dict(zip(spec['domains'],values))
        report['tried']+=1
        try:
            board,plan=propose(fixed,spec,space,params,set(locks))
            check=evaluate(board,rules)
            if check['violations']:
                raise Reject(check['violations'][0])
            metrics=quality(board,spec)
            for metric,limit in spec.get('limits',{}).items():
                if metrics[metric]>limit:
                    raise Reject('budget:'+metric)
        except Reject as exc:
            reason=str(exc)
            report['rejected'][reason]=report['rejected'].get(reason,0)+1
            continue
        report['feasible']+=1
        cost=score(metrics,spec['weights'])
        if cost < best:
            best=cost
            report.update(selected=plan,selected_cost=cost,metrics=metrics,parameters=params)
    report['status']='NEEDS_EDA_CHECK' if report['selected'] else 'KEEP_BASELINE'
    return report


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('geometry',type=Path)
    cli.add_argument('rules',type=Path)
    cli.add_argument('spec',type=Path)
    cli.add_argument('--out',required=True,type=Path)
    cli.add_argument('--lock',action='append',default=[],help='Keep a component center fixed. Repeatable.')
    args=cli.parse_args()
    if args.out.resolve() in {p.resolve() for p in (args.geometry,args.rules,args.spec)}:
        cli.error('Output must differ from inputs')
    result=search(read(args.geometry),read(args.rules),read(args.spec),args.lock)
    args.out.parent.mkdir(parents=True,exist_ok=True)
    args.out.write_text(json.dumps(result,indent=2,allow_nan=False),encoding='utf8')
    print(json.dumps({k:v for k,v in result.items() if k!='selected'},indent=2))


if __name__=='__main__':
    main()

