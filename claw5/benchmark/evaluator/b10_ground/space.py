"""Connected regions of legal trace centre positions, approximating round offsets."""
import shapely as sh
from ground_cam import topology,layers,pads,features
from experiment import HOME,PCB,read
import sys


def regions(folder,margin=.294):
    info,plane,other = topology(folder)
    rows = read(folder/'project'/PCB)
    vias,_ = features(rows)
    ink,mask = layers(folder,['GTO','GTS'])
    holes = [sh.box(x-w/2,y-h/2,x+w/2,y+h/2) for r,p,n,x,y,w,h,t,*_ in pads(rows) if t]
    via_obs = [sh.Point(x,y).buffer(.3175) for _,_,x,y in vias]
    board = sh.box(.8,.8,99.2,59.2)
    free = [list(sh.get_parts(board.difference(sh.union_all(o+holes).buffer(margin,quad_segs=24)))) for o in other]
    via = board.difference(sh.union_all(other[0]+other[1]+via_obs+holes).buffer(.524,quad_segs=24))
    via = via.difference(mask.buffer(.33))
    clean = via.difference(ink.buffer(.294))
    cells = []
    for l in range(2):
        layer = []
        for g in free[l]:
            if g.area<.001:
                continue
            ids = [i for i,p in enumerate(plane[l]) if p.intersects(g)]
            layer.append((g,ids))
        cells.append(sorted(layer,key=lambda c:-c[0].area))
    return info,plane,cells,via,clean


if __name__=='__main__':
    info,plane,cells,via,clean = regions(HOME/sys.argv[1]/'C0',float(sys.argv[2]))
    for l in (0,1):
        for i,(g,ids) in enumerate(cells[l]):
            if not set(ids)-{0}:
                continue
            print(l,i,ids,round(g.area,4),[round(v,3) for v in g.bounds])
            for j,(p,tgt) in enumerate(cells[1-l]):
                if not g.intersects(p):
                    continue
                a = g.intersection(p).intersection(via)
                if not a.is_empty:
                    print('  =>',j,tgt,round(a.area,4),round(a.intersection(clean).area,4),[round(v,2) for v in p.bounds])
