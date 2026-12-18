"""Estimate the cost of trading away one of the V4 vias under both USB assumptions."""
import numpy as np
import shapely as sh
from access import search,terminals
from experiment import HOME,PCB,load,read
from ground_cam import topology,features


def leave_one(folder):
    _,plane,_=topology(folder)
    top=plane[0][0].buffer(-.04)
    sh.prepare(top)
    space=sh.contains_xy(top,np.arange(2000)[None,:]*.05,np.arange(1200)[:,None]*.05)
    rows=read(folder/'project'/PCB)
    vs=[(x,y) for _,n,x,y in features(rows)[0] if n=='GND']
    choices=load(folder/'changes.json')['vias']
    costs=[]
    for include in [False,True]:
        pins,thru=terminals(include, rows=rows)
        exits=np.zeros_like(space)
        points=lambda p:(round(p[1]*20),round(p[0]*20))
        for pos in vs+thru:
            exits[points(pos)] = True
        delta=[{} for _ in choices]
        for pin,pos in pins.items():
            start=points(pos)[::-1]
            d,field=search(space,exits,start,.05)
            for j,pt in enumerate(choices):
                if abs(field[points(pt)]-d)<1e-6:
                    exits[points(pt)]=False
                    new,_=search(space,exits,start,.05)
                    exits[points(pt)]=True
                    if new>d+.0001:
                        delta[j][pin]=round(new-d,4)
        costs.append(delta)
    return list(zip(choices,*costs))


if __name__=='__main__':
    for row in leave_one(HOME/'ground02/V4'):
        print(row)
