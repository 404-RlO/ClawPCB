"""Round free, constant-width PCB elbows and offsets using real tangent arcs (mm)."""
import argparse
import math
from collections import Counter,defaultdict
import shapely as sh


def curve(a,b,sweep):
    """Polyline for clearance and drawing only. Board output retains the analytic arc."""
    if not 0<abs(sweep)<=180 or a==b:raise ValueError("invalid circular arc")
    theta=math.radians(sweep)
    r=math.dist(a,b)/(2*math.sin(theta/2))
    start=math.atan2(b[1]-a[1],b[0]-a[0])-theta/2
    count=max(4,math.ceil(abs(theta)*math.sqrt(abs(r)/.002)))
    def point(i):
        angle=start+theta*i/count
        return (a[0]+r*(math.sin(angle)-math.sin(start)),a[1]-r*(math.cos(angle)-math.cos(start)))
    return sh.LineString([a]+[point(i) for i in range(1,count)]+[b])


def fillets(tracks,objects,fixed,steps,*,clearance=.185,via_gap=.212,minimum=.4,selective=False):
    """Only change degree-two corners outside lands. Preserve branches, taps and vias.

    tracks: (id,net,layer,start,end,width). Objects: (net,layer,kind,polygon).
    Result maps original ids to one or more (start,end,signed sweep) pieces.
    """
    if min(clearance,via_gap,minimum)<=0:raise ValueError('invalid fabrication limits')
    point=lambda p:tuple(round(v,6) for v in p)
    segments={k:[point(a),point(b)] for k,n,l,a,b,w in tracks}
    if len(segments)!=len(tracks):raise ValueError('duplicate trace id')
    original={k:tuple(v) for k,v in segments.items()}
    widths={k:w for k,n,l,a,b,w in tracks}
    ends=defaultdict(list)
    for k,n,l,a,b,w in tracks:
        for p in segments[k]:ends[n,l,p].append(k)
    shapes=list(objects)+[(n,l,'trace',sh.LineString([a,b]).buffer(w/2)) for k,n,l,a,b,w in tracks]
    tree=sh.STRtree([r[-1] for r in shapes])
    created=[]
    arcs={}
    counts=Counter()
    def free(n,l,p):
        pt=sh.Point(p)
        for j in tree.query(pt,predicate='intersects'):
            net,layer,kind,g=shapes[j]
            if net==n and layer==l and (kind!='trace' or tracks[j-len(objects)][0] not in ends[n,l,p]):
                return False
        return True
    def legal(n,l,w,path,ignore):
        r=w/2
        for j in tree.query(path,predicate='dwithin',distance=r+max(clearance,via_gap)+.002):
            net,layer,kind,g=shapes[j]
            if layer!=l:continue
            if net==n:
                if kind=='trace' and tracks[j-len(objects)][0] in ignore:continue
                if path.distance(g)<r-.0005:return False
            elif path.distance(g)<r+(.001+(via_gap if kind in ('via','hole','edge') else clearance)):
                return False
        return not any(ll==l and nn!=n and path.distance(g)<r+clearance+.001 for nn,ll,g in created)
    def shift(p,q,d):
        return point([x+(y-x)*d/math.dist(p,q) for x,y in zip(p,q)])
    def angle(p,q):
        return math.atan2(q[1]-p[1],q[0]-p[0])
    def rotation(p,q,r):
        return (math.degrees(angle(q,r)-angle(p,q))+180)%360-180
    def neighbour(n,l,p,i):
        keys=ends[n,l,p]
        if len(keys)!=2 or i not in keys or not free(n,l,p):return
        j=next(key for key in keys if key!=i)
        if j in arcs or widths[i]!=widths[j] or p not in segments[j]:return
        return j,1-segments[j].index(p)
    def orient(k,index,new):
        segments[k][1-index]=new
    def commit(k,n,l,w,pieces,kind):
        arcs[k]=pieces
        for a,b,deg in pieces:
            created.append((n,l,curve(a,b,deg).buffer(w/2)))
        counts[kind]+=1
    def signature(n,l,a,b):
        return n,l,*sorted(tuple(round(v,5) for v in p) for p in [a,b])
    jogs={signature(s['net'],s['layer'],s['a'],s['b']) for s in steps}
    shoulders={ (n,l,p) for n,l,a,b in jogs for p in (a,b) }
    def priority(t):
        k,n,l,a,b,w=t
        return (0 if signature(n,l,a,b) in jogs else 1,-math.dist(a,b),l,a,b)
    ordered=sorted(tracks,key=priority)
    for k,n,l,a,b,w in ordered:
        if n in fixed or k in arcs or tuple(segments[k])!=original[k]:continue
        a,b=segments[k]
        left,right=neighbour(n,l,a,k),neighbour(n,l,b,k)
        if not left or not right:continue
        i,ix=left
        j,jx=right
        x,y=segments[i][ix],segments[j][jx]
        da,db=rotation(x,a,b),rotation(a,b,y)
        if max(abs(abs(z)-45) for z in (da,db))>.002:continue
        span=math.dist(a,b)/math.sqrt(2)
        sign=1 if da>0 else -1
        step=signature(n,l,a,b) in jogs
        # Leave ordinary short chamfers and offsets alone in module routing.
        if selective and not step and (da*db<0 or span<=max(.35,1.5*w)):continue
        if da*db>0:
            if min(abs(a[0]-b[0]),abs(a[1]-b[1]))<1e-5:continue
            # Prefer a consistent radius slightly larger than one trace width.
            # Larger radii can turn around obstacles on the inside of a bend.
            r0=max(.18,math.ceil(w*40)/50)
            radii=[r0,max(r0,span*.75),max(r0,span),max(r0,span*1.3),max(r0,span*1.65)]
            near=any((n,l,tuple(round(v,5) for v in p)) in shoulders for p in (a,b))
            if near:radii.extend([span*1.25,span*1.5])
            candidates=[(r-span,90) for r in radii if r>=.7*w and (r<=span*.9 or near)]
        elif step or (span>=.8 and span<=2.2):
            # Symmetric S made from two tangent arcs. Avoid sharp hairpins.
            candidates=[]
            for theta in (65,60,55,50,45,40,35,30,25):
                r=span/(2*(1-math.cos(math.radians(theta))))
                if r>=.8*w and (step or theta>=60):candidates.append((r*math.sin(math.radians(theta))-span/2,theta))
        else:continue
        for cut,theta in candidates:
            p,q=shift(a,x,cut),shift(b,y,cut)
            if min(math.dist(a,x),math.dist(b,y))<cut+minimum-1e-6:continue
            if theta==90:
                parts=[(p,q,sign*90)]
            else:
                mid=point(((p[0]+q[0])/2,(p[1]+q[1])/2))
                parts=[(p,mid,theta*sign),(mid,q,-theta*sign)]
            if not all(legal(n,l,w,curve(*part),{k,i,j}) for part in parts):continue
            if cut<0 and not all(legal(n,l,w,sh.LineString(z),{k,i,j}) for z in ((p,a),(q,b))):continue
            orient(i,ix,p)
            orient(j,jx,q)
            commit(k,n,l,w,parts,'elbows' if theta==90 else 'offsets')
            if cut<0:
                for z in ((p,a),(q,b)):created.append((n,l,sh.LineString(z).buffer(w/2)))
            break
    # Reroute a constrained long diagonal through a free orthogonal bay.
    # Keep both endpoint headings. Try both sides, using a real quarter turn.
    # No artificial collinear splits.
    for k,n,l,a,b,w in ordered:
        if k in arcs or n in fixed or math.dist(a,b)<3 or tuple(segments[k])!=original[k]:continue
        a,b=segments[k]
        dx,dy=b[0]-a[0],b[1]-a[1]
        if abs(abs(dx)-abs(dy))>1e-5:continue
        span=abs(dx)
        radius=max(.4,1.25*w)
        if span<=radius+1.25:continue
        done=False
        for lead in [span*.36,span*.42,span*.30,span*.24,1.5,.9]:
            tail=lead
            if lead>2.1 or span-2*lead-radius<.4:continue
            p=shift(a,b,lead*math.sqrt(2))
            q=shift(b,a,tail*math.sqrt(2))
            for corner in [(p[0],q[1]),(q[0],p[1])]:
                t=shift(corner,p,radius)
                u=shift(corner,q,radius)
                degree=round(rotation(p,corner,q))
                parts=[(a,p,0),(p,t,0),(t,u,degree),(u,q,0),(q,b,0)]
                # The first/last segments lie entirely on the original track.
                paths=[curve(s,e,d) if d else sh.LineString([s,e]) for s,e,d in parts[1:-1]]
                if not all(legal(n,l,w,z,{k}) for z in paths):continue
                arcs[k]=parts
                for z in paths:created.append((n,l,z.buffer(w/2)))
                counts['bays']+=1
                done=True
                break
            if done:break
    # Smooth a remaining step with a tangent transition. Keep enough straight
    # length on both sides and leave every branch at its original position.
    for k,n,l,a,b,w in ordered:
        if k in arcs or n in fixed or signature(n,l,a,b) not in jogs:continue
        for endpoint in (0,1):
            p,x=segments[k][endpoint],segments[k][1-endpoint]
            right=neighbour(n,l,p,k)
            if not right:continue
            j,ix=right
            y=segments[j][ix]
            turn=rotation(x,p,y)
            if abs(abs(turn)-45)>.002:continue
            cut=max(w,.25)*math.tan(math.pi/8)
            if min(math.dist(x,p),math.dist(p,y))<cut+minimum:continue
            u,v=shift(p,x,cut),shift(p,y,cut)
            sweep=45 if turn>0 else -45
            if not legal(n,l,w,curve(u,v,sweep),{k,j}):continue
            segments[k][endpoint]=u
            orient(j,ix,v)
            arcs.setdefault(('extra',k),[]).append((u,v,sweep))
            created.append((n,l,curve(u,v,sweep).buffer(w/2)))
            counts['shoulders']+=1
    changes={k:[(*v,0)] for k,v in segments.items() if k not in arcs and tuple(v)!=original[k]}
    for key,parts in arcs.items():
        if isinstance(key,tuple) and key[0]=='extra':changes[key[1]].extend(parts)
        else:changes[key]=parts
    return changes,dict(counts)


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('sweep',type=float,help='sample a signed arc on a unit chord')
    a=ap.parse_args()
    print(curve((0,0),(1,0),a.sweep).wkt)
