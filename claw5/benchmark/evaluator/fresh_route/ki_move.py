"""Propose an unlocked single-stitch exchange on a copy using actual two-sided artwork."""
from replay import artwork,load,save,sh,check,distances,matrix,np,Path,argparse
from pcb_plane import sites


def suggest(folder):
    data=load(folder/'control.json')
    pins=data['smd']
    nodes=list(dict.fromkeys(map(tuple,data['vias']+data['plated'])))
    def observed(face):
        g=artwork(folder/('board-'+face+'_Cu.gbr'))
        return sh.union_all([a for a in sh.get_parts(g) if any(a.covers(sh.Point(p)) for p in nodes)])
    top,bottom=observed('F'),observed('B')
    main=max(sh.get_parts(bottom),key=lambda g:g.area)
    bounds=top.union(bottom).envelope.buffer(1).bounds
    exclusion=sh.union_all([sh.box(x-w/2,y-h/2,x+w/2,y+h/2) for x,y,w,h in data['obstacles']]).buffer(.7)
    attached=sh.union_all([sh.LineString([(x,y),(a,b)]).buffer(w/2) for x,y,a,b,w in data['tracks']])
    loose=[p for p in map(tuple,data['unlocked']) if main.covers(sh.Point(p)) and
           (attached.is_empty or attached.distance(sh.Point(p))>.75)]
    check(loose,'no unlocked independent main-plane stitch')
    anchored=[q for q in nodes if q not in loose]
    options=sites(top,bottom,exclusion,bounds,.2,.55)
    check(len(options),'no free interior sites')
    pts=np.vstack([loose,options])
    report=distances(top,bottom,pins,nodes,bounds,.05)
    old=np.array([report['pins'][key]['mm'] for key in pins])
    fixed,cost=matrix(top,bottom,bounds,list(pins.values()),anchored,pts,old)
    check(np.allclose(old,np.minimum(fixed,cost[:,:len(loose)].min(axis=1)),rtol=0,atol=.0001),'baseline mismatch')
    best=0.
    answer=None
    for i,p in enumerate(loose):
        keep=[j for j in range(len(loose)) if j!=i]
        remaining=np.minimum(fixed,cost[:,keep].min(axis=1)) if keep else fixed
        tests=np.minimum(remaining[:,None],cost[:,len(loose):])
        valid=(tests<=old[:,None]).all(axis=0)
        scores=(old[:,None]**2-tests**2).sum(axis=0)
        scores[~valid]=-np.inf
        winner=np.argmax(scores)
        if scores[winner]>best:
            best=scores[winner]
            answer=dict(old=p,new=options[winner].tolist(),before=report['p90'],
                        expected={k:float(v) for k,v in zip(pins,tests[:,winner])})
    check(answer,'no non-regressing relocation')
    return answer


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('folders',nargs='+',type=Path)
    a=p.parse_args()
    for f in a.folders:
        try:
            r=suggest(f)
            save(f/'move.json',r)
            print(f.name,r['old'],r['new'],flush=True)
        except ValueError as exc:
            print(f.name,'skip',exc,flush=True)
