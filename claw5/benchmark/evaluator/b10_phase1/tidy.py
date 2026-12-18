from place import *
import shapely as s
from itertools import groupby,pairwise
sys.path.insert(0,str(repo/'scripts'))
from pcb_route_smooth import simplify

def smooth(lines, vias, width, policy):
    # Keep all previous obstacles throughout substitutions. Do not touch pre-routes or branches.
    blocks=[]
    endpoints=Counter()
    for n,l,a,b in lines:
        blocks.append((n,l,s.LineString([a,b]),width[n]*.0127))
        endpoints[n,l,a]+=1
        endpoints[n,l,b]+=1
    for n,x,y in vias:blocks.append((n,0,s.Point(x,y),.3175))
    for _,n,x,y,w,h,t,k in pads():
        blocks.append((n,0 if t else 1,s.box(x-w/2,y-h/2,x+w/2,y+h/2),0))
    # Exclude both final USB arcs when simplification shortcuts the 45 degree pre-route.
    import math
    for name, radius in [('USB_DP1',3.22), ('USB_DN1',3.72)]:
        curve=s.LineString([(38.53+radius*math.sin(t*math.pi/360),
                             41.53+radius*math.cos(t*math.pi/360)) for t in range(181)])
        blocks.append((name,1,curve,width[name]*.0127))
    tree=s.STRtree([q[2] for q in blocks])
    added=[]
    result=[]
    allowed=s.box(.65,.65,99.35,59.35).buffer(-2.5).buffer(2.5)
    for (n,l),group in groupby(lines,lambda v:v[:2]):
        def safe(path):
            wire=s.LineString(path)
            if not allowed.covers(wire):return False
            for j in tree.query(wire,predicate='dwithin',distance=1.1):
                m,k,g,r=blocks[j]
                if n!=m and k in (0,l) and g.distance(wire)<r+width[n]*.0127+.205:return False
            return not any(k==l and n!=m and g.distance(wire)<r+width[n]*.0127+.205 for m,k,g,r in added)
        def flush(path):
            if len(path)<2:return
            mode = policy
            if mode == 'D' and n not in {'USART_TXD','USART_RXD','IO_CTRL1','IO_CTRL2','IO_CTRL3','IO_CTRL4','M_RST#','S_RESET#','LCD_RST','C_RST','C_PWDN','M_ALERT'}:
                mode = 'C'
            q=simplify(path,safe,policy=mode,layer=l) if (len(path)>2 or mode=='D') and len(set(path))==len(path) else path
            if q!=path:added.append((n,l,s.LineString(q),width[n]*.0127))
            result.extend((n,l,a,b) for a,b in pairwise(q))
        seq=list(group)
        if n.startswith(('USB_D','OC')) or sum(net==n for ref,net,*_ in pads())!=2:
            result.extend(seq)
            continue
        path=[]
        for _,_,a,b in seq:
            if not path or path[-1]!=a or endpoints[n,l,a]!=2:
                flush(path)
                path=[a]
            path.append(b)
        flush(path)
    print('segments',len(lines),'->',len(result))
    return result
