"""Reserve opposite-layer reference copper for each oscillator group, in mm."""
import argparse
import json
import math
from pathlib import Path
import shapely as sh


def reserve(zones, bounds, width, clearance, obstacles=(), rank=0):
    """Try straight exits, join adjacent zones, and keep physical holes clear.

    A connection to the perimeter is a candidate, never evidence of a plane.
    The caller must check the actual largest connected ground after refill.
    """
    if not zones or not math.isfinite(width) or width <= 0 or not math.isfinite(clearance) or clearance < 0:
        raise ValueError("invalid reference corridor")
    if type(rank) is not int or rank < 0:
        raise ValueError("invalid alternate lane")
    board = sh.box(*bounds)
    avoid = sh.union_all(list(obstacles))
    areas = [sh.Polygon(z["area"]) for z in zones]
    if any(p.is_empty or not p.is_valid or not board.covers(p) for p in areas):
        raise ValueError("invalid crystal area")
    x0,y0,x1,y1 = bounds
    groups = []
    for i,p in enumerate(areas):
        near = [g for g in groups if min(p.distance(areas[j]) for j in g) <= 2*width]
        groups = [g for g in groups if g not in near] + [set.union({i}, *near)]
    lanes = []
    for group in groups:
        candidates = []
        for i in sorted(group):
            # The guard centre is less sensitive to the length of the MCU escape neck.
            g = zones[i].get("guard")
            core = sh.LineString(g).envelope if g else areas[i].envelope
            cx, cy = core.centroid.coords[0]
            for axis, end in ((1,y0),(1,y1),(0,x0),(0,x1)):
                for fraction in (0, -.25, .25):
                    a = [cx,cy]
                    k = 1-axis
                    a[k] += fraction*(core.bounds[k+2]-core.bounds[k])
                    b = a.copy()
                    b[axis] = end
                    line = sh.LineString([a,b])
                    if line.distance(areas[i]) > 0 or line.buffer(width/2+clearance).intersects(avoid):
                        continue
                    candidates.append((line.length+abs(fraction),i,a,b))
        if rank >= len(candidates):
            raise ValueError("no clear reference lane to perimeter")
        _,i,a,b = sorted(candidates)[rank]
        lanes.append(dict(zones=[zones[j]["id"] for j in sorted(group)],points=[a,b]))
        joined = {i}
        while joined != group:
            _,u,v = min((areas[u].distance(areas[v]),u,v) for u in joined for v in group-joined)
            if not areas[u].intersects(areas[v]):
                link = sh.shortest_line(areas[u],areas[v])
                if link.buffer(width/2+clearance).intersects(avoid):
                    raise ValueError("blocked reference bridge")
                lanes.append(dict(zones=[zones[u]["id"],zones[v]["id"]],points=list(link.coords)))
            joined.add(v)
    return lanes


def bypasses(zones, silk, pads, cfg):
    """Pre-reserve single straight rails where silk occludes a long fence run."""
    from itertools import pairwise
    margin = cfg["drill"]/2+.11
    keep = silk.buffer(margin)
    avoid = sh.union_all(pads).buffer(cfg["via_diameter"]/2+cfg["clearance"]+.003)
    rails = []
    for z in zones:
        center = sh.LineString(z["guard"]).centroid
        for a,b in pairwise(z["guard"]):
            line = sh.LineString([a,b])
            span = line.intersection(keep)
            if span.length < cfg["limits"]["max_pitch_mm"] or (a[0]!=b[0] and a[1]!=b[1]):
                continue
            k = 0 if a[1]==b[1] else 1
            n = 1-k
            sign = 1 if a[n] > center.coords[0][n] else -1
            lo = span.bounds[k]-.25
            hi = span.bounds[k+2]+.25
            if lo-min(a[k],b[k]) < .6 or max(a[k],b[k])-hi < .6:
                continue
            for gap in (.45,.55,.65,.75,.85,.95,1.05):
                def pt(pos,move):
                    c = [0.,0.]
                    c[k],c[n] = pos,a[n]+sign*move
                    return c
                points = [pt(lo-gap,0), pt(lo,gap), pt(hi,gap), pt(hi+gap,0)]
                if min(a[k],b[k]) >= lo-gap or max(a[k],b[k]) <= hi+gap:
                    continue
                if sh.LineString(points[1:3]).intersects(keep) or sh.LineString(points).intersects(avoid):
                    continue
                if b[k]<a[k]:
                    points.reverse()
                rails.append(dict(zone=z['id'],edge=[a,b],points=points))
                break
            else:
                raise ValueError("no safe bypass around silkscreen")
    return rails


def shoulders(guard, available, clearance, min_leg=.41):
    """Return two optional 45-degree shoulders from an axis-aligned U.

    Each arm starts at a load pad and approaches the opposing arm. Stop
    short of actual clock traces or adjacent pads rather than aiming at
    the package centre. No via locations are taken from a reference board.
    """
    if len(guard) < 4 or not sh.LineString(guard).is_simple or clearance <= 0 or min_leg <= 0:
        raise ValueError("invalid open shield")
    a,b = guard[0],guard[-1]
    span = math.dist(a,b)
    axis = int(abs(a[1]-b[1]) > abs(a[0]-b[0]))
    normal = 1-axis
    if abs(a[normal]-b[normal]) > .01 or not span:
        raise ValueError("expected aligned load grounds")
    away = sh.LineString(guard).centroid.coords[0][normal]
    sign = 1 if a[normal] > away else -1
    arms = []
    for u,v in [(a,b),(b,a)]:
        direction = 1 if v[axis]>u[axis] else -1
        def point(dx,dy):
            p = list(u)
            p[axis] += direction*dx
            p[normal] += sign*dy
            return tuple(round(t,6) for t in p)
        best = (0,[])
        for rise in (1.5,1.25,1.,.8,.6,min_leg):
            for chamfer in (.6,.45,0.):
                if chamfer > rise or 0 < rise-chamfer < min_leg:
                    continue
                base = [point(0,rise-chamfer)] if rise > chamfer else []
                if chamfer:
                    base.append(point(chamfer,rise))
                for i in range(math.floor((span*.46-chamfer)*10),-1,-1):
                    reach = i/10
                    if (0 < reach < min_leg) or (not chamfer and reach):
                        continue
                    arm = base + ([point(chamfer+reach,rise)] if reach else [])
                    score = chamfer+reach+rise*.15-len(arm)*.04
                    if score <= best[0]:
                        break
                    if available(sh.LineString([u,*arm]),clearance):
                        best = (score,arm)
                        break
        arms.append(best[1])
    return arms


def stations(guard, anchors, allowed, cfg):
    """Keep the via annulus on the guard even when its centre needs a small offset."""
    if __package__:
        from .pcb_crystal_fence import plan
    else:
        from pcb_crystal_fence import plan
    distance = cfg["limits"]["via_offset_mm"]
    if not 0 <= distance < cfg["via_diameter"]/2:
        raise ValueError("annulus cannot touch the guard")
    line = sh.LineString(guard)
    sites = {}
    def valid(x,y):
        if allowed(x,y):
            sites[x,y] = [x,y]
            return True
        s = line.project(sh.Point(x,y))
        a,b = (line.interpolate(t).coords[0] for t in (max(0,s-.001), min(line.length,s+.001)))
        d = math.dist(a,b)
        if d:
            for delta in (.09,.14,.19):
                if delta > distance-1e-5:
                    continue
                for step in (delta/d,-delta/d):
                    p = [round(x+(a[1]-b[1])*step,6),round(y+(b[0]-a[0])*step,6)]
                    if allowed(*p):
                        sites[x,y] = p
                        return True
        return False
    result = plan(guard,valid,anchors=anchors,step=.085,diameter=cfg["via_diameter"],
                  max_pitch=cfg["target_pitch"],min_pitch=cfg["min_pitch"],
                  end_reach=cfg["limits"]["max_end_gap_mm"])
    result["stations_xy"] = result["vias"]
    result["vias"] = [sites[tuple(p)] for p in result["stations_xy"]]
    result["physical_anchor_distances_mm"] = [
        min((math.dist(p,a) for p in result["vias"]),default=None) for a in anchors]
    if len(result["vias"]) > 1:
        import itertools
        result["physical_min_mm"] = min(math.dist(*pair) for pair in itertools.combinations(result["vias"],2))
        if result["physical_min_mm"] < cfg["via_diameter"]+cfg["clearance"]:
            raise ValueError("offset via collision")
    result["guard"] = guard
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("plan",type=Path)
    p.add_argument("--bounds",nargs=4,type=float,required=True)
    p.add_argument("--width",type=float,required=True)
    p.add_argument("--clearance",type=float,required=True)
    a = p.parse_args()
    print(json.dumps(reserve(json.loads(a.plan.read_bytes())["zones"],a.bounds,a.width,a.clearance)))
