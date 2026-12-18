"""Read-only verification on independent KiCad front SMD probes, back-plane returns."""
import argparse,json,math,sys
from pathlib import Path
import numpy as np
from validate import HERE,sha,save,load,sh,check
from ground_cam import artwork
from pcb_plane import distances
from pcb_ground_plan import matrix


def replay(f,step):
    data=load(f/'ports.json')
    paths=[f/('board-'+side+'_Cu.gbr') for side in 'FB']
    top,bottom=map(artwork,paths)
    pins=data['smd']
    nodes=list(dict.fromkeys(map(tuple,data['vias']+data['plated'])))
    def known(g):
        return [p for p in sh.get_parts(g) if any(p.covers(sh.Point(q)) for q in nodes)]
    b=sh.union_all(known(bottom))
    t=sh.union_all(known(top))
    main=max(sh.get_parts(b),key=lambda p:p.area)
    bounds=t.union(b).envelope.buffer(1).bounds
    check(all(t.covers(sh.Point(p)) for p in pins.values()),'unresolved front pad')
    check(all(abs(u-v)>1e-8 for u,v in zip(bounds[:2],bounds[2:])),'invalid bounds')
    check((bounds[2]-bounds[0])*(bounds[3]-bounds[1])/(step*step)<12000000,'raster size')
    direct=[p for p in nodes if main.covers(sh.Point(p))]
    indirect=[p for p in nodes if p not in direct]
    actual=distances(t,b,pins,nodes,bounds,step)
    expected=np.array([actual['pins'][k]['mm'] for k in pins])
    # Search from pins toward all direct exits, independently of reverse multi-source search.
    _,cost=matrix(t,b,bounds,list(pins.values()),indirect,direct,[float(max(expected)+1)]*len(pins),step=step)
    forecast=cost.min(axis=1)
    line=np.array([min(math.dist(x,q) for q in direct) for x in pins.values()])
    check(np.isfinite(forecast).all() and np.allclose(expected,forecast,rtol=0,atol=.0001),'distance mismatch')
    return dict(name=f.name,step=step,pins=len(pins),direct=len(direct),intermediate=len(indirect),
        main_mm2=main.area,p90=actual['p90'],worst=actual['worst'],max_error=float(abs(forecast-expected).max()),
        straight_error=float(abs(line-expected).max()),source={p.name:sha(p) for p in paths+[f/'board.kicad_pcb',f/'ports.json']},
        comparison={k:dict(measured=a,predicted=b,straight=c) for k,a,b,c in zip(pins,expected,forecast,line)})


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('folders',nargs='+',type=Path)
    p.add_argument('--step',type=float,default=.05)
    a=p.parse_args()
    failures=[]
    for folder in a.folders:
        try:
            r=replay(folder,a.step)
            save(folder/('replay-'+str(a.step)+'.json'),r)
            print(folder.name,r['pins'],r['max_error'],r['straight_error'],flush=True)
        except Exception as exc:
            print(folder.name,type(exc).__name__,str(exc)[:200],flush=True)
            failures.append(folder.name)
    if failures:sys.exit(1)
