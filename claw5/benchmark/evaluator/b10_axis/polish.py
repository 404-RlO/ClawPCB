"""Apply bounded corner and offset cleanup to unbranched, same-layer runs (mm)."""
from itertools import pairwise
from math import copysign, dist
from pcb_stairs import compact, direction, quality
from pcb_refine import paths

def alternatives(a,b):
    if a==b:return
    yield from paths(a,b,step=1000)
    x,y=a
    u,v=b
    dx,dy=u-x,v-y
    # Retain straight trunks through the turn. 0.3 on each axis gives
    # a 0.424 mm diagonal; smaller cuts are not used for new turns.
    for d in (.3,.5,.7):
        if min(abs(dx),abs(dy)) < d+.39999:continue
        p,q=copysign(d,dx),copysign(d,dy)
        yield [a,(round(u-p,5),y),(u,round(y+q,5)),b]
        yield [a,(x,round(v-q,5)),(round(x+p,5),v),b]
    # Two elbows separated by a straight run, including a shifted trunk.
    for flip in (0,1):
        x,y=a[::1-2*flip]
        u,v=b[::1-2*flip]
        if abs(u-x)<1.39999 or abs(v-y)<.99999:continue
        p,q=copysign(.3,u-x),copysign(.3,v-y)
        for t in (x+7*p/3,(x+u)/2,u-7*p/3):
            yield [a,*[(round(j,5),round(k,5))[::1-2*flip] for j,k in
                ((t-p,y),(t,y+q),(t,v-q),(t+p,v))],b]

def cost(q):
    steps,tiny,segs,short,diag,length,longest,longs=q
    return round(.9*steps+1.3*tiny+1.12*segs+.24*short+.73*diag+length+1.0*longs,5)

def optimize(points,clear,lock_start=False,lock_end=False):
    route=list(points)
    if len(route)<3 or len(set(route))!=len(route) or compact(route)!=route:return route
    first,last=direction(*route[:2]),direction(*route[-2:])
    origin=current=quality(route)
    while True:
        best=cost(current)
        chosen=None
        for i in range(len(route)-2):
            for j in range(min(i+10,len(route)-1),i+1,-1):
                for alt in alternatives(route[i],route[j]):
                    if len(alt)>j-i+3:continue
                    trial=compact(route[:i]+alt+route[j+1:])
                    if not trial or len(trial)>len(route) or len(set(trial))!=len(trial):continue
                    if lock_start and direction(*trial[:2])!=first:continue
                    if lock_end and direction(*trial[-2:])!=last:continue
                    rank=quality(trial)
                    if (rank[0]>current[0] or rank[1]>current[1] or rank[7]>current[7]
                        or rank[4]>origin[4]+1.2 or rank[5]>origin[5]+min(.4,.03*origin[5])
                        or cost(rank)>=best):continue
                    if not clear(trial):continue
                    best,chosen=cost(rank),(trial,rank)
        if chosen is None:return route
        route,current=chosen
