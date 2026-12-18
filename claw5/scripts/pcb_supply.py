"""Find one-via replacements for highly indirect two-terminal power twigs.

The input is in mm. Adjacent layers, eligible net and clearances come from
the adapter. No pattern depends on a part designator or board coordinate.
"""
from collections import defaultdict
import math
import shapely as sh
from pcb_branch import chains,quality,alternatives,simplify,parallel


def endpoints(pad,pitch,span):
    for j in range(1,round(span/pitch)+1):
        u=j*pitch
        for dx,dy in ((1,0),(-1,0),(0,1),(0,-1),(1,1),(-1,-1),(1,-1),(-1,1)):
            if math.hypot(dx*u,dy*u)<span+.0001:
                yield (round(pad[0]+u*dx,5),round(pad[1]+u*dy,5))


def routes(a,b):
    yield from alternatives(a,b)
    # Offset a straight feed to go around intervening plated lands.
    for i in (0,1):
        if abs(a[i]-b[i])>.0001:
            continue
        j=1-i
        sign=1 if b[j]>a[j] else -1
        for side in (-1,1):
            for radius in (.5,.6,.7,.8,1.,1.2,1.4,1.6,1.8,2.):
                for left,right in [(0,0),(0,1.),(0,2.),(0,3.),(1.,0.),(2.,0.)]:
                    if abs(a[j]-b[j])<left+right+2*radius+.4:
                        continue
                    def pos(offset,t):
                        xy=[0.,0.]
                        xy[i]=a[i]+offset*side
                        xy[j]=a[j]+sign*t
                        return tuple(xy)
                    end=abs(a[j]-b[j])-right
                    yield [a,pos(0,left),pos(radius,left+radius),pos(radius,end-radius),pos(0,end),b]


def proposals(tracks,objects,net,ports,exclude,top=1,bottom=2,pitch=.1,span=2.2):
    group=[(k,a,b) for k,n,l,a,b,w in tracks if n==net and l==top]
    widths={w for _,n,l,a,b,w in tracks if n==net}
    if len(widths)!=1:
        return []
    width,=widths
    pads=[g for n,l,kind,g in objects if n==net and l==top and kind=='pad']
    def lands(p):
        return [i for i,g in enumerate(pads) if g.covers(sh.Point(p))]
    def anchor(p):
        return p in ports or bool(lands(p))
    # Existing via and its straight stub to a supply pad can feed a new branch.
    taps={}
    for _,a,b in group:
        for p,q in ((a,b),(b,a)):
            if p in ports and lands(q) and math.dist(p,q)<=span:
                taps[q]=p
    # Decompose pad-centre stubs which the editor stored as a separate edge.
    stems={}
    for k,p,q in group:
        for src,target in ((p,q),(q,p)):
            if src in taps and set(lands(src)) & set(lands(target)):
                stems[target]=(k,src)
    obstacles=defaultdict(list)
    for n,l,kind,g in objects:
        if n!=net:
            obstacles[l].append(g.buffer((.212 if kind in ('via','hole','edge') else .185)+width/2))
    for k,n,l,a,b,w in tracks:
        if n!=net:
            obstacles[l].append(sh.LineString([a,b]).buffer(.185+(w+width)/2))
    guards={l:sh.STRtree(items) for l,items in obstacles.items()}
    nearby=[(n,a,b) for _,n,l,a,b,w in tracks if l==bottom and n!=net]
    results=[]
    for keys,seq,head,tail in chains(group,anchor):
        if seq[-1] in taps or seq[-1] in stems:
            keys,seq,head,tail=keys[::-1],seq[::-1],tail,head
        if seq[0] in stems:
            k,src=stems[seq[0]]
            keys,seq=[k]+keys,[src]+seq
        if seq[0] not in taps or not tail or len(seq)<6 or not lands(seq[-1]):
            continue
        a=taps[seq[0]]
        z=seq[-1]
        oldwire=sh.LineString(seq)
        # Never bypass a tap or internal same-net contact.
        if any(ln not in lands(seq[0])+lands(z) and g.distance(oldwire)<=width/2 for ln,g in enumerate(pads)):
            continue
        if any(n==net and l==top and k not in keys and seq[0] not in (p,q)
               and sh.LineString([p,q]).distance(oldwire)<=width for k,n,l,p,q,_ in tracks):
            continue
        for site in endpoints(z,pitch,span):
            spot=sh.Point(site)
            if exclude.intersects(spot):
                continue
            leg=sh.LineString([site,z])
            if len(guards[top].query(leg,predicate='intersects')):
                continue
            for raw in routes(a,site):
                path=simplify(raw)
                if not path or len(path)>len(keys) or len(path)-2>=len(seq)-3:
                    continue
                q=quality(path)
                if q[0] or q[2] or q[3] or q[4] or q[5]+leg.length>=oldwire.length:
                    continue
                candidate=sh.LineString(path)
                if len(guards[bottom].query(candidate,predicate='intersects')):
                    continue
                if any(n==net and l==bottom and a not in (u,v) and
                       sh.LineString([u,v]).distance(candidate)<=width for _,n,l,u,v,w in tracks):
                    continue
                if max(parallel(path,nearby).values(),default=0.)>2.0:
                    continue
                results.append(dict(net=net,keys=keys,old=seq,new=path,pad=z,site=site,width=width,
                                    bends=len(path)-2,saved=round(oldwire.length-candidate.length-leg.length,5)))
    return sorted(results,key=lambda c:(c['bends'],-c['saved'],c['site']))

