"""B10 adapter for local branch simplification."""
import sys
import shapely as sh
from stage import HOME, PCB, MM, parent, allowed, read, table, prepare, run_checked
from ground_cam import features,pads
from pcb_branch import optimize


def inputs(rows):
    via,tracks=features(rows)
    objects=[]
    for ref,pin,n,x,y,w,h,t,kind,dw,dh in pads(rows):
        if kind=='RECT':
            g=sh.box(x-w/2,y-h/2,x+w/2,y+h/2)
        else:
            r=min(w,h)/2
            g=sh.LineString([(x-w/2+r,y-h/2+r),(x+w/2-r,y+h/2-r)]).buffer(r,quad_segs=24)
        for l in range(1,2+t):
            objects.append((n,l,'pad' if n else 'hole',g))
    sizes={k:v['viaDiameter']*MM/2 for k,v in table(rows,'VIA')}
    for k,n,x,y in via:
        for l in (1,2):
            objects.append((n,l,'via',sh.Point(x,y).buffer(sizes[k],quad_segs=24)))
    # Conservative enclosure. Never change an arc-bearing net.
    canvas=table(rows,'CANVAS')[0][1]
    def pt(b,key):
        return tuple((b[key+d]-canvas['origin'+d])*MM for d in 'XY')
    for _,b in table(rows,'ARC'):
        a,z=pt(b,'start'),pt(b,'end')
        chord=sh.LineString([a,z])
        objects.append((b['netName'],b['layerId'],'arc',chord.buffer(chord.length+b['width']*MM/2)))
    edge=sh.box(3,3,97,57).buffer(3).boundary
    objects.extend([('',l,'edge',edge) for l in (1,2)])
    return tracks,objects


def proposals(folder,stage,limit=3.):
    rows=read(folder/'project'/PCB)
    tracks,objects=inputs(rows)
    blocked={b['netName'] for k,b in table(rows,'LINE') if b['locked']}
    blocked.update(b['netName'] for _,b in table(rows,'ARC'))
    nets={n for k,n,l,a,b,w in tracks if allowed(n,stage)}-blocked
    # Preserve the signal pass's original candidate family for deterministic replay.
    changes=optimize(tracks,objects,nets,taps=stage!="signal",diagonal_limit=limit,
                     slide=stage!="signal")
    for item in changes:
        item['width']=round(item.pop('width_mm')/MM,4)
    return changes


if __name__=='__main__':
    dest=HOME/sys.argv[1]
    prev,tag,stage=sys.argv[2:5]
    changes=proposals(parent(dest,prev),stage,float(sys.argv[5]) if len(sys.argv)>5 else 3.)
    for c in changes:
        print(c['net'],c['old'],c['new'])
    if tag!='preview':
        folder,rows=prepare(dest,tag,prev,stage,changes)
        run_checked(folder,rows)
