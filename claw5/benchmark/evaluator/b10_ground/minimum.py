"""Diagnostic only. Retain only single segments landing on different islands."""
from experiment import build, check, HOME, PCB, read
from ground_cam import features, topology
import sys
import shapely as sh


def minimum(dest):
    info,plane,_ = topology(dest/'Vstrip')
    check(info['opens']=={'GND':2} and not info['shorts'] and not info['missing'],'unexpected topology')
    _,tracks = features(read(dest/'V0/project'/PCB))
    ids,keep = [],[]
    for k,n,l,a,b,w in tracks:
        if n=='GND':
            ids.append(k)
            g,h = plane[l-1]
            if any(g.covers(sh.Point(p)) and h.covers(sh.Point(q)) for p,q in ((a,b),(b,a))):
                if all(any(sh.Point(pos).distance(sh.Point(x,y))<.05 for group in info['groups'] for _,x,y in group['terms']) for pos in (a,b)):
                    keep.append(k)
    check(len(keep)==1,'no unique short bridge')
    build(dest,'Vmin',remove=set(ids)-set(keep))


if __name__=='__main__':
    minimum(HOME/sys.argv[1])
