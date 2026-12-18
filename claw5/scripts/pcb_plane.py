"""Ground path geometry for double-sided boards, units in mm."""
import heapq
import math
import numpy as np
import shapely as sh
from numba import njit

def check(ok,message):
    if not ok:
        raise ValueError(message)

@njit
def wave(mask,exits,bridges,wanted):
    h,w=mask.shape[1:]
    d=np.full(mask.shape,np.inf)
    trace=np.full(mask.shape,-1,np.int8)
    q=[(0.,0,0,0)]
    q.pop()
    for x,y in exits:
        d[0,y,x]=0
        heapq.heappush(q,(0.,0,x,y))
    moves=((1,0),(-1,0),(0,1),(0,-1),(1,1),(-1,-1),(1,-1),(-1,1))
    remaining=wanted.sum()
    while q and remaining:
        cost,l,x,y=heapq.heappop(q)
        if cost>d[l,y,x]:continue
        if l==0 and wanted[y,x]:
            remaining-=1
        if bridges[y,x] and cost<d[1-l,y,x]:
            d[1-l,y,x]=cost
            trace[1-l,y,x]=8
            heapq.heappush(q,(cost,1-l,x,y))
        for k,(dx,dy) in enumerate(moves):
            u,v=x+dx,y+dy
            if not(0<=u<w and 0<=v<h and mask[l,v,u]):continue
            if dx*dy and not(mask[l,y,u] and mask[l,v,x]):continue
            a=cost+(math.sqrt(2) if dx*dy else 1.)
            if a<d[l,v,u]:
                d[l,v,u]=a
                trace[l,v,u]=k^1
                heapq.heappush(q,(a,l,u,v))
    return d,trace

def distances(top,bottom,smd,nodes,bounds,step=.05,erosion=.04):
    """Route to the largest opposite-side plane, not to any plated transition."""
    xmin,ymin,xmax,ymax=bounds
    if not nodes or not smd or step<=0 or erosion<0:
        raise ValueError("missing ports or invalid grid")
    main=max(sh.get_parts(bottom),key=lambda g:g.area)
    bad=[p for p in nodes if not main.covers(sh.Point(p))]
    direct=[p for p in nodes if p not in bad]
    if not direct:
        raise ValueError("no primary plane contact")
    x=np.arange(xmin,xmax,step)[None,:]
    y=np.arange(ymin,ymax,step)[:,None]
    def mask(g):
        h=g.buffer(-erosion)
        sh.prepare(h)
        return sh.contains_xy(h,x,y)
    cells=np.stack([mask(top),mask(bottom.difference(main))])
    def idx(p):
        x,y=round((p[0]-xmin)/step),round((p[1]-ymin)/step)
        if not (0<=x<cells.shape[2] and 0<=y<cells.shape[1]):
            raise ValueError("port outside raster")
        return x,y
    if len(set(map(idx,nodes)))!=len(nodes):
        raise ValueError("unresolved transitions, refine grid")
    def marks(pts):
        a=np.zeros_like(cells[0])
        for u,v in map(idx,pts):a[v,u]=True
        return a
    check(cells[0][marks(nodes+list(smd.values()))].all() and cells[1][marks(bad)].all(),'grid')
    check(mask(main)[marks(direct)].all(),'exit only on a hairline')
    d,t=wave(cells,np.array(list(map(idx,direct))),marks(bad),marks(smd.values()))
    hops={idx(p):p for p in nodes}
    moves=((1,0),(-1,0),(0,1),(0,-1),(1,1),(-1,-1),(1,-1),(-1,1))
    results={}
    for key,p in smd.items():
        u,v=idx(p)
        l=0
        cost=float(d[l,v,u])*step
        check(math.isfinite(cost),'no path '+key)
        path=[];cross=[]
        while True:
            k=t[l,v,u]
            path.append((l,round(u*step+xmin,5),round(v*step+ymin,5)))
            if k==-1:
                check(hops[u,v] in direct and l==0,'exit')
                cross.append(hops[u,v]);break
            if k==8:
                cross.append(hops[u,v]);l=1-l
            else:
                dx,dy=moves[k];u+=dx;v+=dy
        results[key]=dict(mm=round(cost,4),via=cross,path=path)
    values=[r['mm'] for r in results.values()]
    return dict(step=step,erosion=erosion,nonmain=bad,smd=len(smd),
                p90=float(np.percentile(values,90)),worst=max(values),pins=results)


def visual(old,new):
    issues=[]
    for k in ('bends','segments','short','short_between_bends','right','acute','over_turn','width_steps','variable_nets','vias','total_mm'):
        if new['counts'][k]>old['counts'][k]:issues.append(k)
    for k in ('count','via_short'):
        if new['stairs'][k]>old['stairs'][k]:issues.append(k)
    for k in ('oblique_mm','long_count','long_mm','longest_mm','excess_1mm'):
        if new['direction'][k]>old['direction'][k]:issues.append(k)
    for side in ('all','top','bottom'):
        a,b=(g['direction'] if side=='all' else g['direction'][side] for g in (old,new))
        if b['hv_pct']<a['hv_pct']:issues.append(side+'.hv_pct')
        if side!='all':
            for k in ('oblique_mm','long_count','long_mm','longest_mm','excess_1mm'):
                if b[k]>a[k]:issues.append(side+'.'+k)
    if new['match_groups']!=old['match_groups']:issues.append('matched paths')
    if new['geometry']!='PASS':issues.append('geometry')
    return issues



@njit
def search(copper, exits, start, step):
    h,w = copper.shape
    dist = np.full((h,w),np.inf)
    x,y = start
    dist[y,x] = 0.
    queue = [(0.,x,y)]
    while queue:
        d,x,y = heapq.heappop(queue)
        if d>dist[y,x]:
            continue
        if exits[y,x]:
            return d,dist
        for dx,dy in ((1,0),(-1,0),(0,1),(0,-1),(1,1),(-1,1),(1,-1),(-1,-1)):
            u,v = x+dx,y+dy
            if not (0<=u<w and 0<=v<h and copper[v,u]):
                continue
            if dx and dy and not (copper[y,u] and copper[v,x]):
                continue
            nd = d+step*(math.sqrt(2) if dx and dy else 1.)
            if nd < dist[v,u]:
                dist[v,u] = nd
                heapq.heappush(queue,(nd,u,v))
    return np.inf,dist



def sites(ground,opposing,exclusion,bounds,pitch,edge):
    # Restrict to top copper over the largest continuous reference on the other side.
    xmin,ymin,xmax,ymax=bounds
    xs=np.arange(xmin,xmax,pitch)[None,:]
    ys=np.arange(ymin,ymax,pitch)[:,None]
    ref=max(sh.get_parts(opposing.buffer(-edge)),key=lambda p:p.area)
    def raster(g):
        sh.prepare(g)
        return sh.intersects_xy(g,xs,ys)
    iy,ix=np.nonzero(raster(ground.buffer(-edge)) & raster(ref) & ~raster(exclusion))
    return np.c_[xs[0,ix],ys[iy,0]].round(6)


def ranges(ground,bounds,starts,anchors,points,step=.05):
    xmin,ymin,xmax,ymax=bounds
    region=ground.buffer(-.04)
    sh.prepare(region)
    mask=sh.contains_xy(region,np.arange(xmin,xmax,step)[None,:],np.arange(ymin,ymax,step)[:,None])
    def index(data):
        x,y=np.rint((np.asarray(data)-[xmin,ymin])/step).astype(int).T
        if not np.all(mask[y,x]):
            raise ValueError('terminal outside copper')
        return x,y
    ax,ay=index(anchors)
    target=np.zeros_like(mask)
    target[ay,ax]=True
    ix,iy=index(points)
    costs=[]
    for x,y in zip(*index(starts)):
        d,field=search(mask,target,(int(x),int(y)),step)
        costs.append(np.minimum(d,field[iy,ix]))
    return np.array(costs).round(4)


def exchange(coordinates,costs,budget,minimum_spacing,max_rounds=10):
    """First budget columns identify the current holes. Keep each pin no worse."""
    chosen=list(range(budget))
    if not budget or costs.shape[1]!=len(coordinates) or budget>len(coordinates):
        raise ValueError('invalid site budget')
    initial=costs[:,chosen].min(axis=1)
    if not np.isfinite(initial).all():
        raise ValueError('unreachable terminal')
    active=np.any(costs<initial[:,None],axis=0)
    active[:budget]=True
    pool=np.nonzero(active)[0]
    score=costs[:,pool]
    # The fourth power favours long detours. No pin can exceed its starting distance.
    for iteration in range(max_rounds):
        changed=False
        for j in range(budget):
            keep=chosen[:j]+chosen[j+1:]
            best=costs[:,keep].min(axis=1) if keep else np.full(len(costs),np.inf)
            allowed=np.ones(len(pool),dtype=bool)
            for i in keep:
                delta=coordinates[pool]-coordinates[i]
                allowed &= (delta**2).sum(axis=1)>=minimum_spacing**2-1e-8
            need=best>initial
            if need.any():
                allowed &= (score[need]<=initial[need,None]).all(axis=0)
            indices=np.flatnonzero(allowed)
            if not indices.size:
                continue
            options=np.minimum(best[:,None],score[:,indices])
            penalty=np.sum(options**4,axis=0)
            k=int(np.argmin(penalty))
            if penalty[k]+1e-5<np.sum(np.minimum(best,costs[:,chosen[j]])**4):
                chosen[j]=int(pool[indices[k]])
                changed=True
        if not changed:
            break
    return chosen,initial,costs[:,chosen].min(axis=1)



def redundant_bridges(top,bottom,via,plated,measurements):
    """Candidate groups only. Reject removal if any measured path uses the component."""
    used={tuple(p) for report in measurements for data in report['pins'].values() for p in data['via']}
    forbidden=used|set(plated)
    direct=max(sh.get_parts(bottom),key=lambda g:g.area)
    result=[]
    for poly in sh.get_parts(bottom):
        if poly.equals(direct) or any(poly.covers(sh.Point(p)) for p in forbidden):
            continue
        group=[p for p in via if poly.covers(sh.Point(p))]
        # Each top fragment must have a surviving way out.
        if group and all(any(part.covers(sh.Point(p)) and
                    any(part.covers(sh.Point(q)) for q in set(via+plated)-set(group))
                    for part in sh.get_parts(top)) for p in group):
            result.append(group)
    return result


def spare_stitches(top,main,via,plated,measurements,free):
    # A loose stitch can still be the only exit of a fragment. Retain at
    # least one direct contact per component, and every measured transition.
    used={tuple(p) for report in measurements for data in report['pins'].values() for p in data['via']}
    contacts={p for p in via+plated if main.covers(sh.Point(p))}
    result=[]
    for p in via:
        if p not in free or p in used or p not in contacts:continue
        if any(part.covers(sh.Point(p)) and any(part.covers(sh.Point(q)) for q in contacts-{p})
               for part in sh.get_parts(top)):
            contacts.remove(p)
            result.append(p)
    return result


def reassign(top,bottom,exclusion,bounds,pins,via,plated,measurements,step=.05,pitch=.2,spacing=1.2,free=(),protected=()):
    """Spend redundant bridges or explicitly unlocked spare stitches. Recheck on real copper."""
    if abs(pitch/step-round(pitch/step))>1e-6:raise ValueError('misaligned sampling pitch')
    groups=redundant_bridges(top,bottom,via,plated,measurements)
    # Secondary-plane connections must move atomically. A locked or attached
    # contact protects the entire group, even when today's shortest path skips it.
    blocked=set(protected)
    groups=[group for group in groups if blocked.isdisjoint(group)]
    free=set(free)-blocked
    retired=[p for group in groups for p in group]
    main=max(sh.get_parts(bottom),key=lambda p:p.area)
    if free:
        retired+=spare_stitches(top,main,via,plated,measurements,free)
    if not retired:return [],[]
    anchors=[p for p in via+plated if p not in retired and main.covers(sh.Point(p))]
    pool=sites(top,bottom,exclusion,bounds,pitch,.13)
    allowed=np.ones(len(pool),dtype=bool)
    costs=ranges(top,bounds,list(pins.values()),anchors,pool,step)
    best=np.array([measurements[0]['pins'][k]['mm'] for k in pins])
    new=[]
    for _ in retired:
        savings=np.maximum(0,best[:,None]**4-costs**4).sum(axis=0)
        savings[~allowed]=0
        if not savings.size or savings.max()<=1e-5:
            # Off-plane groups must be removed atomically.
            if len(new)<sum(map(len,groups)):return [],[]
            return retired[:len(new)],new
        j=int(savings.argmax())
        new.append(tuple(map(float,pool[j])))
        best=np.minimum(best,costs[:,j])
        allowed &= np.linalg.norm(pool-pool[j],axis=1)>=spacing
    return retired,new


def plane_gate(before,after):
    if before['pins'].keys()!=after['pins'].keys() or not before['pins']:
        raise ValueError('mismatched or missing ground pins')
    if any(before[k]!=after[k] for k in ('step','erosion')):
        raise ValueError('different grids')
    issues=[]
    for pin,a in before['pins'].items():
        b=after['pins'][pin]
        if not (math.isfinite(a['mm']) and math.isfinite(b['mm'])) or b['mm']>a['mm']+1e-6:
            issues.append(pin)
    if len(after['nonmain'])>len(before['nonmain']):issues.append('off-plane transitions')
    return issues
