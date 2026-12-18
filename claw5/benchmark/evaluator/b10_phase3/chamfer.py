"""Repair isolated 90-degree joins of two free line ends after warm tree re-routing."""
import shapely as sh
from collections import defaultdict
from math import dist

def repair(lines,vias,pads,width):
    out=list(lines)
    graph=defaultdict(list)
    obstacles=[]
    for i,(n,l,a,b) in enumerate(lines):
        graph[n,l,a].append((i,2,b))
        graph[n,l,b].append((i,3,a))
        obstacles.append((n,l,sh.LineString([a,b]),width[n]*.0127))
    obstacles.extend((n,0,sh.Point(x,y),.3175)for n,x,y in vias)
    for ref,n,x,y,w,h,t,k in pads:
        obstacles.append((n,0 if t else 1,sh.box(x-w/2,y-h/2,x+w/2,y+h/2),0))
    for (n,l,p),ends in graph.items():
        if len(ends)!=2 or n.startswith(('USB_D','OC')):continue
        (i,j,a),(u,v,b)=ends
        if out[i]!=lines[i] or out[u]!=lines[u]:continue
        if abs(sum((x-z)*(y-z) for x,y,z in zip(a,b,p)))>1e-7:continue
        for cut in (.7,.5,.3,.2):
            if min(dist(p,a),dist(p,b))<cut+.4:continue
            def trim(q):
                return tuple(round(z+(x-z)*cut/dist(q,p),6)for x,z in zip(q,p))
            x,y=trim(a),trim(b)
            region=sh.Polygon([x,p,y])
            if any(k in (l,0) and idx not in (i,u) and region.distance(g)<r+width[n]*.0127+(.205 if m!=n else .00005)
                   for idx,(m,k,g,r) in enumerate(obstacles)):continue
            for ix,col,xy in ((i,j,x),(u,v,y)):
                q=list(out[ix]);q[col]=xy;out[ix]=tuple(q)
            out.append((n,l,x,y))
            obstacles.append((n,l,sh.LineString([x,y]),width[n]*.0127))
            print('chamfer',n,l,p,cut)
            break
    return out
