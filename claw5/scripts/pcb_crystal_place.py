"""Preflight candidate oscillator placements on a two-layer board. Dimensions in mm."""

import math
from itertools import pairwise

import shapely as sh

if __package__:
    from .pcb_crystal_lane import bypasses, reserve, shoulders, stations
else:
    from pcb_crystal_lane import bypasses, reserve, shoulders, stations

# These checks belong to the generated polishers, after the negotiation grid.
# Keep the exact transformation reproducible when resuming old grid evidence.
POLISHERS = ("tidy.py", "protected.py", "chamfer.py")
RAIL_CHECK = """_rail_cfg=json.loads(Path(__file__).with_name('fence-rules.json').read_bytes())
_rail_lines=geometry.union_all([geometry.LineString(r['points'][1:3]) for r in
    json.loads(Path(__file__).with_name('crystal-rails.json').read_bytes())])
_rail_gap=_rail_cfg['via_diameter']/2+_rail_cfg['clearance']+.003
def permitted(net,geom,radius):
    if not _rail_lines.is_empty and geom.distance(_rail_lines)<=_rail_gap+radius:return False
"""


def guard_polisher(code):
    marker = "def permitted(net,geom,radius):\n"
    if code.count(marker) != 1 or "_rail_gap=" in code:
        raise ValueError("unexpected postprocessor")
    return code.replace(marker, RAIL_CHECK)


def clear_shoulder(path, zone, cfg, radius, safe, step=0.1):
    """Translate a transverse run with its two bevels. Endpoints and length stay fixed."""
    if len(path) != 6 or step <= 0 or not zone.get("guard"):
        return path
    rail = zone["guard"]
    a, b = rail[0], rail[-1]
    axis = int(abs(a[1] - b[1]) > abs(a[0] - b[0]))
    n = 1 - axis
    if abs(a[n] - b[n]) > 0.01 or abs(path[2][n] - path[3][n]) > 1e-6:
        return path
    if any(abs(path[k][axis] - path[k + 1][axis]) > 1e-6 for k in (0, 4)):
        return path
    for k in (1, 3):
        dx, dy = [abs(path[k][i] - path[k + 1][i]) for i in (0, 1)]
        if min(dx, dy) == 0 or abs(dx - dy) > 1e-6:
            return path
    sign = 1 if a[n] > sh.LineString(rail).centroid.coords[0][n] else -1
    here = (path[2][n] - a[n]) * sign
    # Only adjust approaches crossing the projection of a load's ground land.
    lo, hi = sorted([path[2][axis], path[3][axis]])
    if not any(lo <= p[axis] <= hi for p in (a, b)) or here <= 0:
        return path
    goal = 1.5 + cfg["guard_width"] / 2 + cfg["clearance"] + radius + 0.003
    runs = [path[i + 1][n] - path[i][n] for i in (0, 4)]
    if runs[0] * runs[1] <= 0:
        return path
    original = sh.LineString(path)
    for j in range(math.ceil((goal - here) / step), 0, -1):
        shifted = [tuple(p) for p in path]
        for k in range(1, 5):
            v = list(path[k])
            v[n] = round(v[n] + sign * j * step, 6)
            shifted[k] = tuple(v)
        if any(
            (shifted[k + 1][n] - shifted[k][n]) * runs[i] <= 0
            or math.dist(shifted[k + 1], shifted[k]) < 0.41
            for i, k in enumerate((0, 4))
        ):
            continue
        wire = sh.LineString(shifted)
        if (
            wire.is_simple
            and abs(wire.length - original.length) < 1e-6
            and sh.Polygon(zone["area"]).covers(wire.buffer(radius))
            and safe(shifted)
        ):
            return shifted
    return path


def shoulder_polisher(code):
    anchor = "            if guard and not guard.accept(n,l,p,q):q=p"
    patch = """            if l==1 and q==p and len(q)==6:
                for zone in regions:
                    if n in zone['nets']:
                        from pcb_crystal_place import clear_shoulder
                        shifted=clear_shoulder(q,zone,_rail_cfg,rad,safe)
                        if shifted!=q:
                            changes['clock_entries']+=1
                            q=shifted
"""
    if code.count(anchor) != 1 or "clear_shoulder" in code:
        raise ValueError("unexpected bus protection")
    return code.replace(anchor, patch + anchor)


def grid_equivalent(source, target, name):
    """Grid inputs stay identical. Permit only reproducible post-grid transforms."""
    if name not in POLISHERS:
        return False
    before = (source / name).read_text(encoding="utf8")
    actual = (target / name).read_text(encoding="utf8")
    if "_rail_gap=" not in before:
        before = guard_polisher(before)
    if before == actual:
        return True
    return name == "protected.py" and shoulder_polisher(before) == actual


def probe(zones, bounds, pads, through, silk, cfg):
    """Predict, never certify, clearances for the later ground fence synthesis.

    pads are (ref, net, x, y, width, height). through contains projected holes
    that cannot share the bottom reference. No routed examples are inputs.
    """
    if not zones or any(not z["guard"] for z in zones):
        raise ValueError("requires open guards")
    radius = cfg["via_diameter"] / 2
    gap = cfg["clearance"]
    space = radius + gap
    if not 0 < cfg["drill"] < 2 * radius or gap <= 0:
        raise ValueError("invalid via geometry")
    edge = sh.box(*bounds).buffer(-space)
    through = list(through)
    lanes = reserve(zones, bounds, cfg["lane_width"], gap, through, cfg["lane_rank"])
    lands = [
        (r, n, sh.box(x - w / 2, y - h / 2, x + w / 2, y + h / 2))
        for r, n, x, y, w, h in pads
    ]
    outlines = [p for _, _, p in lands] + through
    rails = bypasses(zones, silk, outlines, cfg) if cfg.get("reserve_rails") else []
    vias, fields, blocks = [], [], []
    for z in zones:
        other = [sh.Polygon(o["area"]) for o in zones if o is not z]
        foreign = sh.union_all([p for _, n, p in lands if n != z["ground"]] + through)
        avoid = sh.union_all(
            [
                foreign.buffer(space + 0.003),
                sh.union_all(outlines).buffer(radius + 0.103),
                silk.buffer(cfg["drill"] / 2 + 0.11),
            ]
        )
        sh.prepare(avoid)
        line = [z["guard"][0]]
        for a, b in pairwise(z["guard"]):
            for rail in rails:
                if rail["zone"] == z["id"] and rail["edge"] == [a, b]:
                    line.extend(rail["points"])
            line.append(b)
        # Reserve an ingress from the MCU pair to their first signal lands.
        # This fan only estimates how far either shoulder can reach.
        entry = []
        for net in z["nets"]:
            (src,) = [p for r, n, p in lands if r == z["anchor"] and n == net]
            sinks = [p for r, n, p in lands if r in z["parts"] and n == net]
            dst = min(sinks, key=src.distance)
            entry.append(
                sh.LineString([src.centroid, dst.centroid]).buffer(
                    cfg["guard_width"] / 2
                )
            )
        wire = sh.union_all([foreign, *entry])
        peer = sh.union_all(other)

        def free(segment, clearance, wire=wire, peer=peer):
            return (
                edge.covers(segment)
                and segment.distance(wire) > clearance
                and (peer.is_empty or segment.distance(peer) > gap)
            )

        left, right = shoulders(line, free, gap + cfg["guard_width"] / 2 + 0.003)
        path = [*left[::-1], *line, *right]
        if not edge.covers(sh.LineString(path)) or not sh.LineString(path).is_simple:
            raise ValueError("shield outside board or self crossing")

        def allowed(x, y, avoid=avoid):
            return (
                sh.contains_xy(edge, x, y)
                and not sh.intersects_xy(avoid, x, y)
                and all(math.hypot(x - u, y - v) >= cfg["min_pitch"] for u, v in vias)
            )

        limits = cfg["limits"]
        taps = stations(path, [line[0], line[-1]], allowed, cfg)
        # A short lip over a masked pad may prevent the last hole. Retry the
        # same U without that lip, keeping the original guard intact.
        if taps["count"] >= 2 and max(taps["end_gaps_mm"]) > limits["max_end_gap_mm"]:
            a, b = taps["end_gaps_mm"]
            trial = [
                *(left[::-1] if a <= limits["max_end_gap_mm"] else []),
                *line,
                *(right if b <= limits["max_end_gap_mm"] else []),
            ]
            if trial != path:
                path = trial
                taps = stations(path, [line[0], line[-1]], allowed, cfg)
        if taps["count"] < 2:
            raise ValueError("missing fence")
        worst = max(taps["physical_anchor_distances_mm"])
        end = max(taps["end_gaps_mm"])
        if worst > limits["max_return_mm"] or end > limits["max_end_gap_mm"]:
            raise ValueError("no room for local return or end via")
        # Do not consume the entire bottom corridor on top. Only shield and
        # annulus clearances are component keepouts. Lane holes are checked separately.
        vias.extend(taps["vias"])
        outline = sh.LineString(path).envelope.buffer(space).bounds
        blocks.append(list(outline))
        fields.append(
            {
                "id": z["id"],
                "mouth_mm": math.dist(path[0], path[-1]),
                "pad_separation_mm": math.dist(line[0], line[-1]),
                "max_raw_pitch_mm": taps["max_gap_mm"],
                "end_mm": end,
                "anchor_mm": worst,
                "count": taps["count"],
                "vias": taps["vias"],
                "path": path,
            }
        )
    span = sum(sum(z["span_mm"].values()) for z in zones)
    cost = span + sum(
        2 * f["mouth_mm"]
        + f["pad_separation_mm"]
        + f["anchor_mm"]
        + 2 * max(0, f["max_raw_pitch_mm"] - cfg["target_pitch"])
        for f in fields
    )
    return {
        "status": "PLANNED",
        "zones": fields,
        "lanes": lanes,
        "rails": rails,
        "reserved": blocks,
        "cost": round(cost, 6),
        "span_mm": round(span, 6),
    }


if __name__ == "__main__":
    import argparse

    cli = argparse.ArgumentParser(description=__doc__, epilog=probe.__doc__)
    cli.parse_args()
    cli.print_help()
