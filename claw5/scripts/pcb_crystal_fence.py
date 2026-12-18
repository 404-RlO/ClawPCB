"""Plan ground vias on an open crystal guard in mm. Never writes PCB copper."""

import argparse
from bisect import bisect_left, bisect_right
from itertools import chain as concat, combinations, pairwise
import json
import math
from pathlib import Path

import shapely as sh


def _point(p):
    x, y = p
    if not math.isfinite(x) or not math.isfinite(y):
        raise ValueError("non-finite point")
    return float(x), float(y)


def _sites(path, step, valid, obstacles, radius):
    """Sample each leg symmetrically, including the exact bends and end points."""
    if any(not shape.is_valid or shape.is_empty for shape in obstacles):
        raise ValueError("invalid obstacle")
    tree = sh.STRtree(obstacles) if obstacles else None
    sites, corners = [], []
    distance = 0.0
    for i, (a, b) in enumerate(pairwise(path)):
        length = math.dist(a, b)
        if length == 0:
            raise ValueError("zero-length guard leg")
        if i:
            corners.append(distance)
        count = max(1, math.ceil(length / step - 1e-10))
        for j in range(int(i > 0), count + 1):
            point = tuple(round(u + (v - u) * j / count, 6) for u, v in zip(a, b))
            if tree is not None and len(tree.query(sh.Point(point), predicate="dwithin", distance=radius)):
                continue
            if valid is None or valid(*point):
                sites.append((distance + length * j / count, point))
        distance += length
    return sites, corners, distance


def plan(guard, valid=None, *, max_pitch=2.0, min_pitch=1.2, end_reach=1.6,
         step=.05, max_vias=None, obstacles=(), diameter=.635, clearance=.2032,
         anchors=None):
    """Return an ordered candidate on the guard centreline.

    Pass actual forbidden shapes, including solder lands, in obstacles. Their
    clearance includes the outer via radius. valid(x, y) adds board-specific
    checks on both layers. anchors are optional ground pad centres, not a pad
    keep-out model. Explicit anchors may be interior to an extended guard.
    Pitch limits use path length for coverage and Euclidean distance for
    physical separation, including nonadjacent legs of a folded guard.
    """
    if (not all(math.isfinite(x) and x > 0 for x in (max_pitch, min_pitch, step, diameter))
            or not all(math.isfinite(x) and x >= 0 for x in (end_reach, clearance))
            or not diameter <= min_pitch <= max_pitch
            or (max_vias is not None and (type(max_vias) is not int or max_vias < 0))):
        raise ValueError("invalid via dimensions, spacing, sampling step or budget")
    path = list(map(_point, guard))
    if len(path) < 2 or path[0] == path[-1] or not sh.LineString(path).is_simple:
        raise ValueError("expected a simple open guard")
    line = sh.LineString(path)
    pads = [path[0], path[-1]] if anchors is None else list(map(_point, anchors))
    sites, corners, length = _sites(path, step, valid, list(obstacles), diameter / 2 + clearance)
    positions = [s for s, _ in sites]
    points = [p for _, p in sites]
    projected = [min(length, line.project(sh.Point(a))) for a in pads]
    anchor_d = [[math.dist(p, a) for p in points] for a in pads]
    eps = 1e-8

    # Charge each bend and load terminal once as the chain passes it.
    def leg(i, j):
        lo = positions[i] if i is not None else 0.
        hi = positions[j] if j is not None else length
        gap = hi - lo
        terminal = i is None or j is None
        reach = [gap] if terminal else []
        for k, s in enumerate(projected):
            if (i is None or lo < s) and s <= hi:
                reach.append(min(anchor_d[k][v] for v in (i, j) if v is not None))
        excess = [max(0., d - end_reach - eps) for d in reach]
        style = 0. if terminal else gap * gap
        for corner in corners[bisect_right(corners, lo):bisect_right(corners, hi)]:
            offset = hi - corner if i is None else corner - lo if j is None else min(corner-lo, hi-corner)
            style += 2 * offset * offset
        return (sum(d > 0 for d in excess), sum(d*d for d in excess),
                0. if terminal else max(0., gap - max_pitch - eps)**2,
                sum(d*d for d in reach), int(j is not None), style)

    def add(a, b):
        # Squared clearance violations can be smaller than the rounding used
        # to break ties in the optional proximity and style terms.
        return (a[0]+b[0], a[1]+b[1], a[2]+b[2],
                round(a[3]+b[3], 10), a[4]+b[4], round(a[5]+b[5], 10))

    def search(cap):
        # Each label holds a chain ending at the current station. Only track
        # count as a separate state when the unconstrained plan exceeds budget.
        labels = []
        best = None
        for j, (s, point) in enumerate(sites):
            current = {1: (leg(None, j), (j,))}
            stop = bisect_right(positions, s-min_pitch+eps, hi=j)
            near = bisect_left(positions, s-max_pitch-eps, hi=stop)
            # Try in-pitch predecessors first. A larger gap cannot improve
            # an unconstrained label with zero terminal and pitch penalties.
            for i in concat(range(near, stop), range(near)):
                if i < near and cap is None and current[1][0][:3] == (0, 0, 0):
                    break
                if math.dist(points[i], point) < min_pitch - eps:
                    continue
                cost = leg(i, j)
                for score, chain in labels[i].values():
                    if cap is not None and len(chain) >= cap:
                        continue
                    key = len(chain)+1 if cap is not None else 1
                    trial = add(score, cost)
                    if key in current and trial >= current[key][0]:
                        continue
                    if any(math.dist(points[k], point) < min_pitch - eps for k in chain[:-1]):
                        continue
                    current[key] = (trial, (*chain, j))
            labels.append(current)
            finish = leg(j, None)
            for score, chain in current.values():
                quality = (int(len(chain)<2), *add(score, finish))
                if best is None or quality < best[0]:
                    best = quality, chain
        return best[1] if best else ()

    chain = () if max_vias == 0 else search(None)
    if max_vias is not None and len(chain) > max_vias:
        chain = search(max_vias)
    selected = [points[i] for i in chain]
    stations = [positions[i] for i in chain]
    gaps = [b-a for a,b in pairwise(stations)]
    ends = [stations[0], length-stations[-1]] if chain else [None, None]
    nearest = [min((dist[i] for i in chain), default=None) for dist in anchor_d]
    spacing = min((math.dist(a,b) for a,b in combinations(selected,2)), default=None)
    issues = []
    if not chain:
        issues.append("zero_budget" if max_vias == 0 else "no_legal_site")
    else:
        if len(chain) < 2:
            issues.append("need_two_vias")
        if any(d > end_reach + eps for d in ends):
            issues.append("end_reach")
        if any(d > end_reach + eps for d in nearest):
            issues.append("anchor_reach")
        if any(d > max_pitch + eps for d in gaps):
            issues.append("max_pitch")

    def mm(value):
        return None if value is None else round(value, 6)

    return dict(status="BLOCKED" if not chain else "PARTIAL" if issues else "PLANNED",
                issues=issues, vias=[list(p) for p in selected], count=len(chain),
                legal_sites=len(sites), length_mm=mm(length), stations_mm=list(map(mm, stations)),
                max_gap_mm=mm(max(gaps, default=None)), gaps_mm=list(map(mm, gaps)),
                end_gaps_mm=list(map(mm, ends)), anchor_distances_mm=list(map(mm, nearest)),
                min_spacing_mm=mm(spacing), production_approved=False)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("input", type=Path, help="JSON with guard points and optional plan settings, obstacles as WKT")
    cli.add_argument("--out", type=Path, help="new JSON report, defaults to stdout")
    args = cli.parse_args()
    data = json.loads(args.input.read_bytes())
    data["obstacles"] = [sh.from_wkt(wkt) for wkt in data.get("obstacles", [])]
    result = plan(**data)
    report = json.dumps(result, indent=2, allow_nan=False)
    if args.out:
        with args.out.open("x", encoding="utf8") as out:
            out.write(report + "\n")
    else:
        print(report)
    raise SystemExit(int(result["status"] != "PLANNED"))
