"""Two-layer bus readability on centre lines in millimetres; no SI inference."""
from collections import defaultdict
from itertools import combinations
from math import dist,hypot,acos,degrees
from statistics import median
from shapely.geometry import LineString

def readability(tracks,vias,nets,split=16):
    """Different nets only. Parallel projected copper overlaps are separate from hits."""
    layers={1:[],2:[]}
    ends=defaultdict(lambda:defaultdict(list))
    for n,l,x,y,u,v,w,angle in tracks:
        if n not in nets:continue
        if angle or l not in layers:raise ValueError('Expected straight two-layer traces')
        a,b=(x,y),(u,v)
        layers[l].append((n,LineString([a,b]),w*.0254))
        for p,q in [(a,b),(b,a)]:
            ends[n,l][p].append(q)
    hits=set()
    overlaps=[]
    for n,g,w in layers[1]:
        (x,y),(u,v)=g.coords
        dx,dy=(u-x)/g.length,(v-y)/g.length
        for m,h,s in layers[2]:
            if n==m:continue
            (a,b),(c,d)=h.coords
            if abs(dx*(d-b)-dy*(c-a))<1e-7:
                gap=g.distance(h)
                if gap>=(w+s)/2:continue
                start,end=sorted((dx*(a-x)+dy*(b-y),dx*(c-x)+dy*(d-y)))
                length=min(end,g.length)-max(start,0)
                if length>1e-6:overlaps.append((n,m,round(length,5),round(gap,5)))
            else:
                j=g.intersection(h)
                if not j.is_empty:hits.add((n,m,round(j.x,5),round(j.y,5)))
    holes=[(n,(x,y))for n,x,y,*_ in vias if n in nets]
    nearest=[min(dist(p,q)for m,q in holes if m!=n)for n,p in holes]
    pairs=[(n,m,round(dist(p,q),5))for (n,p),(m,q) in combinations(holes,2)
           if n!=m and dist(p,q)<=1.00001]
    turns=[]
    for n,p in holes:
        vec=[]
        for l in (1,2):
            # Some reference traces terminate inside the annulus, off centre.
            pts=[q for t,adj in ends[n,l].items() if dist(t,p)<.0001 for q in adj]
            if len(pts)!=1:break
            q=pts[0]
            vec.append(tuple((a-b)/dist(p,q) for a,b in zip(q,p)))
        if len(vec)==2:
            cosine=-sum(a*b for a,b in zip(*vec))
            turns.append(round(degrees(acos(min(1,max(-1,cosine)))),3))
    return dict(crossings=len(hits),fpc_hits=sum(y<split for n,m,x,y in hits),points=sorted(hits),
                overlap_mm=round(sum(r[2]for r in overlaps),5),overlaps=overlaps,
                close_pairs=len(pairs),pairs=pairs,median_nn=round(median(nearest),5),
                min_nn=round(min(nearest),5),crowded=sum(d<=1.00001 for d in nearest),
                turn_vias=len(turns),via_deflection=round(sum(turns),2),via_angles=turns)

