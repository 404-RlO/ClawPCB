"""B10 local pad access and via reservation on a frozen V1 routing scaffold."""
import sys
import numpy as np
import shapely as sh
from access import search,terminals
from ground_cam import layers,features,topology,pads
from experiment import HOME,PCB,read,load,save,check,build,table


def masks(f,step=.05):
    info,plane,other=topology(f)
    check(info['ground_components']==1,'ground split')
    ink,mask=layers(f,['GTO','GTS'])
    via,tracks=features(read(f/'project'/PCB))
    x,y=np.arange(35,60,step)[None,:],np.arange(8,36,step)[:,None]
    def raster(g):
        sh.prepare(g)
        return sh.intersects_xy(g,x,y)
    top,bottom=[a[0] for a in plane]
    main=max(sh.get_parts(bottom.buffer(-.10)),key=lambda p:p.area)
    ok = ~raster(mask.buffer(.36)) & ~raster(ink.buffer(.31)) & ~raster(sh.union_all([sh.Point(u,v) for k,n,u,v in via]).buffer(.86))
    a,b=[~raster(sh.union_all(g).buffer(.535)) for g in other]
    return x,y,ok,a,b,raster(top.buffer(-.04)),raster(bottom.buffer(-.04)),raster(main)


if __name__=='__main__':
    f=HOME/'ground01/V1'
    x,y,ok,a,b,t,bot,m=masks(f)
    pins,_=terminals(rows=read(f/'project'/PCB))
    for pin in ('U17.12','U17.18','C32.2','C28.2','C16.1','C34.1','C55.1'):
        u,v=pins[pin]
        print(pin,end=' ')
        for p in [ok&a&b&m,ok&a&b&bot,ok&a&b,ok&a&m,ok&b&m,ok]:
            d,field=search(t,p,(round((u-35)*20),round((v-8)*20)),.05)
            if not np.isfinite(d):
                print('-',end=' ')
                continue
            i,j=np.nonzero(p&(field==d))
            print('%.2f@%.2f,%.2f'%(d,x[0,j[0]],y[i[0],0]),end=' ')
        print()
