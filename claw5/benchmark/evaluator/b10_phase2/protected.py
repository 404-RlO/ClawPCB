"""Post-process B10 free runs without changing the placement or netlist."""
from place import *
from itertools import pairwise, groupby
import shapely as sh
from pcb_stairs import straighten


def polish(lines,vias,width,mode):
    pads_list=list(pads())
    terminal_count=Counter(p[1] for p in pads_list)
    blocks=[]
    degree=Counter()
    for n,l,a,b in lines:
        blocks.append((n,l,sh.LineString([a,b]),width[n]*.0127))
        degree[n,l,a]+=1
        degree[n,l,b]+=1
    for n,x,y in vias:
        blocks.append((n,0,sh.Point(x,y),.3175))
    for _,n,x,y,w,h,t,k in pads_list:
        blocks.append((n,0 if t else 1,sh.box(x-w/2,y-h/2,x+w/2,y+h/2),0))
    for n,r in [('USB_DP1',3.22), ('USB_DN1',3.72)]:
        arc=sh.LineString([(38.53+r*math.sin(t*math.pi/360),
                            41.53+r*math.cos(t*math.pi/360))for t in range(181)])
        blocks.append((n,1,arc,width[n]*.0127))
    tree=sh.STRtree([q[2] for q in blocks])
    allowed=sh.box(.65,.65,99.35,59.35).buffer(-2.5).buffer(2.5)
    added=[]
    result=[]
    holes=Counter(vias)
    changes=Counter()
    for n,seq in groupby(lines,lambda row:row[0]):
        original=list(seq)
        if n.startswith(('USB_D','OC')):
            result.extend(original)
            continue
        rad=width[n]*.0127
        def safe(path):
            wire=sh.LineString(path)
            if not wire.is_simple or not allowed.covers(wire):
                return False
            for idx in tree.query(wire,predicate='dwithin',distance=1.1):
                m,k,g,r=blocks[idx]
                if n!=m and k in (0,l) and g.distance(wire)<r+rad+.205:
                    return False
            return all(k!=l or m==n or g.distance(wire)>=r+rad+.205 for m,k,g,r in added)
        runs=[]
        # Preserve tree junctions, including branches landing inside a segment.
        for _,l,a,b in original:
            frozen=False
            if terminal_count[n]>2:
                g=sh.LineString([a,b])
                for j in tree.query(g,predicate='dwithin',distance=.00005):
                    m,k,geo,_=blocks[j]
                    if n!=m or k not in (0,l):
                        continue
                    if j>=len(lines):
                        if min(geo.distance(sh.Point(a)),geo.distance(sh.Point(b)))>.00005:
                            frozen=True
                        if geo.distance(sh.Point(a))<=.00005:degree[n,l,a]=100
                        if geo.distance(sh.Point(b))<=.00005:degree[n,l,b]=100
                    elif not g.equals(geo) and not any(p in (a,b) for p in geo.coords):
                        frozen=True
            if frozen:
                degree[n,l,a]=degree[n,l,b]=100
            if (runs and runs[-1][0]==l and runs[-1][1][-1]==a and degree[n,l,a]==2
                and not holes[n,*a] and not frozen):
                runs[-1][1].append(b)
            else:
                runs.append((l,[a,b]))
        for l,p in runs:
            q=straighten(p,safe,degree[n,l,p[0]]>1,degree[n,l,p[-1]]>1) if mode in 'JK' else p
            if p!=q:
                added.append((n,l,sh.LineString(q),rad))
                changes['chains']+=1
            result.extend((n,l,a,b) for a,b in pairwise(q))
    print('polish',dict(changes),flush=True)
    return result,[v for v in vias if holes[v]]

