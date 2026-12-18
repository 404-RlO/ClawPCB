"""Plan a parallel pair between perpendicular two-pad ports. Coordinates in mm."""
import heapq
import math
import numpy as np
import shapely as sh
from numba import njit


@njit
def corridor(free,sx,sy,tx,ty):
    h,w=free.shape
    dist=np.full((h,w,8),2147483647,np.int32)
    prev=np.full((h,w,8),-1,np.int32)
    q=[(0,0,sx,sy,0)]
    dist[sy,sx,0]=0
    dirs=((1,0),(1,1),(0,1),(-1,1),(-1,0),(-1,-1),(0,-1),(1,-1))
    while q:
        _,g,x,y,d=heapq.heappop(q)
        if g!=dist[y,x,d]:continue
        if x==tx and y==ty and d==6:
            path=[(x,y)]
            while prev[y,x,d]>=0:
                p=prev[y,x,d]
                x,y,d=(p//8)%w,p//(8*w),p%8
                path.append((x,y))
            return path
        for turn in (0,-1,1):
            k=(d+turn)%8
            dx,dy=dirs[k]
            length=1 if not turn else (5 if k%2 else 7)
            u,v=x,y
            clear=True
            for j in range(length):
                u+=dx
                v+=dy
                if not (0<=u<w and 0<=v<h and free[v,u]):
                    clear=False
                    break
            if not clear:continue
            cost=g+length*(22 if k%2 else 10)+(100 if turn else 0)
            if cost>=dist[v,u,k]:continue
            a,b=abs(u-tx),abs(v-ty)
            est=10*max(a,b)+5*min(a,b)
            dist[v,u,k]=cost
            prev[v,u,k]=(y*w+x)*8+d
            heapq.heappush(q,(cost+est,cost,u,v,k))
    return [(sx,sy)]


def pair(start,end,obstacles,width=.2032,gap=.19):
    """Ports are [(x,y,width,height),...], corresponding lanes in the same order.
    Local frame: travel along +x at entry, -y at exit. Rotate or reflect other ports.
    """
    if len(start)!=2 or len(end)!=2:raise ValueError('two lanes required')
    (x,y,w,h),(xx,yy,ww,hh)=start
    (u,v,a,b),(uu,vv,aa,bb)=end
    if abs(x-xx)>.001 or abs(v-vv)>.001 or yy<=y or uu<=u:
        raise ValueError('port orientation or order')
    half=(uu-u)/2
    if 2*half<gap+width:raise ValueError('inadequate pitch')
    margin=width/2+gap
    dest=(u+uu)/2
    cy=(y+yy)/2
    stride=.1
    gx=math.ceil((dest-x+6)/stride)
    gy=math.ceil((v-cy+8)/stride)
    xs=dest+(np.arange(gx+61)-gx)*stride
    ys=cy+(np.arange(gy+81)-80)*stride
    block=obstacles.buffer(half+margin+.025,quad_segs=12)
    sh.prepare(block)
    free=~sh.intersects_xy(block,xs[None,:],ys[:,None])
    options=[]
    for lift in (8,6,10,4,2,0,12,-2):
        dy=cy+lift*stride
        divergences=[dy-half-y,dy+half-yy]
        sx=int(np.searchsorted(xs,x+max(w,ww)/2+.85+max(map(abs,divergences))))
        sy=80+lift
        ty=int(np.searchsorted(ys,v+max(b,bb)/2+.2))
        if not (0<=sx<gx and 0<=ty<len(ys) and free[sy,sx] and free[ty,gx]):continue
        path=corridor(free,sx,sy,gx,ty)
        if len(path)<2:continue
        mid=[(xs[i],ys[j]) for i,j in reversed(path)]
        mid.append((dest,v))
        line=sh.LineString(mid).simplify(1e-6)
        # Lane offsets meet at exact mitres, including at the first turn.
        chains=[]
        for i,(px,py,pw,ph) in enumerate(start):
            off=(-1 if i==0 else 1)*half
            center=sh.LineString([(xs[sx]-.35,dy),*line.coords])
            side=sh.offset_curve(center,off,join_style='mitre')
            if side.geom_type!='LineString':break
            drift=abs(divergences[i])
            depart=px+pw/2+.46
            seq=[(px,py),(depart,py),(depart+drift,dy+off),*list(side.coords)[1:]]
            trace=sh.LineString(seq).simplify(1e-7)
            if not trace.is_simple or trace.distance(obstacles)<margin:break
            chains.append(list(trace.coords))
        if len(chains)!=2:continue
        lengths=[sh.LineString(c).length for c in chains]
        diff=lengths[0]-lengths[1]
        # Centre the balance across both ports, keeping endpoints inside the lands.
        trim=min(abs(diff)/2,min(w,ww)/2-width/2-.06)
        tail=abs(diff)/2-trim
        if tail>min(b,bb)/2-width/2-.06:continue
        for i,c in enumerate(chains):
            sign=(1 if i==0 else -1)*(1 if diff>0 else -1)
            c[0]=(c[0][0]+sign*trim,c[0][1])
            c[-1]=(c[-1][0],c[-1][1]+sign*tail)
            chains[i]=[(round(float(X),6),round(float(Y),6))for X,Y in c]
        wire=[sh.LineString(c) for c in chains]
        if wire[0].distance(wire[1])<width+gap:continue
        if any(abs(wire[i].coords[-1][0]-end[i][0])>.001 for i in range(2)):continue
        if abs(wire[0].length-wire[1].length)>.00001:continue
        def good(c):
            vectors=np.diff(c,axis=0)
            angles=np.arctan2(vectors[:,1],vectors[:,0])
            return (np.allclose(angles*4/np.pi,np.rint(angles*4/np.pi),atol=.00001)
                    and np.max(np.abs(np.diff(np.unwrap(angles))))<=math.pi/4+.00001)
        if all(good(c) for c in chains):
            penalty=sum(4 for c in chains for p,r in zip(c,c[1:]) if math.dist(p,r)<.4)
            options.append((penalty+sum(w.length for w in wire)+sum(len(c) for c in chains)+abs(diff),chains))
    if not options:raise ValueError('no matched corridor')
    return min(options)[1]


