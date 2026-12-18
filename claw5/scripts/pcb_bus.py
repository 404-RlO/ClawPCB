"""Pair adjacent cathodes and plan regular 45-degree buses. Board-local coordinates in mil."""
import argparse
import json
import math
from pathlib import Path

from shapely.geometry import LineString, Point
from shapely import STRtree


def paired_field(cols=16, rows=8, pitch=90, origin=(300,100), pad=14.8,
                 pad_width=13.8, diameter=24, clearance=7, row_width=14):
    """Mirrored LED pairs share a single via between their cathodes."""
    if type(cols) is not int or type(rows) is not int or not 2<=cols<=16 or cols%2 or not 1<=rows<=8:
        raise ValueError('Expected even column count and 1 to 8 rows')
    if not all(math.isfinite(n) and n>0 for n in (pitch,pad,pad_width,diameter,clearance,row_width)):
        raise ValueError('Invalid dimensions')
    if (pitch/2-pad-(diameter+pad_width)/2<clearance or
            2*pad-pad_width<clearance or pitch<diameter+clearance or row_width>diameter):
        raise ValueError('No space for shared cathode via')
    sites,lines,holes=[],[],[]
    for i in range(rows):
        y=origin[1]+(rows-1-i)*pitch
        net=f'LROW{i}'
        for j in range(cols):
            x=origin[0]+j*pitch
            sign=1 if j%2==0 else -1
            cathode=x+sign*pad
            anode=x-sign*pad
            via=x+sign*pitch/2
            sites.append(dict(row=i,col=j,x=x,y=y,angle=180 if sign==1 else 0,
                              pins={'1':net,'2':f'COL{j}'},via=[via,y],anode=anode))
            if sign==1:
                holes.append((net,via,y))
                lines.append([net,1,10,[[cathode,y],[x+pitch-pad,y]]])
                if j:
                    lines.append([net,2,row_width,[[via-2*pitch,y],[via,y]]])
            if i:
                lines.append([f'COL{j}',1,8,[[anode,y],[anode,y+pitch]]])
    return dict(sites=sites,lines=lines,holes=holes)


def aligned_fanout(starts, ends, leads, obstacles=(), width=8, clearance=7, radius=12,
                   min_segment=12, neighbours=()):
    """Prefer one bend line for the entire bus. Reject reversed order and via collisions."""
    if not starts or len(starts)!=len(ends) or not all(
            math.isfinite(v) and v>0 for v in (width,clearance,radius,min_segment)):
        raise ValueError('Invalid bus')
    for points in (starts,ends):
        if not all(math.isfinite(x) and math.isfinite(y) for x,y in points):
            raise ValueError('Invalid endpoints')
        if any(p[0]>=q[0] for p,q in zip(points,points[1:])):
            raise ValueError('Pin order crosses')
    index=STRtree([Point(p) for p in obstacles])
    fixed=[(LineString(points),w) for points,w in neighbours]
    if any(not math.isfinite(w) or w<=0 or not line.is_valid for line,w in fixed):
        raise ValueError('Invalid neighbouring width')
    candidates=[]
    for lead in leads:
        if not math.isfinite(lead):
            raise ValueError("Invalid lead")
        paths=[]
        shapes=[]
        for (x,y),(u,v) in zip(starts,ends):
            h=round(y+lead+abs(u-x),5)
            if v<=y or (x!=u and (h>v-min_segment or lead<min_segment)):
                break
            pts=[[x,y],[x,y+lead],[u,h],[u,v]] if x!=u else [[x,y],[u,v]]
            if any(math.dist(a,b)<min_segment for a,b in zip(pts,pts[1:])):
                break
            shape=LineString(pts)
            if len(index.query(shape,predicate='dwithin',distance=radius+width/2+clearance-1e-6)):
                break
            if any(shape.distance(p)<(width+w)/2+clearance-1e-6 for p,w in fixed):
                break
            if any(shape.distance(p)<width+clearance-1e-6 for p in shapes):
                break
            shapes.append(shape)
            paths.append(pts)
        else:
            free=min(min(math.dist(p[0],p[1]),math.dist(p[-2],p[-1])) for p in paths)
            candidates.append((free,-lead,paths))
    if not candidates:
        raise ValueError('No collision-free common lead')
    return max(candidates)[2]


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--cols',type=int,default=16)
    cli.add_argument('--rows',type=int,default=8)
    cli.add_argument('--pitch',type=float,default=90)
    cli.add_argument('--out',type=Path,required=True)
    a=cli.parse_args()
    data=paired_field(a.cols,a.rows,a.pitch)
    with a.out.open('x',encoding='utf8') as f:
        json.dump(data,f,indent=2,allow_nan=False)


if __name__=='__main__':
    main()
