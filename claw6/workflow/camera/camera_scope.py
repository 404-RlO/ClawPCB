"""B10 experiment. Restrict differences from the accepted parent to 12 camera nets."""
from collections import Counter, defaultdict
from planes import PCB, check, features, read, sha
from ground_cam import table, arc_features

PARENT='8d79a1ff75ad1d078f7d532cff428c782a6cf5e9778a0a0d0280051743337292'
BUS=['C_CLK','C_PCLK','C_HSYNC','C_VSYNC']+['D_DATA'+str(k) for k in range(8)]

def split(rows):
    vias,tracks=features(rows)
    check(not list(arc_features(rows)), 'arcs unsupported by this centreline audit')
    buckets=defaultdict(Counter)
    for _,n,x,y in vias:
        buckets[n][('via',x,y)]+=1
    for _,n,l,a,b,w in tracks:
        buckets[n][('line',l,a,b,w)]+=1
    holes=Counter((v['netName'],v['holeDiameter'],v['viaDiameter'],v['viaType'])
                  for _,v in table(rows,'VIA'))
    widths={(n,w) for _,n,_,_,_,w in tracks}
    return buckets,holes,widths

def camera_changes(claw,rows):
    parent=claw/'runs/gnd01/attempts/bridge01/review/board'/PCB
    check(sha(parent)==PARENT,'wrong parent PCB')
    original,oldholes,oldwidths=split(read(parent))
    current,holes,widths=split(rows)
    check(oldholes==holes,'via count or size changed by net')
    check(oldwidths==widths,'trace widths changed')
    changed=sorted(n for n in set(original)|set(current) if current[n]!=original[n])
    check(set(changed)<=set(BUS),'out-of-scope changes '+str(changed))
    return changed

