"""Copper-aware trace and lane simplification. Dimensions in mm, positive sweeps CCW."""
import math
from itertools import groupby
if __package__:
    from .pcb_fillet import curve
    from .pcb_channels import alignment,lost_pairs
else:
    from pcb_fillet import curve
    from pcb_channels import alignment,lost_pairs
from collections import defaultdict, Counter
from math import dist, atan2, degrees, radians, sin, cos, tan
import shapely as sh

def line(e):
    k,n,l,a,b,w,r=e
    return curve(a,b,r) if r else sh.LineString([a,b])

def chains(edges,objects):
    nodes=defaultdict(list)
    for k,n,l,a,b,w,r in edges:
        for p in [a,b]:nodes[n,l,p].append(k)
    index=sh.STRtree([o[-1] for o in objects]+[line(e) for e in edges])
    E={e[0]:e for e in edges}
    stops={}
    for key,ids in nodes.items():
        n,l,p=key
        for j in index.query(sh.Point(p),predicate='dwithin',distance=.00001):
            if j<len(objects):
                m,t,kind,g=objects[j]
                if (m,t)==(n,l):stops[key]=(kind,g)
            else:
                i,m,t,*_=edges[j-len(objects)]
                if (m,t)==(n,l) and i not in ids:
                    stops[key]=('tap',None)
                    for q in E[i][3:5]:stops.setdefault((n,l,q),('trunk',None))
        if len(ids)!=2 or E[ids[0]][5]!=E[ids[-1]][5]:
            stops.setdefault(key,('end',None))
    used=set()
    for key in stops:
        n,l,p=key
        for i in nodes[key]:
            if i in used:continue
            path=[]
            x=p
            while i not in used:
                used.add(i)
                k,_,_,a,b,w,r=E[i]
                if a!=x:a,b,r=b,a,-r
                path.append((k,n,l,a,b,w,r))
                x=b
                if (n,l,x) in stops:break
                i=next(j for j in nodes[n,l,x] if j!=i)
            yield path,stops[key],stops[n,l,x]


def length(e):
    theta=abs(radians(e[-1]))
    return dist(*e[3:5])*(theta/(2*sin(theta/2)) if theta else 1)

def angle(a,b):
    return degrees(atan2(b[1]-a[1],b[0]-a[0]))

def delta(deg):
    return (deg+180)%360-180

def cost(t):
    bends=0
    sweep=0
    total=other=diag=0
    short=0
    for i,e in enumerate(t):
        d=length(e)
        total+=d
        sweep+=abs(e[-1])/45
        if e[-1]:other+=d
        else:
            if d<.39999:short+=1
            if min(abs(x-y)for x,y in zip(*e[3:5]))>.00001:
                other+=d
                diag+=d
        if i:
            u=t[i-1]
            at=abs(delta(angle(*u[3:5])+u[-1]/2-angle(*e[3:5])+e[-1]/2))
            if at>45.01:return None
            bends+=at>.05
    return (bends+sweep,total,other,diag,short,bends)

def offset(a,b,d):
    return tuple(round(u+(v-u)*d/dist(a,b),6) for u,v in zip(a,b))

def corner(a,b,c,r):
    return [(a,offset(b,a,r),0),(offset(b,a,r),offset(b,c,r),round(delta(angle(b,c)-angle(a,b)))),(offset(b,c,r),c,0)]

def bridges(a,b,w):
    x,y=a
    u,v=b
    dx,dy=abs(x-u),abs(y-v)
    small=min(dx,dy)
    if small<.00001:
        yield [(a,b,0)]
        return
    if abs(dx-dy)<.00001:
        yield [(a,b,0)]
    else:
        m=offset(a,(x+math.copysign(small,u-x),y+math.copysign(small,v-y)),math.sqrt(2)*small)
        yield [(a,m,0),(m,b,0)]
        t=(round(u+x-m[0],6),round(v+y-m[1],6))
        yield [(a,t,0),(t,b,0)]
    radius=max(round(w*.9,4),.18)
    if small>=radius:
        for p in ((x,v),(u,y)):
            yield corner(a,p,b,radius)
    for side in (0,1):
        d=[dx,dy][side]
        h=[dy,dx][side]
        if d<=h or d<.8:continue
        def pt(s,t):
            X,Y=(s,t) if side==0 else (t,s)
            return round(x+math.copysign(X,u-x),6),round(y+math.copysign(Y,v-y),6)
        if h<1.61:
            for alpha in (30,45,55):
                span=h/tan(radians(alpha/2))
                if span+.8>d or span<.36:continue
                j=(d-span)/2
                sign=1 if (v-y)*(u-x)*(1-2*side)>0 else -1
                m=pt(d/2,h/2)
                p,q=pt(j,0),pt(d-j,h)
                yield [(a,p,0),(p,m,sign*alpha),(m,q,-sign*alpha),(q,b,0)]
        if h<=1.96 and d>h+.8:
            p,q=pt((d-h)/2,0),pt((d+h)/2,h)
            yield [(a,p,0),(p,q,0),(q,b,0)]

def land_points(p,anchor,w,goals,flexible):
    yield p
    if flexible and anchor[0]=='via':
        for goal in goals:
            for axis in (0,1):
                u=list(p)
                u[axis]=max(p[axis]-.4*w,min(goal[axis],p[axis]+.4*w))
                if anchor[1].covers(sh.Point(u).buffer(w*.93)):
                    yield tuple(round(v,6) for v in u)
    if anchor[0]!='pad':return
    pad=anchor[1]
    xmin,ymin,xmax,ymax=pad.bounds
    x0,y0=pad.centroid.coords[0]
    for axis in (0,1):
        lo,hi=((xmin,xmax),(ymin,ymax))[axis]
        for goal in goals:
            v=min(hi-.53*w,max(lo+.53*w,goal[axis]))
            u=[x0,y0]
            u[axis]=v
            c=tuple(round(x,6)for x in u)
            if c!=p and pad.covers(sh.Point(c).buffer(.51*w)):yield c
    for x,y in goals:
        for s in (-1,1):
            for c in [(x+s*(y0-y),y0),(x0,y+s*(x0-x))]:
                if pad.covers(sh.Point(c).buffer(.52*w)):yield tuple(round(v,6) for v in c)

def chain_variants(t,start,end,phase):
    _,n,l,p,_,w,_=t[0]
    q=t[-1][4]
    def make(pieces):
        return [('',n,l,a,b,w,r) for a,b,r in pieces if dist(a,b)>.00001]
    # Search both escape directions, including elongated pads.
    def cuts(track,anchor):
        a=track[0][3]
        for j in range(1,len(track)):
            f=track[j]
            if f[-1]:continue
            b=f[4]
            for x in sorted(set(land_points(a,anchor,w,[b,f[3]],phase=='ease'))):
                if x==b:continue
                for seq in bridges(x,b,w):
                    if j<len(track)-1 and abs(delta(angle(*seq[-1][:2])-angle(*f[3:5])))>.001:continue
                    yield make(seq)+track[j+1:]
    def rev(track):return [(k,n,l,b,a,w,-r) for k,n,l,a,b,w,r in track[::-1]]
    if phase=='ease':yield from ease(t)
    if phase!='corridor':
        yield from escape(t,start,phase)
        for v in escape(reverse(t),end,phase):yield reverse(v)
    yield from cuts(t,start)
    for v in cuts(rev(t),end):yield rev(v)
    # Align the two pad exits jointly if neither fixed axis fits the other pad.
    if start[0]==end[0]=='pad':
        for a in land_points(p,start,w,[q],False):
            for b in land_points(q,end,w,[a],False):
                if a!=b and min(abs(x-y)for x,y in zip(a,b))<1e-6:yield make([(a,b,0)])
    # Replace a window without changing the tangent direction at either cut.
    for i,e in enumerate(t):
        if not i or e[-1]:continue
        for j in range(i+2,len(t)):
            f=t[j]
            if f[-1] or j==len(t)-1:continue
            a,b=e[3],f[4]
            for seq in bridges(a,b,w):
                if i and abs(delta(angle(*seq[0][:2])-angle(*e[3:5])))>.001:continue
                if j<len(t)-1 and abs(delta(angle(*seq[-1][:2])-angle(*f[3:5])))>.001:continue
                yield t[:i]+make(seq)+t[j+1:]

def windows(models):
    slots=defaultdict(list)
    for model in models:
        for item in model['pins'].values():
            for side,part in groupby(item['path'],key=lambda p:p[0]):
                pts=[(x,y)for _,x,y in part]
                slots[side+1].append(sh.LineString(pts) if len(pts)>1 else sh.Point(*pts[0]))
    return {l:sh.STRtree(items) for l,items in slots.items()}

def center(t):
    points=[]
    for e in t:
        seq=list(line(e).coords)
        points.extend(seq[1:] if points else seq)
    return sh.LineString(points)

def score(c,phase):
    turns,total,other,diag,short,bends=c
    if phase=='corridor':return turns+total*.3+other*1.5+diag*.8+short*.9+bends*.15
    lateral,slant={'escape':(.78,.18),'ease':(.64,.08),'balance':(.54,.06)}[phase]
    return turns+total*.04+other*lateral+diag*slant+short*.8+bends*.07

def optimize(edges,objects,fixed,plane,guard,net,bundle=None,*,gap=.18,via_gap=.21,margin=.32,shift=0,phase='corridor',reference_layer=2):
    lanes={v for v in bundle['names'].values()} if bundle else set()
    def audit(traces):
        return alignment(bundle,[(n,l,(p[0]-shift,p[1]),(q[0]-shift,q[1])) for _,n,l,p,q,w,r in traces if not r])
    def group(g):
        return [e for t in g for e in t if e[1] in lanes]
    paths=list(chains(edges,objects))
    chosen=[t for t,_,_ in paths]
    used={x[0] for t in chosen for x in t}
    rest=[e for e in edges if e[0] not in used]
    chosen.append(rest)
    base=audit(group(chosen)) if lanes else None
    trace=[line(e).buffer(e[5]/2) for e in edges]
    shapes=[o[-1] for o in objects]+trace
    lookup=sh.STRtree(shapes)
    created=[]
    revised={}
    stats=Counter()
    for idx,(t,start,end) in sorted(enumerate(paths),key=lambda it:-score(cost(it[1][0]) or (0,)*6,phase)):
        _,n,l,p,_,w,_=t[0]
        q=t[-1][4]
        ids={e[0]for e in t}
        old=cost(t)
        if not old or n in fixed or not n or p==q:continue
        origin=center(t)
        if n==net:
            if phase!='corridor':continue
            if l in plane and old[0]>0 and plane[l].covers(origin.buffer(.21*w)) and (
                plane[l].covers(origin.buffer(w/2)) or not len(guard[l].query(origin.buffer(w/2).difference(plane[l]),predicate='dwithin',distance=.06))):
                chosen[idx]=[]
                revised[t[0][0]]=dict(ids=sorted(ids),route=[],net=n,layer=l)
                stats['covered']+=1
            continue
        if len(t)<2:continue

        if phase=='corridor' and 'trunk' in (start[0],end[0]):continue
        # Keep through-contacts anchored even when the trace passes over a land.
        near=lookup.query(origin,predicate='dwithin',distance=w/2-.0001)
        sites=[shapes[i] for i in near if i<len(objects) and objects[i][:2]==(n,l)]
        if any(not (s.covers(sh.Point(p)) or s.covers(sh.Point(q)))for s in sites):continue
        sols=[]
        for route in chain_variants(t,start,end,phase):
            if not route or len(route)>len(t)+1:continue
            if phase!='corridor' and any(anchor[0] in ('trunk','end','tap') and abs(delta(angle(*before[3:5])-before[-1]/2-angle(*after[3:5])+after[-1]/2))>.001
                   for before,after,anchor in ((t[0],route[0],start),(reverse(t)[0],reverse(route)[0],end))):continue
            c=cost(route)
            if (l==reference_layer or phase!='corridor') and span(route)>span(t)+.0001:continue
            if not c or c[0]>old[0]+.001 or c[4]>old[4] or c[1]>old[1]+(.45 if phase=='corridor' else .88):continue
            if any(length(e)>2.83 for e in route if not e[0] and not e[-1] and min(abs(x-y)for x,y in zip(*e[3:5]))>.00001):continue
            gain=score(old,phase)-score(c,phase)
            if gain<.02:continue
            if l==reference_layer and phase!='corridor' and c[2]>old[2]+(.04 if phase=='escape' else .55):continue
            sols.append((-gain,c,route))
        for _,c,route in sorted(sols):
            s=center(route)
            if not s.is_simple:continue
            if l in guard and len(guard[l].query(s,predicate='dwithin',distance=w/2+margin)):
                # Already occupied copper may remain, only protect new encroachment.
                added=s.buffer(w/2).difference(origin.buffer(w/2+.0001))
                if not added.is_empty and len(guard[l].query(added,predicate='dwithin',distance=margin)):continue
            def blocked():
                for i in lookup.query(s,predicate='dwithin',distance=w/2+max(gap,via_gap)+.001):
                    if i<len(objects):
                        m,j,kind,g=objects[i]
                    else:
                        k,m,j,*_=edges[i-len(objects)]
                        if k in ids:continue
                        kind='wire'
                    if j!=l:continue
                    if n==m:
                        if shapes[i].distance(s)<w/2-.0001 and shapes[i].distance(sh.Point(p))>w/2 and shapes[i].distance(sh.Point(q))>w/2:return True
                        continue
                    if shapes[i].distance(s)<w/2+(via_gap if kind in ('hole','via','edge') else gap)+.0001:return True
                return any(j==l and m!=n and g.distance(s)<w/2+gap+.0001 for m,j,g in created)
            if blocked():continue
            chosen[idx]=route
            if n in lanes:
                now=audit(group(chosen))
                if lost_pairs(base,now):
                    chosen[idx]=t
                    continue
                base=now
            created.append((n,l,s.buffer(w/2)))
            revised[t[0][0]]=dict(ids=sorted(ids),route=route,net=n,layer=l)
            stats['simplified']+=1
            stats['turn_gain']+=old[0]-c[0]
            break
    return revised,stats

def nudge(vias,edges,objects,ground,models,allowed,*,pitch=.03,gap=.209):
    """Try sub-pitch moves of free exits. A bound, not a replacement for a refill."""
    obstacles=[o[-1] for o in objects if o[0]!=ground or o[2]!='via']
    obstacles.extend(line(e).buffer(e[5]/2) for e in edges if e[1]!=ground)
    tree=sh.STRtree(obstacles)
    nodes=sh.STRtree([line(e) for e in edges if e[1]==ground])
    result={}
    def octile(a,b):
        dx,dy=sorted(abs(x-y) for x,y in zip(a,b))
        return dy+.4142135623730951*dx
    for k,n,x,y,r in vias:
        if n!=ground or k not in allowed:continue
        anchored=nodes.query(sh.Point(x,y),predicate='dwithin',distance=r)
        if any(min(dist((x,y),p) for p in [nodes.geometries[j].coords[0],nodes.geometries[j].coords[-1]])<.0001 for j in anchored):continue
        tails=[]
        if any([x,y] in data['via'][:-1] for model in models for data in model['pins'].values()):continue
        for model in models:
            for data in model['pins'].values():
                if [x,y] not in data['via']:continue
                path=[p[1:]for p in data['path'][::-1][:max(2,round(1.1/model['step']))]]
                tails.append((data['mm'],path,model['step']))
        if not tails or max(m for m,_,_ in tails)<min(model['p90']for model in models):continue
        options=[]
        for dx in range(-5,6):
            for dy in range(-5,6):
                q=(round(x+pitch*dx,6),round(y+pitch*dy,6))
                if any(nodes.geometries[j].distance(sh.Point(q))>max(r*.5,nodes.geometries[j].distance(sh.Point(x,y))+.000001) for j in anchored):continue
                if dist(q,(x,y))<.0001:continue
                if any(dist(q,result.get(j,(a,b)))<r+z+gap for j,_,a,b,z in vias if j!=k):continue
                if len(tree.query(sh.Point(q),predicate='dwithin',distance=r+gap)):continue
                gain=[]
                for mm,path,step in tails:
                    target=tuple(round(a/step)*step for a in q)
                    gain.append((mm,octile(path[0],path[-1])-octile(target,path[-1])))
                if min(v for _,v in gain)<-1e-6:continue
                weight=sum(mm**3*v for mm,v in gain)
                if weight>0.01:options.append((weight,-dist(q,(x,y)),q))
        if options:result[k]=max(options)[-1]
    return result

def reverse(t):
    return [(k,n,l,b,a,w,-r) for k,n,l,a,b,w,r in t[::-1]]

def span(t):
    return sum(max(0,length(e)-1) for e in t if not e[-1] and min(abs(x-y) for x,y in zip(*e[3:5]))>.00001)

def retap(edges,objects,fixed,guard,net,bundle,vias,avoid,*,shift=0,gap=.181,via_gap=.207,margin=.32,phase='corridor',reference_layer=2):
    """Move a free signal transition only together with both incident escapes."""
    paths=list(chains(edges,objects))
    lanes={v for v in bundle['names'].values()}
    def audit(traces):
        return alignment(bundle,[(n,l,(p[0]-shift,p[1]),(q[0]-shift,q[1]))for _,n,l,p,q,w,r in traces if n in lanes and not r])
    base=audit(edges)
    touches=defaultdict(list)
    for t,a,b in paths:
        for z,v in ((t,a),(reverse(t),b)):
            if v[0]=='via':
                c=v[1].centroid
                touches[z[0][1],round(c.x,5),round(c.y,5)].append(z)
    sh.prepare(avoid)
    ink=sh.STRtree(list(sh.get_parts(avoid)))
    raw=[line(e) for e in edges]
    tree=sh.STRtree(raw)
    land=sh.STRtree([o[3] for o in objects])
    changed={}
    moving={}
    work=edges[:]
    stats=Counter()
    def neighbors(n):
        for pair in base['pairs']:
            if n in pair['pair']:yield next(m for m in pair['pair'] if m!=n)
    order=sorted(vias,key=lambda v:(v[1] not in lanes,v[1],v[2:4]))
    for key,n,x,y,r in order:
        if n in fixed or n==net:continue
        old=touches[n,round(x,5),round(y,5)]
        if len(old)!=2 or len({t[0][2]for t in old})!=2:continue
        ids={e[0]for t in old for e in t}
        if not ids<={e[0]for e in work if e[0]}:continue
        if any(edges[j][1]==n and edges[j][0] not in ids for j in tree.query(sh.Point(x,y),predicate='dwithin',distance=r+.14)):continue
        if any(len(g.query(sh.Point(x,y),predicate='dwithin',distance=r+margin))for g in guard.values()):continue
        if any(cost(t) is None for t in old):continue
        origins=[center(t)for t in old]
        axes=[[x],[y]]
        for t in old:
            for e in t:
                for i,u in enumerate(e[4]):
                    if abs(u-(x,y)[i])<=6:axes[i].append(u)
        for m in neighbors(n):
            for _,nn,l,a,b,w,theta in work:
                if nn!=m or theta or dist(a,b)<3:continue
                for i in (0,1):
                    if a[i]==b[i] and abs(a[i]-(x,y)[i])<4:
                        axes[i].extend([round(a[i]+s*bundle['spacing']*.1,6)for s in (-1,1)])
        def clear(p):
            pt=sh.Point(p)
            if len(ink.query(pt,predicate='dwithin',distance=r+.025)):return False
            if any(len(g.query(pt,predicate='dwithin',distance=r+margin))for g in guard.values()):return False
            for j in land.query(pt,predicate='dwithin',distance=r+via_gap):
                m,l,k,g=objects[j]
                if k!='via' or m!=n or not g.covers(sh.Point(x,y)):return False
            for j in tree.query(pt,predicate='dwithin',distance=r+via_gap+.32):
                k,m,l,a,b,w,h=edges[j]
                if k not in ids and raw[j].distance(pt)<r+w/2+via_gap:return False
            return True

        # Flatten the obstacle query per transition, not per trial route.
        obstacle={}
        for t in old:
            _,_,l,_,_,w,_=t[0]
            scope=center(t).envelope.buffer(7.5)
            obs=[]
            for j in land.query(scope):
                m,ll,k,g=objects[j]
                if ll!=l:continue
                if m==n and (g.covers(sh.Point(x,y)) or g.covers(sh.Point(t[-1][4]))):continue
                obs.append(g.buffer(w/2+(via_gap if k in ('via','hole','edge') else gap),quad_segs=6))
            for j in tree.query(scope):
                k,m,ll,a,b,z,h=edges[j]
                if ll!=l or k in ids:continue
                if m==n and raw[j].distance(sh.Point(t[-1][4]))<.32:continue
                obs.append(raw[j].buffer(w/2+z/2+gap+.002,quad_segs=8))
            obstacle[l]=sh.STRtree(obs)
        def leg(t,origin,p):
            _,_,l,a,_,w,_=t[0]
            oldscore=cost(t)
            choices=[]
            for i,e in enumerate(t):
                b=e[4]
                if b==p:continue
                for seq in bridges(p,b,w):
                    path=[('',n,l,u,v,w,h)for u,v,h in seq if dist(u,v)>.00001]+t[i+1:]
                    if not path or len(path)>len(t)+1:continue
                    c=cost(path)
                    if not c or c[4]>oldscore[4] or c[0]>oldscore[0]+1.01:continue
                    if span(path)>span(t)+(.75 if l!=reference_layer else .00001):continue
                    if any(length(edge)>2.8 for edge in path if not edge[0] and not edge[-1] and min(abs(z-y) for z,y in zip(*edge[3:5]))>1e-5):continue
                    choices.append((score(c,phase),path,c))
            for _,path,c in sorted(choices):
                s=center(path)
                if not s.is_simple or len(obstacle[l].query(s,predicate='intersects')):continue
                if l in guard and len(guard[l].query(s,predicate='dwithin',distance=w/2+margin)):
                    add=s.buffer(w/2).difference(origin.buffer(w/2+.0001))
                    if len(guard[l].query(add,predicate='dwithin',distance=margin)):continue
                yield path,c
                break
        options=[]
        others=[e for e in work if e[0] not in ids]
        start=[sum(v)for v in zip(*map(cost,old))]
        coords=set((a,b)for a in axes[0]for b in axes[1])
        for i in [0,1]:
            for u in axes[i]:
                for step in [-2,-1.2,-.8,-.4,-.3,-.2,-.1,.1,.2,.3,.4,.8,1.2,2]:
                    coords.add((u,round(y+step,6)) if i==0 else (round(x+step,6),u))
        for p in sorted(coords):
            if not .04<dist(p,(x,y))<=6 or not clear(p):continue
            pair=[]
            for t,o in zip(old,origins):
                z=next(leg(t,o,p),None)
                if not z:break
                pair.append(z)
            if len(pair)!=2:continue
            value=[sum(v) for v in zip(*(z[1]for z in pair))]
            if value[0]>start[0]+.0001 or value[1]>start[1]+.4:continue
            now=audit(others+pair[0][0]+pair[1][0]) if n in lanes else base
            if lost_pairs(base,now):continue
            gain=3*(start[0]-value[0])+score(start,phase)-score(value,phase)+.8*(now['ordered']-base['ordered']+base['reverse']-now['reverse']+base['tight']-now['tight'])
            if gain>.1:options.append((gain,p,pair,now,start[0]-value[0]))
        if not options:continue
        gain,p,pair,base,delta_turn=max(options,key=lambda z:z[0])
        stats['via_turn_gain']+=delta_turn
        stats['via_moves']+=1
        moving[key]=p
        for t,(path,c) in zip(old,pair):
            changed[t[0][0]]=dict(net=n,layer=t[0][2],route=path,ids=[e[0]for e in t])
        work=others+pair[0][0]+pair[1][0]
        # Refresh both spatial indexes so subsequent neighbours see the new exits.
        objects=[(m,l,k,sh.Point(p).buffer(r,quad_segs=24) if k=='via' and m==n and g.covers(sh.Point(x,y)) else g) for m,l,k,g in objects]
        land=sh.STRtree([o[3] for o in objects])
        edges=work
        raw=[line(e)for e in work]
        tree=sh.STRtree(raw)
    return changed,moving,stats

def supported(edges,objects,plane,guard,net,*,trim=False):
    """Retain full-width bridges where bare pour does not cover the original copper.

    Any partial bridge terminates inside solid pour at both cuts. Forbid dropping
    copper touching the measured return corridors. Refill and re-audit afterwards.
    """
    edits={}
    for t,_,_ in chains(edges,objects):
        k,n,l,p,q,w,_=t[0]
        if n!=net or len(t)<2:continue
        g=plane[l]
        def keep(e):
            loss=line(e).buffer(w/2).difference(g)
            return (not loss.is_empty and (loss.area>(.00085 if trim else .000001) or len(guard[l].query(loss,predicate='dwithin',distance=.05))))
        active=[i for i,e in enumerate(t)if keep(e)]
        route=[]
        if active:
            a,b=min(active),max(active)
            while a and not g.covers(sh.Point(t[a][3]).buffer(w*(.51 if trim else .8))):a-=1
            while b+1<len(t) and not g.covers(sh.Point(t[b][4]).buffer(w*(.51 if trim else .8))):b+=1
            route=t[a:b+1]
            if route==t or (not trim and min(length(route[0]),length(route[-1]))<.39):continue
        edits[k]=dict(net=n,layer=l,ids=[e[0]for e in t],route=route)
    return edits

def escape(t,anchor,phase):
    """Enumerate tangencies from a straight run into a land, or a compact diagonal escape."""
    k,n,l,p,_,w,_=t[0]
    if anchor[0] not in ('via','pad'):return
    for i,e in enumerate(t[1:],1):
        if e[-1]:continue
        b=e[4]
        for a in sorted(set(land_points(p,anchor,w,[e[3],b],phase=='ease'))):
            if a==b:continue
            for axis in (0,1):
                if i<len(t)-1 and e[3][1-axis]!=b[1-axis]:continue
                size=abs(a[1-axis]-b[1-axis])
                reach=abs(a[axis]-b[axis])
                if not .045<size<2.2 or reach<size:continue
                sign=1 if (a[0]-b[0])*(a[1]-b[1])*(1-2*axis)>0 else -1
                for alpha in (range(20,76,5) if phase=='ease' else (25,35,45,60,75)):
                    d=size/tan(radians(alpha/2))
                    if d>reach-.4:continue
                    if size/(1-cos(radians(alpha)))<w*.92:continue
                    x=list(b)
                    x[axis]=round(a[axis]+math.copysign(d,b[axis]-a[axis]),6)
                    m=tuple(x)
                    yield [('',n,l,a,m,w,-sign*alpha),('',n,l,m,b,w,0)]+t[i+1:]
                if size<.3 or reach-size<.4:continue
                x=list(b)
                x[axis]=round(a[axis]+math.copysign(size,b[axis]-a[axis]),6)
                m=tuple(x)
                yield [('',n,l,a,m,w,0),('',n,l,m,b,w,0)]+t[i+1:]

def ease(t):
    """Recompute tangent reverse arcs, keeping the same two axial corridors."""
    for i,(a,b) in enumerate(zip(t,t[1:])):
        if not i or i+2>=len(t) or abs(a[-1])<40 or a[-1]!=-b[-1]:continue
        before,after=t[i-1],t[i+2]
        if before[-1] or after[-1]:continue
        k,n,l,p,_,w,_=before
        q=after[4]
        for target in [25,30,35,40,45,50,55]:
            if target>=abs(a[-1]):continue
            h=dist(a[3],b[4])*sin(radians(abs(a[-1])/2))
            projected=h/tan(radians(target/2))
            extra=(projected-dist(a[3],b[4])*cos(radians(abs(a[-1])/2)))/2
            if min(length(before),length(after))-extra<.4:continue
            u=offset(a[3],p,extra)
            v=offset(b[4],q,extra)
            mid=tuple(round((x+y)/2,6) for x,y in zip(u,v))
            deg=math.copysign(target,a[-1])
            yield t[:i-1]+[('',n,l,p,u,w,0),('',n,l,u,mid,w,deg),('',n,l,mid,v,w,-deg),('',n,l,v,q,w,0)]+t[i+3:]


def face_entries(edges,objects,fixed,guard,net,bundle,*,margin=.32,gap=.18):
    """Aim curved escapes through the short face of an elongated pad.

    Leave the turn angle and the main straight axis intact. Avoid an acute notch
    along a long side, and keep clearance to the measured return corridors.
    """
    lands=[*objects,*[(e[1],e[2],'trace',line(e).buffer(e[5]/2))for e in edges]]
    tree=sh.STRtree([o[-1]for o in lands])
    changes={}
    added=[]
    # Do not alter measured bus runs in this cosmetic pass.
    lanes=set(bundle['names'].values()) if bundle else set()
    for t,start,end in chains(edges,objects):
        if len(t)<2:continue
        for route,anchor in ((t,start),(reverse(t),end)):
            k,n,l,p,q,w,r=route[0]
            if not r or n in fixed or n in lanes or n==net or anchor[0]!='pad' or route[1][-1]:continue
            b=route[1][4]
            axis=0 if b[1]==q[1] else 1
            if b[1-axis]!=q[1-axis]:continue
            g=anchor[1]
            lo,hi=g.bounds[:2],g.bounds[2:]
            c=g.centroid.coords[0]
            if hi[axis]-lo[axis]<1.5*(hi[1-axis]-lo[1-axis]):continue
            if abs(p[1-axis]-c[1-axis])<w/4:continue
            face=hi[axis]-.65*w if b[axis]>c[axis] else lo[axis]+.65*w
            a=list(c)
            a[axis]=face
            a=tuple(round(v,6)for v in a)
            if not g.covers(sh.Point(a).buffer(w/2)):continue
            h=abs(a[1-axis]-b[1-axis])
            if h<.001:continue
            u=list(b)
            u[axis]=round(face+math.copysign(h/tan(radians(abs(r)/2)),b[axis]-face),6)
            u=tuple(u)
            if abs(u[axis]-face)+.4>abs(b[axis]-face):continue
            trial=[('',n,l,a,u,w,r),('',n,l,u,b,w,0)]+route[2:]
            if abs(delta(angle(a,u)+r/2-angle(u,b)))>.005:continue
            s=center(trial[:2])
            if length(trial[0])>length(route[0])+1.6:continue
            if l in guard and len(guard[l].query(s,predicate='dwithin',distance=margin+w/2)):continue
            if any(lands[i][0]!=n and lands[i][1]==l for i in tree.query(s,predicate='dwithin',distance=gap+w/2)):continue
            if any(ll==l and s.distance(shape)<w/2+gap for ll,shape in added):continue
            added.append((l,s.buffer(w/2)))
            changes[k]=dict(net=n,layer=l,ids=[e[0]for e in route],route=trial)
            break
    return changes

if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('bends',type=int)
    p.add_argument('sweeps',type=float,nargs='*')
    a=p.parse_args()
    print(a.bends+sum(map(abs,a.sweeps))/45)

