"""Exchange movable stitches under an explicit hole budget. Geometry in mm."""
import numpy as np
import shapely as sh
from access import search


from pcb_plane import sites, ranges, exchange

def propose(folder):
    from access import terminals
    from experiment import load,read,PCB,HOME
    from ground_cam import layers,topology,pads,features
    _,plane,other=topology(folder)
    rows=read(folder/'project'/PCB)
    old=load(folder/'changes.json')['vias']
    fixed=features(read(HOME/'ground01/V1/project'/PCB))[0]
    ink,mask=layers(folder,['GTO','GTS'])
    holes=[sh.box(x-w/2,y-h/2,x+w/2,y+h/2) for r,p,n,x,y,w,h,t,*_ in pads(rows) if t]
    obs=[sh.Point(x,y).buffer(.3175) for k,n,x,y in fixed]
    bottom=plane[1][0]
    top=plane[0][0]
    exclusion=sh.union_all([sh.union_all(holes+obs+other[0]+other[1]).buffer(.555),ink.buffer(.343),mask.buffer(.373)])
    bounds=(0,0,100,60)
    pool=sites(top,bottom,exclusion,bounds,.10,.12)
    pool=pool[(pool[:,0]>=1)&(pool[:,0]<=99)&(pool[:,1]>=1)&(pool[:,1]<=59)]
    points=np.vstack([old,pool])
    pins,through=terminals(rows=rows)
    anchors=[(x,y)for k,n,x,y in fixed if n=='GND']+through
    costs=ranges(top,bounds,list(pins.values()),anchors,points)
    chosen,before,after=exchange(points,costs,len(old),1.2)
    return dict(vias=points[chosen].tolist(),candidates=len(pool),
                gains={k:[a,b]for k,a,b in zip(pins,before,after) if b!=a})


if __name__=='__main__':
    import sys
    from experiment import HOME,save
    dest=HOME/sys.argv[1]
    dest.mkdir(exist_ok=True)
    info=propose(HOME/'ground03/V6')
    print(info)
    save(dest/'allocation.json',info)
