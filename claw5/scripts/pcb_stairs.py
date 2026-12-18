"""Measure and reduce short offset jogs in octilinear routing, millimetres."""
from collections import defaultdict, Counter
from itertools import pairwise
from math import atan2, pi, dist, hypot

if __package__:
    from .pcb_refine import paths
else:
    from pcb_refine import paths


def direction(a, b):
    angle = atan2(b[1]-a[1], b[0]-a[0])*4/pi
    return round(angle) % 8 if abs(angle-round(angle)) < .001 else None


def is_step(prev, mid, following, length):
    """Two opposite 45 degree turns, returning to the original heading."""
    return (length <= 1.2+1e-5 and prev is not None and mid is not None
            and prev == following and (prev-mid) % 8 in (1, 7))


def measure_steps(tracks, vias, on_pad=lambda n,l,p: False):
    graph = defaultdict(list)
    holes = {(v['net'], tuple(v['at'])) for v in vias}
    near = 0
    for t in tracks:
        n,l,a,b = t['net'],t['layer'],tuple(t['a']),tuple(t['b'])
        if not t.get('angle') and dist(a,b) < .4-1e-5 and ((n,a) in holes or (n,b) in holes):
            near += 1
        for p,q in ((a,b),(b,a)):
            graph[n,l,p].append((q, None if t.get('angle') else direction(p,q)))
    def next_heading(n,l,p,prev):
        edges = graph[n,l,p]
        if len(edges)!=2 or (n,p) in holes or on_pad(n,l,p):
            return None
        return next((d for q,d in edges if q!=prev),None)
    items=[]
    for (n,l,a),edges in graph.items():
        for b,d in edges:
            if d is None:
                continue
            back=next_heading(n,l,a,b)
            if back is None or (back-d)%8 not in (3,5):
                continue
            old,end=a,b
            while next_heading(n,l,end,old)==d and dist(a,end)<=1.20001:
                old,end=end,next(q for q,k in graph[n,l,end] if q!=old and k==d)
            if a<end and is_step((back+4)%8,d,next_heading(n,l,end,old),dist(a,end)):
                items.append(dict(net=n,layer=l,a=a,b=end,length=round(dist(a,end),5)))
    return dict(count=len(items),via_short=near,items=items)


def compact(points):
    out=[]
    for p in points:
        if out and p==out[-1]:
            continue
        if len(out)>1:
            a,b=direction(out[-2],out[-1]),direction(out[-1],p)
            if a is None or b is None or (a-b)%8 not in (0,1,7):
                return None
            if a==b:
                out.pop()
        out.append(p)
    return out


def quality(points):
    lengths=[dist(a,b) for a,b in pairwise(points)]
    dirs=[direction(a,b) for a,b in pairwise(points)]
    if None in dirs:
        raise ValueError('non-octilinear free path')
    steps=sum(is_step(dirs[i-1],dirs[i],dirs[i+1],lengths[i]) for i in range(1,len(dirs)-1))
    diagonals=[v for v,d in zip(lengths,dirs) if d%2]
    return (steps,sum(v<.39999 for v in lengths[1:-1]),len(dirs),
            sum(v<.39999 for v in lengths),round(sum(diagonals),5),
            round(sum(lengths),5),round(max(diagonals,default=0),5),
            sum(v>=2.99999 for v in diagonals))


def straighten(points, clear, lock_start=False, lock_end=False):
    """Replace a bounded subchain. Never move endpoints or add vias or bends."""
    route=list(points)
    if len(route)<3 or len(set(route))!=len(route) or compact(route)!=route:
        return route
    start=quality(route)
    current=start
    while True:
        best=current
        chosen=None
        for i in range(len(route)-2):
            for j in range(i+2,min(i+10,len(route))):
                for alt in paths(route[i],route[j],step=1):
                    alt=[(round(x,5),round(y,5)) for x,y in alt]
                    test=compact(route[:i]+alt+route[j+1:])
                    if not test or len(test)>len(route) or len(test)!=len(set(test)):
                        continue
                    if lock_start and direction(*test[:2])!=direction(*route[:2]):
                        continue
                    if lock_end and direction(*test[-2:])!=direction(*route[-2:]):
                        continue
                    rank=quality(test)
                    if rank[:6]>=best[:6] or any(rank[k]>current[k] for k in (0,1,2,3,5,7)):
                        continue
                    if rank[6]>max(2.97,start[6]) or rank[4]>start[4]+1.2:
                        continue
                    if not clear(alt):
                        continue
                    best,chosen=rank,test
        if chosen is None:
            return route
        route,current=chosen,best

