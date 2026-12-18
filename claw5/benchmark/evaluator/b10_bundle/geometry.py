"""Camera-only metrics on final centre lines, dimensions in mm."""
from collections import defaultdict,Counter
from math import dist,hypot
from pathlib import Path
import sys
HERE=Path(__file__).resolve().parent
sys.path[:0]=[str(HERE.parent/'b10_bus'),str(HERE.parents[2]/'scripts')]
from parallel import parallel,union
from pcb_stairs import measure_steps,direction
BUS={f'D_DATA{i}'for i in range(8)}

def background(tracks,vias):
    return (Counter(tuple(t) for t in tracks if t[0] not in BUS),
            Counter(tuple(v) for v in vias if v[0] not in BUS))

def bundle_span(lines,width=4):
    """Longest common continuous axis run of at least width distinct nearby nets."""
    axes=defaultdict(list)
    for n,l,x,y,u,v in lines:
        if x==u:axes[l,0,x,n].append(sorted((y,v)))
        elif y==v:axes[l,1,y,n].append(sorted((x,u)))
    groups=defaultdict(list)
    for (l,d,c,n),spans in axes.items():
        for a,b in union(spans):
            if b-a>=1.99999:groups[l,d].append((c,n,a,b))
    best=uniform=0.
    for runs in groups.values():
        runs.sort()
        def visit(i,seen,a,b):
            if len(seen)==width:return b-a
            span=0.
            for j in range(i+1,len(runs)):
                c,n,u,v=runs[j]
                gap=c-runs[i][0]
                if gap>1.00001:break
                if gap<.00001 or n in seen or min(b,v)-max(a,u)<1.99999:continue
                span=max(span,visit(j,seen|{n},max(a,u),min(b,v)))
            return span
        for i,(c,n,a,b) in enumerate(runs):
            best=max(best,visit(i,{n},a,b))
            uniform+=sum(v-u for u,v in union((max(a,x),min(b,y))for d,m,x,y in runs
                if m!=n and abs(abs(c-d)-.6)<.00001 and min(b,y)-max(a,x)>=1.99999))
    return round(best,3),uniform

def stats(tracks,vias):
    lines=[t[:6]for t in tracks if t[0] in BUS]
    assert not any(t[7]for t in tracks if t[0] in BUS)
    assert {t[0] for t in lines}==BUS
    holes=[(n,(x,y)) for n,x,y,*_ in vias if n in BUS]
    graph=defaultdict(list)
    legs=[]
    for n,l,x,y,u,v in lines:
        a,b=(x,y),(u,v)
        legs.append(dict(net=n,layer=l,a=a,b=b))
        graph[n,l,a].append(direction(a,b))
        graph[n,l,b].append(direction(b,a))
    bends=[]
    for (n,l,p),ds in graph.items():
        if len(ds)!=2 or (n,p) in holes:continue
        if None in ds or (ds[1]-ds[0])%8!=4:bends.append((n,l,p,set(ds)))
    paired=sum(any(m!=n and l==k and d==e and dist(p,q)<=1.20001 for m,k,q,e in bends)for n,l,p,d in bends)
    aligned=sum(any(m!=n and (x==u or y==v) and .0001<hypot(x-u,y-v)<=3.50001 for m,(u,v) in holes)for n,(x,y) in holes)
    steps=measure_steps(legs,[dict(net=n,at=p)for n,p in holes])['count']
    length=sum(dist(e['a'],e['b']) for e in legs)
    span,uniform=bundle_span(lines)
    return dict(bus=parallel(lines)['parallel_pct'],span=span,span5=bundle_span(lines,5)[0],span6=bundle_span(lines,6)[0],
                pitch=round(100*uniform/length,2),
                camera_mm=round(length,3),turns=len(bends),paired=paired,jogs=steps,aligned=aligned,holes=len(holes))

