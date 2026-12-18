"""Generate clearance-checked circular teardrops at trace ends and orthogonal T junctions (mm)."""
import argparse
from collections import Counter
from dataclasses import dataclass
from math import atan, degrees, dist, isfinite
import shapely as sh

if __package__:
    from .pcb_fillet import curve
else:
    from pcb_fillet import curve


@dataclass(frozen=True)
class Land:
    key: str
    net: str
    layer: int
    kind: str
    copper: object
    fixed: bool=False


def candidates(endpoint,other,width,land):
    """Use the actual cross-section, including rotated and off-centre pads."""
    length=dist(endpoint,other)
    if not isfinite(length) or not isfinite(width) or min(length,width)<=0:
        raise ValueError('invalid trace')
    if not land.covers(sh.Point(endpoint)):return
    vx,vy=((b-a)/length for a,b in zip(endpoint,other))
    radius=width/2
    def xy(s,t):
        return endpoint[0]+s*vx-t*vy,endpoint[1]+s*vy+t*vx
    section=sh.LineString([endpoint,other]).intersection(land)
    if section.geom_type!='LineString' or section.is_empty:return
    edge=section.length
    spare=length-edge-.25*width
    if spare<.6*width:return
    size=land.minimum_rotated_rectangle.exterior.coords
    diameter=min(dist(a,b) for a,b in zip(size,size[1:]))
    if diameter<=width*1.25:return
    for scale in (1.,.84,.68,.52):
        half=radius+(min(.46*diameter,width*1.65)-radius)*scale
        if half<1.15*radius:continue
        # Find the furthest chord fully inside the land. Never rely on a
        # centreline hit alone, which can leave a detached wing.
        limit=min(edge,diameter*.55)
        for i in range(1,21):
            base=edge-limit*i/20
            end1,end2=xy(base,half),xy(base,-half)
            if land.covers(sh.LineString([end1,end2])):break
        else:continue
        neck=edge+min(spare,scale*min(2.5*width,.85*diameter))
        span=neck-base
        sweep=degrees(2*atan((half-radius)/span))
        if not 8<=sweep<=75:continue
        a,b=xy(neck,-radius),xy(neck,radius)
        # Local +X points out of the pad. Right shoulder bends clockwise
        # when travelling from the neck towards the terminal.
        points=[a,b,end1,end2]
        g=sh.Polygon([a,*curve(b,end1,-sweep).coords,*curve(end2,a,-sweep).coords])
        if not g.is_valid or g.area<=0:continue
        yield points,-sweep,g,scale,neck


def junctions(tracks,eps=1e-5):
    """Find orthogonal T nodes, including unsplit trunks. No snapping or rewrites."""
    lines=[sh.LineString([a,b]) for _,_,_,a,b,_ in tracks]
    tree=sh.STRtree(lines)
    seen=set()
    for _,n,l,a,b,_ in tracks:
        for p in (a,b):
            key=n,l,tuple(p)
            if key in seen:continue
            seen.add(key)
            arms=[]
            for i in tree.query(sh.Point(p),predicate='dwithin',distance=eps):
                k,m,layer,x,y,w=tracks[i]
                if m!=n or layer!=l:continue
                for q in (x,y):
                    length=dist(p,q)
                    if length>eps:
                        arms.append((k,w,length,tuple((v-u)/length for u,v in zip(p,q))))
            if len(arms)!=3:continue
            def dot(x,y):return sum(i*j for i,j in zip(x[3],y[3]))
            for i,stem in enumerate(arms):
                left,right=arms[i-2],arms[i-1]
                if (abs(dot(stem,left))>1e-6 or abs(dot(stem,right))>1e-6 or
                    dot(left,right)>-.999999 or abs(left[1]-right[1])>eps):continue
                refs=[stem[0],*sorted({left[0],right[0]})]
                yield n,l,p,refs,stem,left,right
                break


def tee_candidates(p,stem,left,right):
    """Two symmetric quarter circles tangent to the branch and both trunk edges."""
    _,w,length,(x,y)=stem
    edge=left[1]/2
    half=w/2
    if min(w,edge)<=0:raise ValueError('invalid junction width')
    room=min(length-edge,left[2]-half,right[2]-half)
    def xy(s,t):return p[0]+s*x-t*y,p[1]+s*y+t*x
    for scale in (1.,.84,.68,.52,.36):
        r=1.5*min(w,2*edge)*scale
        if r+.10*min(w,2*edge)>room:continue
        a,b=xy(edge+r,-half),xy(edge+r,half)
        c,d=xy(edge,half+r),xy(edge,-half-r)
        g=sh.Polygon([a,*curve(b,c,-90).coords,*curve(d,a,-90).coords])
        if g.is_valid and g.area>0:yield [a,b,c,d],g,scale


def plan(tracks,lands,obstacles,*,clearance,protected=(),locked=(),existing=(),keepouts=None):
    """Return independent copper additions. No editing of input tracks or lands.

    Tracks carry id/net/layer/a/b/width. Obstacles are net/layer/copper triples.
    Keepouts map a layer to (permitted_net, path_index, margin) pairs.
    """
    if not isfinite(clearance) or clearance<=0:raise ValueError('missing clearance')
    protected=set(protected)
    locked=set(locked)
    existing={frozenset(refs) for refs in existing}
    keepouts=keepouts or {}
    records=[]
    skipped=Counter()
    index=sh.STRtree([p.copper for p in lands])
    objects=[(p.net,p.layer,p.copper) for p in lands]+list(obstacles)
    start=len(objects)
    objects.extend((n,l,sh.LineString([a,b]).buffer(w/2)) for k,n,l,a,b,w in tracks)
    tree=sh.STRtree([o[2] for o in objects])
    used=[]
    for k,n,l,a,b,w in tracks:
        if not n or n in protected or k in locked:continue
        wire=sh.LineString([a,b]).buffer(w/2)
        reserved=0.
        for p,q in ((a,b),(b,a)):
            hit=[lands[j] for j in index.query(sh.Point(p),predicate='intersects')
                 if lands[j].net==n and lands[j].layer==l]
            if not hit:continue
            if len(hit)!=1 or hit[0].fixed:
                skipped['fixed_or_ambiguous']+=1
                continue
            land=hit[0]
            if frozenset((k,land.key)) in existing:
                skipped['existing']+=1
                continue
            reason='insufficient_space'
            for points,sweep,g,scale,neck in candidates(p,q,w,land.copper):
                if neck+reserved>dist(a,b)-.2*w:continue
                added=g.difference(land.copper).difference(wire)
                if added.area<.03*w*w:continue
                if any(net!=n and len(paths.query(added,predicate='dwithin',distance=margin))
                       for net,paths,margin in keepouts.get(l,())):
                    reason='return_path'
                    continue
                if any(objects[i][0]!=n and objects[i][1]==l for i in
                       tree.query(added,predicate='dwithin',distance=clearance+.002)):
                    reason='clearance'
                    continue
                if any(layer==l and added.distance(shape)<(clearance+.002 if net!=n else .001)
                       for net,layer,shape in used):
                    reason='neighbour'
                    continue
                records.append(dict(net=n,layer=l,kind=land.kind,refs=[k,land.key],
                    points=points,sweep=sweep,scale=scale,area_mm2=round(added.area,7)))
                reserved=neck
                used.append((n,l,added))
                break
            else:skipped[reason]+=1
    # Pad/via drops take precedence. Never displace an existing shoulder.
    wire_by_id={t[0]:objects[start+i][2] for i,t in enumerate(tracks)}
    for n,l,p,refs,stem,left,right in junctions(tracks):
        reason='tee_short'
        if not n or n in protected or locked.intersection(refs):
            skipped['tee_protected']+=1
            continue
        if frozenset(refs) in existing:
            skipped['tee_existing']+=1
            continue
        on_land=any(lands[i].layer==l for i in index.query(sh.Point(p),predicate='intersects'))
        metal=sh.union_all([wire_by_id[k] for k in refs])
        for points,g,scale in tee_candidates(p,stem,left,right):
            if on_land or any(lands[i].layer==l for i in index.query(g,predicate='intersects')):
                reason='tee_land'
                continue
            added=g.difference(metal)
            if added.area<.03*min(stem[1],left[1])**2:continue
            if any(net!=n and len(paths.query(added,predicate='dwithin',distance=margin))
                   for net,paths,margin in keepouts.get(l,())):
                reason='tee_return_path'
                continue
            if any(objects[i][0]!=n and objects[i][1]==l for i in
                   tree.query(added,predicate='dwithin',distance=clearance+.002)):
                reason='tee_clearance'
                continue
            if any(layer==l and g.distance(shape)<(clearance+.002 if net!=n else .001)
                   for net,layer,shape in used):
                reason='tee_neighbour'
                continue
            # Do not swallow another same-net tap or touch a nearby arc.
            if any(objects[i][0]==n and objects[i][1]==l and
                   (i<start or tracks[i-start][0] not in refs)
                   for i in tree.query(g,predicate='intersects')):
                reason='tee_branch'
                continue
            records.append(dict(net=n,layer=l,kind='tee',refs=refs,at=p,
                                points=points,sweep=-90,scale=scale,area_mm2=round(added.area,7)))
            used.append((n,l,g))
            break
        else:skipped[reason]+=1
    return dict(drops=records,skipped=dict(skipped),counts=dict(Counter(r['kind'] for r in records)))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('width',type=float,help='trace width in mm')
    parser.add_argument('diameter',type=float,help='via land diameter in mm')
    args=parser.parse_args()
    for pts,sweep,_,scale,_ in candidates((0,0),(args.diameter*3,0),args.width,sh.Point(0,0).buffer(args.diameter/2)):
        print(scale,pts,sweep)

