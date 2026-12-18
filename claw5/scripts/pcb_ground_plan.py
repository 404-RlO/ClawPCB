"""Plan reference-plane exits using actual two-layer copper, dimensions in mm."""
import math
import heapq
import numpy as np
import shapely as sh
from numba import njit
from scipy.optimize import milp, Bounds, LinearConstraint
from scipy.sparse import csr_matrix
from scipy.spatial import cKDTree


@njit
def reach(mask,bridges,anchors,sx,sy,limit,points):
    """Bounded Dijkstra from one pin. Crossing is legal only at a plated bridge."""
    h,w=mask.shape[1:]
    radius=int(math.ceil(limit))+1
    left=max(sx-radius,0)
    low=max(sy-radius,0)
    d=np.full((2,min(h,sy+radius+1)-low,min(w,sx+radius+1)-left),np.inf)
    q=[(0.,0,sx,sy)]
    d[0,sy-low,sx-left]=0.
    anchor=np.inf
    while q:
        cost,l,x,y=heapq.heappop(q)
        if cost>d[l,y-low,x-left]:continue
        if l==0 and anchors[y,x]:
            anchor=cost
            break
        if bridges[y,x] and cost<d[1-l,y-low,x-left]:
            d[1-l,y-low,x-left]=cost
            heapq.heappush(q,(cost,1-l,x,y))
        for dx,dy in ((-1,0),(1,0),(0,1),(0,-1),(-1,1),(1,-1),(1,1),(-1,-1)):
            u,v=x+dx,y+dy
            if not(0<=u<w and 0<=v<h and mask[l,v,u]):continue
            if dx*dy and not(mask[l,y,u] and mask[l,v,x]):continue
            val=cost+(math.sqrt(2.) if dx*dy else 1.)
            if val<=limit and val<d[l,v-low,u-left]:
                d[l,v-low,u-left]=val
                heapq.heappush(q,(val,l,u,v))
    row=np.full(len(points),anchor)
    for j in range(len(points)):
        x,y=points[j]
        if 0<=y-low<d.shape[1] and 0<=x-left<d.shape[2]:
            row[j]=min(anchor,d[0,y-low,x-left])
    return anchor,row


def matrix(top,bottom,bounds,pins,contacts,points,limits,step=.05,erosion=.04):
    """Return pin-to-fixed and pin-to-movable costs. Never cross an etched gap."""
    if step<=0 or erosion<0 or not pins or not len(points):
        raise ValueError('invalid grid or missing ports')
    xmin,ymin,xmax,ymax=bounds
    x=np.arange(xmin,xmax,step)[None,:]
    y=np.arange(ymin,ymax,step)[:,None]
    def raster(poly):
        g=poly.buffer(-erosion)
        sh.prepare(g)
        return sh.contains_xy(g,x,y)
    main=max(sh.get_parts(bottom),key=lambda g:g.area)
    mask=np.stack((raster(top),raster(bottom.difference(main))))
    solid=raster(main)
    def index(pts):
        coords=np.rint((np.array(pts).reshape(-1,2)-[xmin,ymin])/step).astype(np.int64)
        u,v=coords.T
        if (u<0).any() or (v<0).any() or (u>=x.size).any() or (v>=y.size).any() or not mask[0,v,u].all():
            raise ValueError('unresolved port on source layer')
        return coords
    anchors=np.zeros_like(solid)
    bridges=np.zeros_like(solid)
    for u,v in index(contacts):
        if solid[v,u]:anchors[v,u]=True
        elif mask[1,v,u]:bridges[v,u]=True
        else:raise ValueError('unresolved plated transition')
    pool=index(points)
    if not solid[pool[:,1],pool[:,0]].all():raise ValueError('site outside main plane')
    fixed=[]
    rows=[]
    if len(limits)!=len(pins) or not np.isfinite(limits).all() or np.min(limits)<0:
        raise ValueError('one finite radius per terminal required')
    for (u,v),limit in zip(index(pins),limits):
        a,b=reach(mask,bridges,anchors,u,v,(limit+.001)/step,pool)
        fixed.append(a)
        rows.append(b)
    return (np.asarray(fixed)*step).round(4),(np.asarray(rows)*step).round(4)


def cover_rows(fixed,costs,limits,p90,worst):
    # Integer tail and per-pin caps shared by the relaxation and exact solve.
    tail=len(fixed)-1-math.ceil(.9*(len(fixed)-1))
    caps=np.minimum(limits,worst)
    need=np.flatnonzero(fixed>caps+1e-7)
    soft=np.flatnonzero((fixed>p90+1e-7)&(caps>p90))
    hard=costs[need]<=caps[need,None]+1e-7
    easy=costs[soft]<=p90+1e-7
    return tail,caps,hard,easy


def budget_floor(fixed,costs,limits,p90,worst):
    """Relax integrality and spacing. Skip only budgets below a feasible dual bound."""
    from scipy.optimize import linprog
    tail,_,hard,easy=cover_rows(fixed,costs,limits,p90,worst)
    if not len(hard) and len(easy)<=tail:return 0
    columns=np.vstack((hard,easy))
    # Equal coverage vectors are interchangeable without spacing constraints.
    _,idx=np.unique(np.packbits(columns,axis=0).T,axis=0,return_index=True)
    mat=columns[:,idx].astype(float)
    # A nonnegative weight per requirement. Each site covers at most one unit
    # of weight. At most tail optional requirements may be omitted.
    weight=np.ones(len(columns)+1)
    weight[-1]=-tail
    rows=np.zeros((len(idx)+len(easy),len(weight)))
    rows[:len(idx),:-1]=mat.T
    for j in range(len(easy)):
        rows[len(idx)+j,len(hard)+j]=1
        rows[len(idx)+j,-1]=-1
    r=linprog(-weight,A_ub=rows,b_ub=np.r_[np.ones(len(idx)),np.zeros(len(easy))],
              bounds=(0,1),method='highs')
    if not r.success:return 0
    w=np.clip(r.x[:-1],0,1)
    w/=max(1.,float((w@mat).max()))
    optional=sorted(w[len(hard):],reverse=True)
    return max(0,math.ceil(w.sum()-sum(optional[:tail])-1e-6))


def allocation(fixed,costs,sites,budget,limits,p90,worst,spacing=1.2):
    """Minimum exit cover over discrete sites. Protect each pin and bound tail counts.
    Compress equivalent columns and add spacing cuts lazily to keep the problem small.
    """
    fixed,costs,sites,limits=map(np.asarray,(fixed,costs,sites,limits))
    n,m=costs.shape
    if not n or not m or fixed.shape!=(n,) or limits.shape!=(n,) or sites.shape!=(m,2) or not isinstance(budget,(int,np.integer)) or budget<0:
        raise ValueError('invalid coverage problem')
    if not np.isfinite([p90,worst,spacing]).all() or not (0<p90<=worst and spacing>=0) or np.isnan(costs).any() or np.isnan(fixed).any() or (costs<0).any() or (fixed<0).any() or not np.isfinite(limits).all() or (limits<0).any() or not np.isfinite(sites).all():
        raise ValueError('invalid distances')
    # Ensure at least ceil(0.9*(n-1))+1 observations are within the limit.
    tail,caps,hard,easy=cover_rows(fixed,costs,limits,p90,worst)
    need,soft=range(len(hard)),range(len(easy))
    if not hard.any(axis=1).all():return None
    if not len(need) and len(soft)<=tail:return []
    columns=np.vstack((hard,easy))
    active=np.flatnonzero(columns.any(axis=0))
    if not len(active):return None
    # Lower assignment costs break equal-coverage ties; count always dominates.
    preference=np.maximum(0,1-costs/worst).sum(axis=0)/n
    order=active[np.argsort(-preference[active],kind='stable')]
    _,first=np.unique(np.packbits(columns[:,order],axis=0).T,axis=0,return_index=True)
    selected=order[np.sort(first)]
    for candidates in (selected,order):
        size=len(candidates)
        variables=size+len(soft)
        rows,cols=np.nonzero(columns[:,candidates])
        mat=csr_matrix((np.ones(len(rows)),(rows,cols)),shape=(len(columns),variables)).tolil()
        for j in range(len(soft)):mat[len(need)+j,size+j]=1
        rules=[LinearConstraint(mat.tocsr(),1,np.inf),
               LinearConstraint(csr_matrix(np.r_[np.ones(size),np.zeros(len(soft))]),0,budget),
               LinearConstraint(csr_matrix(np.r_[np.zeros(size),np.ones(len(soft))]),0,tail)]
        objective=np.r_[1-preference[candidates]/(2*(budget+1)),np.full(len(soft),.2/(n+1))]
        for _ in range(12):
            result=milp(objective,integrality=1,bounds=Bounds(0,1),constraints=rules,
                        options={'time_limit':5.0})
            if result.x is None:break
            pick=np.flatnonzero(result.x[:size]>.5)
            chosen=candidates[pick]
            close=cKDTree(sites[chosen]).query_pairs(max(0.,spacing-1e-7))
            if not close:
                best=np.minimum(fixed,costs[:,chosen].min(axis=1)) if len(chosen) else fixed
                if len(chosen)>budget or (best>caps+1e-7).any() or np.percentile(best,90)>p90+1e-7:
                    raise ValueError('invalid cover')
                return chosen.tolist()
            for i,j in sorted(close):
                cut=csr_matrix(([1,1],([0,0],[pick[i],pick[j]])),shape=(1,variables))
                rules.append(LinearConstraint(cut,0,1))
        if len(order)==len(selected):break
    return None


def main():
    """Offline cover solver for portable site matrices. Null means unreachable."""
    import argparse,json
    from pathlib import Path
    parser=argparse.ArgumentParser(description=__doc__,epilog=main.__doc__)
    parser.add_argument('problem',type=Path,help='JSON with fixed, costs, sites, budget, limits, p90, worst and optional spacing')
    args=parser.parse_args()
    data=json.loads(args.problem.read_text(encoding='utf8'))
    def row(values):
        return [np.inf if v is None else v for v in values]
    data['fixed']=row(data['fixed'])
    data['costs']=[row(r) for r in data['costs']]
    pick=allocation(**data)
    print(json.dumps(dict(indices=pick,feasible=pick is not None)))
    return int(pick is None)


if __name__=='__main__':
    raise SystemExit(main())
