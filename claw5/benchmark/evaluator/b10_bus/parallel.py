"""Projected same-layer parallel coverage, in mm. A readability metric, not SI approval."""
from collections import defaultdict
from math import hypot

def union(intervals):
    out=[]
    for a,b in sorted(intervals):
        if out and a<=out[-1][1]+.00002:
            out[-1]=(out[-1][0],max(b,out[-1][1]))
        else:
            out.append((a,b))
    return out

def parallel(lines, max_gap=1., min_span=2.):
    if min_span<=0 or max_gap<=0:raise ValueError("Expected positive lengths")
    axes=defaultdict(list)
    for n,l,x,y,u,v in lines:
        dx,dy=u-x,v-y
        length=hypot(dx,dy)
        if not length:raise ValueError("Zero-length track")
        if dx<0 or (not dx and dy<0):dx,dy=-dx,-dy
        a,b=round(dx/length,4),round(dy/length,4)
        key=(n,l,a,b,round(a*y-b*x,4))
        axes[key].append(sorted([a*x+b*y,a*u+b*v]))
    runs=[(*key,start,end) for key,items in axes.items() for start,end in union(items)]
    total=covered=0.
    for n,l,a,b,c,start,end in runs:
        total+=end-start
        shadows=[]
        for m,k,i,j,d,lo,hi in runs:
            if m==n or (k,i,j)!=(l,a,b) or not .0001<abs(c-d)<=max_gap+.0001:continue
            f,t=max(lo,start),min(hi,end)
            if t-f>=min_span-.0001:shadows.append((f,t))
        covered+=sum(t-f for f,t in union(shadows))
    return dict(covered_mm=round(covered,3),parallel_pct=round(100*covered/total,2) if total else 0)

