"""Detect detached B10 branches before native save. No planes, endpoint arcs only."""
from place import *
import shapely as sh
from lq14_board import documents,table
def inspect(p):
    d=documents(p.read_text(encoding='utf8'))[-1][1]
    assert pinmap(d)==nets
    for uid,part in table(d,'COMPONENT'):
        P[refs[uid]]=((part['x']-ox)*mm,(part['y']-oy)*mm,part['angle'])
    shapes=defaultdict(list)
    for ref,n,x,y,w,h,t,k in pads():
        if n:
            shapes[n].append((0 if t else 1,sh.box(x-w/2,y-h/2,x+w/2,y+h/2),0,ref))
    for _,b in table(d,'VIA'):
        shapes[b['netName']].append((0,sh.Point((b['centerX']-ox)*mm,(b['centerY']-oy)*mm),b['viaDiameter']*.0127,None))
    for kind in ('LINE','ARC'):
        for _,b in table(d,kind):
            a,c=[((b[k+'X']-ox)*mm,(b[k+'Y']-oy)*mm)for k in ('start','end')]
            g=sh.LineString([a,c]) if kind=='LINE' else sh.MultiPoint([a,c])
            shapes[b['netName']].append((b['layerId'],g,b['width']*.0127,None))
    missing={}
    for n,objects in shapes.items():
        par=list(range(len(objects)))
        def find(a):
            while par[a]!=a:a=par[a]
            return a
        tree=sh.STRtree([q[1] for q in objects])
        for i,(l,g,r,_) in enumerate(objects):
            for j in tree.query(g,predicate='dwithin',distance=r+.5):
                k,h,s,_=objects[j]
                if j<i and (not k or not l or k==l) and g.distance(h)<=r+s+.00005:
                    par[find(i)]=find(j)
        components=defaultdict(list)
        for i,(_,_,_,ref) in enumerate(objects):
            if ref:components[find(i)].append(ref)
        if len(components)>1:missing[n]=list(components.values())
    return missing

if __name__=='__main__':
    for name in sys.argv[1:]:
        print(name,str(inspect(root/name/'pcb/PCB.epcb2'))[:280])

