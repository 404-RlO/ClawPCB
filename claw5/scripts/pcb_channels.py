"""Plan shared, soft orthogonal corridors from current pad groups on a coarse grid."""
import argparse
from collections import Counter
import json
import math
from pathlib import Path


def spanning(points):
    """Rectilinear minimum spanning tree. Equal-cost decisions use geometry only."""
    unseen=set(points)
    tree={min(unseen)}
    unseen-=tree
    while unseen:
        _,p,q=min((abs(x-u)+abs(y-v),(x,y),(u,v))
                  for x,y in tree for u,v in unseen)
        yield p,q
        tree.add(q)
        unseen.remove(q)


def patterns(a,b):
    """Enumerate direct, L and Z paths, counting each tile only once."""
    x,y=a
    u,v=b
    def walk(points):
        i,j=points[0]
        yield i,j
        for h,k in points[1:]:
            while i!=h or j!=k:
                i+=(h>i)-(h<i)
                j+=(k>j)-(k<j)
                yield i,j
    if x==u or y==v:
        yield tuple(walk([a,b]))
        return
    for i in range(min(x,u),max(x,u)+1):
        yield tuple(walk([a,(i,y),(i,v),b]))
    for j in range(min(y,v)+1,max(y,v)):
        yield tuple(walk([a,(x,j),(u,j),b]))


def plan(groups,capacity):
    """Group coordinates and capacity are in tiles. A zero capacity discourages crossings."""
    height=len(capacity)
    width=len(capacity[0]) if height else 0
    if not width or any(len(row)!=width or any(not math.isfinite(v) or v<0 for v in row) for row in capacity):
        raise ValueError('invalid channel capacity')
    branches=[]
    for name,points in groups.items():
        for x,y in points:
            if type(x)!=int or type(y)!=int or not (0<=x<width and 0<=y<height):
                raise ValueError('invalid channel terminal')
        if not points:continue
        for a,b in spanning(map(tuple,points)):
            branches.append((a,b,name))
    branches.sort(key=lambda v:(-sum(abs(x-y) for x,y in zip(*v[:2])),v[:2]))
    usage=Counter()
    paths={}
    for sweep in range(2):
        for branch in (branches if sweep==0 else reversed(branches)):
            a,b,_=branch
            if branch in paths:usage.subtract(paths[branch][1:-1])
            def price(route):
                bends=sum(p[0]!=r[0] and p[1]!=r[1] for p,r in zip(route,route[2:]))
                penalty=5*bends
                for x,y in route[1:-1]:
                    cap=capacity[y][x]
                    demand=usage[x,y]+1
                    penalty+=demand/max(.5,cap)+4*max(0,demand-cap)**2
                return penalty
            chosen=min(patterns(a,b),key=price)
            paths[branch]=chosen
            usage.update(chosen[1:-1])
    result={name:[] for name in groups}
    for (_,_,name),route in paths.items():result[name].append(route)
    return dict(paths=result,peak=max(usage.values(),default=0),branches=len(branches),
                overfull=sum(v>capacity[y][x] for (x,y),v in usage.items()))


def ordered_banks(links,min_span):
    """Split two-port links into non-inverting lanes. Coordinates are in fine grid units."""
    banks={}
    for ident,(part1,p,part2,q) in links.items():
        if part1==part2:continue
        if part2<part1:part1,p,part2,q=part2,q,part1,p
        banks.setdefault((part1,part2),[]).append((ident,p,q))
    result=[]
    for ports,rows in banks.items():
        if len(rows)<3:continue
        axis=max((0,1),key=lambda k:abs(sum(q[k]-p[k] for _,p,q in rows)))
        if sum(q[axis]-p[axis] for _,p,q in rows)<0:
            rows=[(i,q,p) for i,p,q in rows]
        side=1-axis
        rows=[(i,p,q) for i,p,q in rows if q[axis]-p[axis]>=min_span]
        if len(rows)<3:continue
        # When a row of pads faces sideways the opposite end breaks its ties.
        rows.sort(key=lambda r:(r[1][side],r[2][side],r[1],r[2]))
        chains=[]
        for row in rows:
            legal=[c for c in chains if c[-1][2][side]<=row[2][side]]
            if legal:
                max(legal,key=lambda c:c[-1][2][side]).append(row)
            else:
                chains.append([row])
        result.append((ports,axis,chains))
    return result


def bundle_plan(links,paths,capacity,pitch,spacing):
    """Choose a common trunk and lane order against other nets' coarse demand."""
    if pitch<1 or spacing<1 or not capacity or not capacity[0]:raise ValueError('invalid grid')
    h,w=len(capacity),len(capacity[0])
    if any(len(row)!=w or any(v<0 or not math.isfinite(v) for v in row) for row in capacity):
        raise ValueError('invalid capacity')
    if any(i not in paths or any(x<0 or x>=w*pitch or y<0 or y>=h*pitch
           for x,y in (p,q)) for i,(_,p,_,q) in links.items()):
        raise ValueError('missing or out-of-range terminal')
    demand=Counter(cell for routes in paths.values() for path in routes for cell in path[1:-1])
    banks=ordered_banks(links,4*pitch)
    pending=[]
    report=[]
    for parts,axis,chains in banks:
        report.append(dict(parts=parts,axis=axis,chains=[[i for i,_,_ in ch] for ch in chains]))
        for ch in chains:
            lo=max(p[axis] for _,p,q in ch)+pitch
            hi=min(q[axis] for _,p,q in ch)-pitch
            if len(ch)>=2 and hi-lo>=pitch:
                pending.append((axis,lo,hi,ch))
    pending.sort(key=lambda item:(-(item[2]-item[1])*len(item[3]),item[:3],
                                  [r[1:] for r in item[3]]))
    bundles=[]
    for axis,lo,hi,chain in pending:
        size=(w if axis else h)*pitch
        span=(len(chain)-1)*spacing
        if span>=size:continue
        for i,_,_ in chain:
            for path in paths[i]:demand.subtract(path[1:-1])
        def cells(pos):
            for a in range(lo//pitch,hi//pitch+1):
                yield (pos//pitch,a) if axis else (a,pos//pitch)
        def score(origin):
            use=Counter()
            cost=0.
            for j,(_,p,q) in enumerate(chain):
                pos=origin+j*spacing
                cost+=(abs(p[1-axis]-pos)+abs(q[1-axis]-pos))/pitch
                use.update(cells(pos))
            for (x,y),need in use.items():
                cap=capacity[y][x]
                used=demand[x,y]
                cost+=.12*need*(used+need)/max(.5,cap)
                cost+=2*(max(0,used+need-cap)**2-max(0,used-cap)**2)
            return cost
        # Offset and order are chosen for the whole chain. No pad is remapped.
        choices=range(spacing,size-span-spacing)
        if not choices:
            for i,_,_ in chain:
                for path in paths[i]:demand.update(path[1:-1])
            continue
        origin=min(choices,key=score)
        lanes=[]
        for j,(i,_,_) in enumerate(chain):
            pos=origin+j*spacing
            demand.update(cells(pos))
            lanes.append(dict(id=i,position=pos))
        bundles.append(dict(axis=axis,start=lo,end=hi,lanes=lanes))
    return dict(banks=report,bundles=bundles,spacing=spacing)


def alignment(bundle,tracks,unit=.1):
    """Measure adjacent lanes on actual traces, including reversals and tight parallel runs.

    Each layer/pair interval is counted once per category. Coordinates are in mm,
    in the same frame as the input grid. This does not certify electrical coupling.
    """
    if not math.isfinite(unit) or unit<=0:raise ValueError('invalid units')
    pitch=bundle['spacing']*unit
    names={int(k):v for k,v in bundle['names'].items()}
    paths={}
    for name,layer,a,b in tracks:
        paths.setdefault(name,[]).append((layer,a,b))
    results=[]
    def merged(intervals):
        length=0.
        for layer,parts in intervals.items():
            last=-math.inf
            for lo,hi in sorted(parts):
                length+=max(0,hi-max(lo,last))
                last=max(last,hi)
        return round(length,5)
    measures=('ordered','reverse','tight')
    for band in bundle['bundles']:
        axis=band['axis']
        side=1-axis
        start,end=band['start']*unit,band['end']*unit
        def straight(net):
            if net not in paths:raise ValueError('missing signal '+net)
            for layer,a,b in paths[net]:
                if abs(a[side]-b[side])>.00001:continue
                lo,hi=sorted([a[axis],b[axis]])
                yield layer,a[side],max(start,lo),min(end,hi)
        order=[names[lane['id']] for lane in band['lanes']]
        for first,second in zip(order,order[1:]):
            spans={key:{} for key in measures}
            for l,x,a,b in straight(first):
                for k,y,u,v in straight(second):
                    lo,hi=max(a,u),min(b,v)
                    gap=y-x
                    if l!=k or hi-lo<1.-1e-6 or abs(gap)>2*pitch+1e-6:continue
                    key='tight' if abs(gap)<pitch-1e-6 else 'ordered' if gap>0 else 'reverse'
                    spans[key].setdefault(l,[]).append((lo,hi))
            results.append(dict(pair=[first,second],**{key:merged(spans[key]) for key in measures}))
    return dict(pairs=results,**{key:round(sum(v[key] for v in results),5) for key in measures})


def lost_pairs(before,after):
    pairs={tuple(row['pair']):row for row in before['pairs']}
    if set(pairs)!={tuple(row['pair']) for row in after['pairs']}:
        raise ValueError('different lane membership')
    return [v['pair'] for v in after['pairs'] if
            any(s*(v[key]-pairs[tuple(v['pair'])][key])>1e-5
                for key,s in [('ordered',-1),('reverse',1),('tight',1)])]


def compare_lanes(before,after):
    """Record per-neighbour changes. Totals cannot hide a worse pair."""
    worse=lost_pairs(before,after)
    original={tuple(row['pair']):row for row in before['pairs']}
    diffs=[]
    for row in after['pairs']:
        p=original[tuple(row['pair'])]
        diffs.append(dict(pair=row['pair'],regression=row['pair'] in worse,
                          **{k:round(row[k]-p[k],5) for k in ('ordered','reverse','tight')}))
    return dict(pairs=diffs,regressions=worse,non_regressing=bool(diffs) and not worse)


class LaneGuard:
    """Review each proposed chain with its neighbours as they currently stand."""
    def __init__(self,bundle,lines,x_offset=0.):
        self.bundle=bundle
        self.offset=x_offset
        names={int(k):v for k,v in bundle['names'].items()}
        self.members={names[lane['id']] for band in bundle['bundles'] for lane in band['lanes']}
        self.lines=[line for line in lines if line[0] in self.members]
        self.before=self.measure(self.lines)
        self.rejected=0

    def measure(self,lines):
        return alignment(self.bundle,[(n,l,(x-self.offset,y),(u-self.offset,v)) for n,l,(x,y),(u,v) in lines])

    def accept(self,n,l,old,new):
        if n not in self.members or old==new:return True
        proposed=self.lines.copy()
        for a,b in zip(old,old[1:]):proposed.remove((n,l,a,b))
        proposed.extend((n,l,a,b) for a,b in zip(new,new[1:]))
        now=self.measure(proposed)
        if lost_pairs(self.before,now):
            self.rejected+=1
            return False
        self.before=now
        self.lines=proposed
        return True


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('input',type=Path,help='JSON with groups (tile coordinates) and capacity (rows by columns)')
    a=p.parse_args()
    print(json.dumps(plan(**json.loads(a.input.read_text(encoding='utf8'))),allow_nan=False))

