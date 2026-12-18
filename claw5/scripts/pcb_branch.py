"""Topology-aware local octilinear simplification. All dimensions in mm.

Input objects are routed segments (id, net, layer, start, end, width) and
static obstacles (net, layer, kind, copper geometry).  The adapter supplies
the routing scope, existing arc envelopes, and layer / pad information.
"""
from collections import defaultdict
from itertools import pairwise, product
import math
import shapely as sh


def direction(a,b):
    x,y=b[0]-a[0],b[1]-a[1]
    if math.hypot(x,y)<1e-5 or min(abs(x),abs(y),abs(abs(x)-abs(y)))>1e-5:
        return None
    return round(math.atan2(y,x)*4/math.pi)%8


def simplify(seq):
    out=[]
    for p in seq:
        p=tuple(round(v,5) for v in p)
        if out and math.dist(p,out[-1])<.00001:
            continue
        if out:
            d=direction(out[-1],p)
            if d is None:
                return None
            if len(out)>=2:
                change=(d-direction(*out[-2:]))%8
                if change not in (0,1,7):
                    return None
                if change==0:
                    out.pop()
        out.append(p)
    return out if len(out)>=2 else None


def alternatives(a,b,*,slide=True):
    # The two diagonal placements and a family of chamfers at perpendicular legs.
    dx,dy=b[0]-a[0],b[1]-a[1]
    X,Y=abs(dx),abs(dy)
    short=min(X,Y)
    if short<.00001 or abs(X-Y)<.00001:
        yield [a,b]
        return
    sx,sy=math.copysign(1,dx),math.copysign(1,dy)
    yield [a,(a[0]+sx*short,a[1]+sy*short),b]
    yield [a,(b[0]-sx*short,b[1]-sy*short),b]
    # A five-leg jog around an obstacle can become a single slanted crossing.
    # Slide the crossing between the same parallel approaches.
    span=abs(X-Y)
    if slide and span>=.8 and short*math.sqrt(2)<5:
        run=(sx,0) if X>Y else (0,sy)
        for shift in sorted({span/2,*(i*.25 for i in range(2,int((span-.39)*4)+1))}):
            yield [a,(a[0]+shift*run[0],a[1]+shift*run[1]),
                   (b[0]-(span-shift)*run[0],b[1]-(span-shift)*run[1]),b]
    for r in (.4,.65,1.,1.5,2.,short/2):
        if r+.25<short:
            yield [a,(b[0]-sx*r,a[1]),(b[0],a[1]+sy*r),b]
            yield [a,(a[0],b[1]-sy*r),(a[0]+sx*r,b[1]),b]


def diagonal_excess(points,threshold=1.0):
    return sum(max(0,math.dist(a,b)-threshold) for a,b in pairwise(points)
               if direction(a,b) in (1,3,5,7))


def quality(points):
    edges=list(pairwise(points))
    dirs=[direction(a,b) for a,b in edges]
    size=[math.dist(a,b) for a,b in edges]
    diag=[s for d,s in zip(dirs,size) if d and d%2]
    stairs=sum((a-b)%8==(c-b)%8 and (a-b)%8 in (1,7) and s<=1.20001
               for a,b,c,s in zip(dirs,dirs[1:],dirs[2:],size[1:]))
    return (sum(s<.39999 for s in size[1:-1]),len(size)-1,stairs,
            sum(s<.39999 for s in size),sum(s>=2.99999 for s in diag),
            round(sum(size),5),round(sum(diag),5))


def chains(edges,stop):
    adj=defaultdict(list)
    for k,a,b in edges:
        adj[a].append((k,b))
        adj[b].append((k,a))
    fixed={p for p in adj if len(adj[p])!=2 or stop(p)}
    seen=set()
    for start in sorted(fixed):
        for k,q in adj[start]:
            if k in seen:
                continue
            ids=[]
            seq=[start]
            while k not in seen:
                ids.append(k)
                seen.add(k)
                seq.append(q)
                if q in fixed:
                    break
                k,q=next(e for e in adj[q] if e[0]!=k)
            if len(ids)>=2 and seq[0]!=seq[-1]:
                yield ids,seq,len(adj[start])==1,len(adj[q])==1


def ends(point,reference,zone):
    yield point
    if zone is None or zone.is_empty:
        return
    # Try orthogonal and diagonal projections inside the landing area, never its edge.
    x,y=point
    u,v=reference
    for p in ((x,v),(u,y),(x,v+x-u),(x,v-x+u),(u+y-v,y),(u-y+v,y)):
        if p!=point and zone.covers(sh.Point(p)):
            yield p


def options(seq,zones,*,slide=True):
    seen=set()
    n=len(seq)
    for i in range(n-1):
        for j in range(i+1,n):
            if j==i+1 and not (i==0 or j==n-1):
                continue
            left=ends(seq[i],seq[j],zones[0] if i==0 else None)
            right=ends(seq[j],seq[i],zones[1] if j==n-1 else None)
            for a,b in product(left,right):
                for segment in alternatives(a,b,slide=slide):
                    if len(segment)>j-i+2:
                        continue
                    path=simplify(seq[:i]+segment+seq[j+1:])
                    if path and len(path)<n and tuple(path) not in seen:
                        seen.add(tuple(path))
                        yield path


def parallel(seq,obstacles,limit=.7):
    """Projected close parallel span by foreign net, for local screening."""
    total=defaultdict(float)
    for a,b in pairwise(seq):
        dx,dy=b[0]-a[0],b[1]-a[1]
        length=math.hypot(dx,dy)
        for net,c,d in obstacles:
            if abs(dx*(d[1]-c[1])-dy*(d[0]-c[0]))>1e-5:
                continue
            if abs(dx*(c[1]-a[1])-dy*(c[0]-a[0]))>limit*length:
                continue
            lo,hi=sorted(((p[0]-a[0])*dx+(p[1]-a[1])*dy)/length for p in (c,d))
            total[net]+=max(0,min(hi,length)-max(0,lo))
    return total


def optimize(tracks,objects,eligible,*,clearance=.182,via_gap=.209,max_move=2.0,taps=False,diagonal_limit=3.0,slide=True,strict_style=False):
    fixed=defaultdict(list)
    for net,layer,kind,geom in objects:
        fixed[net,layer].append((kind,geom))
    layers=defaultdict(list)
    for k,n,l,a,b,w in tracks:
        layers[n,l,w].append((k,a,b))
    out=[]
    live={k:(n,l,'track',sh.LineString([a,b]).buffer(w/2,quad_segs=16)) for k,n,l,a,b,w in tracks}
    for n,l,w in sorted(layers):
        if n not in eligible:
            continue
        local=fixed[n,l]
        def anchor(p):
            return any(g.covers(sh.Point(p)) for kind,g in local)
        def zone(p):
            items=[(kind,g) for kind,g in local if g.covers(sh.Point(p))]
            if len(items)==1 and items[0][0]=='pad':
                return items[0][1].buffer(-w/2-.015)
        for keys,old,first,last in chains(layers[n,l,w],anchor):
            rank=quality(old)
            zones=(zone(old[0]) if first else None,zone(old[-1]) if last else None)
            if taps:
                # Preserve every interior T node. A flexible end may slide on its host line.
                for idx in (0,-1):
                    if zones[idx] is not None or anchor(old[idx]):
                        continue
                    p=sh.Point(old[idx])
                    hosts=[sh.LineString([a,b]) for k,m,ll,a,b,_ in tracks
                           if m==n and ll==l and k not in keys and p.distance(sh.LineString([a,b]))<1e-5]
                    if len(hosts)==1 and all(p.distance(sh.Point(q))>.001 for q in hosts[0].coords):
                        z=list(zones)
                        z[idx]=hosts[0].buffer(1e-6)
                        zones=tuple(z)
            junctions=set()
            if taps:
                route=sh.LineString(old)
                junctions={v for k,m,ll,a,b,_ in tracks if m==n and ll==l and k not in keys
                           for v in (a,b) if v not in (old[0],old[-1]) and route.distance(sh.Point(v))<1e-6}
            short=[]
            for q in junctions:
                for a,b in [(old[0],old[-1]),(old[-1],old[0])]:
                    if direction(q,b) is None or math.dist(q,b)>.001+min(math.dist(old[0],q),math.dist(old[-1],q)):
                        continue
                    for alt in alternatives(a,q,slide=slide):
                        alt=simplify(alt)
                        if not alt or len(alt)+1>=len(old):
                            continue
                        last=direction(alt[-2],q)
                        arm=direction(q,b)
                        if (last-arm)%8 not in (2,6):
                            continue
                        vertical=any(direction(q,other)==last for k,m,ll,c,d,_ in tracks
                                     if m==n and l==ll and k not in keys
                                     for end,other in ((c,d),(d,c)) if q==end)
                        if not vertical:
                            continue
                        trial=alt+[b]
                        if a!=old[0]:
                            trial.reverse()
                        cost=quality(trial)
                        if all(cost[j]<=rank[j]+.00001 for j in (0,2,3,4,5)):
                            short.append((cost,trial))
            for new in options(old,zones,slide=slide):
                cost=quality(new)
                if any(cost[j]>rank[j]+.00001 for j in (0,2,3,5)) or (diagonal_limit<=3 and cost[4]>rank[4]):
                    continue
                if cost[-1]>rank[-1]+(3 if diagonal_limit>3 else 2) or any(math.dist(a,b)>=diagonal_limit and direction(a,b)%2 and
                                              (a,b) not in pairwise(old) for a,b in pairwise(new)):
                    continue
                short.append((cost,new))
            if not short:
                continue
            old_line=sh.LineString(old)
            area=sh.box(*old_line.bounds).buffer(max_move+w+1.)
            sh.prepare(area)
            near=[(net,kind,g) for net,layer,kind,g in objects if layer==l and area.intersects(g)]
            near.extend((net,kind,g) for k,(net,layer,kind,g) in live.items()
                        if layer==l and k not in keys and area.intersects(g))
            others=[(name,a,b) for _,name,side,a,b,_ in tracks if side==l and name!=n]
            baseline=parallel(old,others)
            def valid(path):
                if any(v>baseline[m]+.3 for m,v in parallel(path,others).items()):
                    return False
                wire=sh.LineString(path)
                if not wire.is_simple or sh.hausdorff_distance(wire,old_line,densify=.2)>max_move:
                    return False
                for net,kind,g in near:
                    if net!=n:
                        if wire.distance(g)<w/2+(via_gap if kind in ('via','hole','edge') else clearance)-1e-6:
                            return False
                    else:
                        hit=wire.distance(g)<=w/2+.00001
                        if hit!=(old_line.distance(g)<=w/2+.00001):
                            return False
                        if hit:
                            # Internal contacts imply an unsplit branch. Reject rather than detach it.
                            if not any(sh.Point(old[idx]).distance(g)<=w/2+.00001 and
                                       sh.Point(path[idx]).distance(g)<=w/2+.00001 for idx in (0,-1)):
                                if not taps or kind!='track':
                                    return False
                                touched=[p for key,m,ll,a,b,_ in tracks if m==n and ll==l and key not in keys
                                         for p in (a,b) if g.covers(sh.Point(p)) and old_line.distance(sh.Point(p))<1e-5]
                                if not touched or any(wire.distance(sh.Point(p))>1e-5 for p in touched):
                                    return False
                return True
            for cost,new in sorted(short):
                if strict_style and (cost[-1]>rank[-1]+1e-6 or
                                     diagonal_excess(new)>diagonal_excess(old)+1e-6 or
                                     (cost[-1]==rank[-1] and cost[-2]<rank[-2] and cost[-1]>0)):
                    continue
                if not valid(new):
                    continue
                out.append(dict(net=n,layer=l,width_mm=w,old=old,new=new,keys=keys,
                                before=rank,after=cost))
                for k in keys:
                    del live[k]
                for k,(a,b) in zip(keys,pairwise(new)):
                    live[k]=(n,l,'track',sh.LineString([a,b]).buffer(w/2,quad_segs=16))
                break
    return out
