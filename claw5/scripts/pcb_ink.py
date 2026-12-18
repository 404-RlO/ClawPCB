"""Check native EasyEDA Gerber top silk against through holes, mask and required marks."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import tempfile
import zipfile

import shapely as sh
from shapely.geometry import Point, LineString, Polygon


def artwork(path):
    """Resolve all dark and clear Gerber primitives in their original order."""
    from gerbonara import GerberFile
    from gerbonara.utils import MM as unit_mm
    result=Polygon()
    batch=[]
    dark=True
    for item in GerberFile.open(path).objects:
        for p in item.to_primitives(unit=unit_mm):
            if dark!=p.polarity_dark and batch:
                group=sh.union_all(batch)
                result=result.union(group) if dark else result.difference(group)
                batch=[]
            dark=p.polarity_dark
            if type(p).__name__=='Line':
                geom=LineString([(p.x1,p.y1),(p.x2,p.y2)]).buffer(p.width/2,quad_segs=24)
            else:
                coords=p.to_arc_poly().approximate_arcs(.001).outline
                if len(coords)<3:
                    continue
                geom=sh.make_valid(Polygon(coords))
            if geom.area>1e-9:
                batch.append(geom)
    group=sh.union_all(batch)
    result=result.union(group) if dark else result.difference(group)
    return result


def check(ink,mask,holes,marks,margin):
    """Positions, clearance and radii are mm. Require a disk of ink at each landmark."""
    if not math.isfinite(margin) or margin<0 or any(g.is_empty for g in (ink,mask,holes)):
        raise ValueError('Invalid clearance or missing material')
    blockers=[]
    detail={}
    for name,other in [('drill',holes),('mask',mask)]:
        area=ink.intersection(other).area
        gap=ink.distance(other)
        near=sh.shortest_line(ink,other)
        detail[name]=dict(overlap_mm2=round(area,7),gap_mm=round(gap,6),
                          closest_mm=[round(x,5) for x in near.coords[0]])
        if ink.intersects(other) or gap+1e-7<margin:
            blockers.append(name)
    # Localise each affected hole, including covered vias without mask openings.
    near_holes=[]
    for h in sh.get_parts(holes):
        gap=ink.distance(h)
        if gap<=0 or gap+1e-7<margin:
            near_holes.append(dict(center_mm=[round(v,5) for v in h.centroid.coords[0]],
                                   gap_mm=round(gap,6),overlap_mm2=round(ink.intersection(h).area,7)))
    detail['drill']['nearby']=near_holes
    missing=[]
    for key,(x,y,r) in marks.items():
        if not all(math.isfinite(v) for v in (x,y,r)) or r<=0:
            raise ValueError('Invalid marker '+key)
        if not ink.covers(Point(x,y).buffer(r)):
            missing.append(key)
    if missing:
        blockers.append('marks')
    return dict(status='BLOCK' if blockers else 'REVIEW',blocking=blockers,
                layers=detail,required=len(marks),missing=missing,margin_mm=margin)


def inspect(archive,marks,margin,*,reader=None):
    from gerbonara import ExcellonFile
    from gerbonara.utils import MM
    with tempfile.TemporaryDirectory() as folder,zipfile.ZipFile(archive) as z:
        images=[]
        for ext in ('GTO','GTS'):
            name,=[n for n in z.namelist() if n.upper().endswith('.'+ext)]
            p=Path(folder)/('layer.'+ext)
            p.write_bytes(z.read(name))
            images.append((reader or artwork)(p))
        holes=[]
        vias=[]
        plated=set()
        for name in z.namelist():
            subset=Path(name).name=='Drill_PTH_Through_Via.DRL'
            target=vias if subset else holes
            if not subset and Path(name).name not in ('Drill_PTH_Through.DRL','Drill_NPTH_Through.DRL'):
                continue
            start=len(holes)
            p=Path(folder)/'layer.drl'
            p.write_bytes(z.read(name))
            for obj in ExcellonFile.open(p).objects:
                for prim in obj.to_primitives(unit=MM):
                    if type(prim).__name__=='Circle':
                        target.append(Point(prim.x,prim.y).buffer(prim.r,quad_segs=64))
                    elif type(prim).__name__=='Line':
                        target.append(LineString([(prim.x1,prim.y1),(prim.x2,prim.y2)]).buffer(prim.width/2,quad_segs=64))
                    else:
                        raise ValueError('Unknown drill shape')
            if Path(name).name=='Drill_PTH_Through.DRL':
                plated.update(g.wkb for g in holes[start:])
        # Native exports may include via-only hits a second time.
        if any(v.wkb not in plated for v in vias):
            raise ValueError('Via drill file is not a subset of through drills')
        report=check(*images,sh.union_all(holes),marks,margin)
        report.update(holes=len(holes),viaSubset=len(vias),sha256=hashlib.sha256(archive.read_bytes()).hexdigest())
        return report


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('archive',type=Path)
    cli.add_argument('--marks',type=Path,help='JSON object of name to [x_mm,y_mm,radius_mm]')
    cli.add_argument('--gap',type=float,default=.1,help='Local review threshold, mm')
    cli.add_argument('--out',type=Path,required=True)
    args=cli.parse_args()
    marks=json.loads(args.marks.read_text(encoding='utf-8-sig')) if args.marks else {}
    report=inspect(args.archive,marks,args.gap)
    with args.out.open('x',encoding='utf8') as f:
        json.dump(report,f,indent=2)
    print(report['status'],report['blocking'],len(report['missing']))
    return int(bool(report['blocking']))


if __name__=='__main__':
    raise SystemExit(main())
