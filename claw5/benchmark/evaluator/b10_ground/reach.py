"""Diagnostic flood fill. Routing feasibility with fixed non-ground copper."""
import numpy as np
from scipy.ndimage import label
import shapely as sh
from ground_cam import topology, layers, features, pads
from experiment import read, HOME, PCB
import sys


def grid(folder,step=.05,margin=.295):
    info,plane,other = topology(folder)
    rows = read(folder/'project'/PCB)
    vias,_ = features(rows)
    ink,mask = layers(folder,['GTO','GTS'])
    holes = [sh.box(x-w/2,y-h/2,x+w/2,y+h/2) for r,p,n,x,y,w,h,t,*_ in pads(rows) if t]
    via_obs = [sh.Point(x,y).buffer(.3175) for _,_,x,y in vias]
    xx = np.arange(26.025,68.,step)
    yy = np.arange(1.,56.,step)
    x,y = np.meshgrid(xx,yy)
    def test(g):
        sh.prepare(g)
        return sh.intersects_xy(g,x,y)
    allowed = [~test(sh.union_all(o+holes).buffer(margin)) for o in other]
    via = ~test(sh.union_all(other[0]+other[1]+via_obs+holes).buffer(.523))
    clean = via & ~test(sh.union_all([ink.buffer(.297),mask.buffer(.34)]))
    components = [label(a,np.ones((3,3)))[0] for a in allowed]
    for i,g in enumerate(info['groups']):
        if not i:
            continue
        print(i,g['terms'][0][0],end=' ')
        for l in range(2):
            filled = test(plane[l][i])
            ids = set(components[l][filled])- {0}
            if not ids:
                continue
            region = np.isin(components[l],list(ids))
            targets = [j for j,ob in enumerate(plane[l]) if j!=i and (sh.intersects_xy(ob,x[region],y[region])).any()]
            print(l,region.sum(),targets,'via',via[region].sum(),clean[region].sum(),end=' ')
        print()
    return allowed,clean,xx,yy,plane


if __name__=='__main__':
    grid(HOME/sys.argv[1]/'C0')
