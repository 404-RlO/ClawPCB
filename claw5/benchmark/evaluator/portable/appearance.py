"""Local vetoes for visually worse breakouts and inconsistent bus spacing.

Distances use physical KiCad mm. Compare individual terminals on each layer
and the two perpendicular pitches at corresponding turns of adjacent tracks.
"""

from collections import defaultdict
from itertools import combinations
from math import dist, hypot

import shapely as sh

from . import cohesion, simplify

# Intersections rounded to integer nm can perturb two adjoining normals.
EPS = 0.000004


def material(frame, bends, paired, uniform, corners):
    """A review policy, not a manufacturing rule. Ignore sub-pitch shuffles.

    Coverage sums over conductors. Budget two nominal pitches of common
    run per conductor for a pair or triple unless actual corners improve.
    """
    pitch = frame["width"] + frame["clearance"]
    return (
        bends > 0
        or corners > 0
        or paired + EPS >= 4 * pitch
        or uniform + EPS >= 6 * pitch
    )


def meaningful(frame, before, after):
    return material(
        frame,
        before["bends"] - after["bends"],
        *(after[k] - before[k] for k in ("paired_mm", "uniform_mm", "corners")),
    )


class Terminals:
    def __init__(self, data, vias):
        self.items = defaultdict(list)
        for i, p in enumerate(data["pads"]):
            name = f"{p['ref']}.{p.get('pin', '')}#{i}"
            shape = simplify._polygons(p["shapes"])
            for side in p["layers"]:
                self.items[p["net"], side].append((name, p["xy"], shape))
        for net, x, y, d, _ in vias:
            for side in (0, 1):
                self.items[net, side].append(
                    (f"via@{x:.6f},{y:.6f}", (x, y), sh.Point(x, y).buffer(d / 2))
                )

    def measure(self, rows):
        result = defaultdict(list)
        for n, x, y, u, v, side, _ in rows:
            a, b = sh.Point(x, y), sh.Point(u, v)
            length = dist((x, y), (u, v))
            if not length:
                raise ValueError("Zero length centreline")
            for label, (cx, cy), shape in self.items[n, side]:
                # Use the arm that actually leaves the pad, even when a
                # short hidden segment inside it ends exactly at its centre.
                if shape.covers(a) == shape.covers(b):
                    continue
                offset = abs((cx - x) * (v - y) - (cy - y) * (u - x)) / length
                result[n, side, label].append(round(offset, 6))
        return result

    def changes(self, old, new):
        return differences(self.measure(old), self.measure(new))

    def endpoints(self, rows):
        # Compare actual leaf landings too. A shortening along the same
        # axis must not stop the new line at the rim of a pad.
        degree = defaultdict(int)
        for n, x, y, u, v, side, _ in rows:
            for p in ((x, y), (u, v)):
                degree[n, side, simplify._point(*p)] += 1
        result = defaultdict(list)
        for (n, side, p), count in degree.items():
            if count == 1:
                for label, center, shape in self.items[n, side]:
                    if shape.covers(sh.Point(p)):
                        result[n, side, label].append(round(dist(center, p), 6))
        return result


def differences(a, b):
    changes = []
    for key in sorted(a.keys() | b.keys()):
        first, last = sorted(a.get(key, ())), sorted(b.get(key, ()))
        if first != last:
            changes.append(
                {
                    "key": key,
                    "before": first,
                    "after": last,
                    "worse": len(first) != len(last)
                    or any(y > x + EPS for x, y in zip(first, last)),
                }
            )
    return changes


def pitch_steps(rows, frame):
    """Difference between the incoming and outgoing pitch at each paired bend."""
    runs = cohesion._runs(rows, set(frame.get("ground_nets", ())))
    groups = defaultdict(list)
    ends = defaultdict(list)
    for i, r in enumerate(runs):
        groups[r.layer, r.axis].append(i)
        if r.eligible:
            ends[r.layer, r.net, r.start].append((i, 1))
            ends[r.layer, r.net, r.end].append((i, -1))
    near = set()
    for ids in groups.values():
        for i, j, _ in cohesion._adjacent(ids, runs, frame["clearance"]):
            near.update([(i, j), (j, i)])
    corners = defaultdict(list)
    for (side, net, pt), links in ends.items():
        if len(links) != 2:
            continue
        (i, s), (j, t) = sorted(links, key=lambda item: runs[item[0]].axis)
        x, y = runs[i].axis
        u, v = runs[j].axis
        if abs(s * t * (x * u + y * v) / hypot(x, y) / hypot(u, v) + 2**-0.5) < 1e-6:
            corners[side, x * s, y * s, u * t, v * t].append((net, pt, i, j))
    result = defaultdict(list)
    for direction, items in corners.items():
        for (n, p, i, j), (m, q, k, l) in combinations(items, 2):
            if n == m or (i, k) not in near or (j, l) not in near:
                continue
            a = abs(runs[i].offset - runs[k].offset)
            b = abs(runs[j].offset - runs[l].offset)
            if dist(p, q) * 1e-6 > 2 * max(a, b):
                continue
            result[(*sorted((n, m)), *direction)].append(round(abs(a - b), 6))
    return result


def matched_exits(lines, data, vias, frame):
    """Find neighbouring diagonal escapes meeting a common row of bends."""
    from collections import Counter

    pts = defaultdict(list)
    for pad in data["pads"]:
        for side in pad["layers"]:
            pts[pad["net"], side].append(pad["xy"])
    for net, x, y, *_ in vias:
        for side in (0, 1):
            pts[net, side].append((x, y))
    links = defaultdict(list)
    for net, x, y, u, v, side, w in lines:
        a, b = simplify._point(x, y), simplify._point(u, v)
        links[net, side, a].append((b, w))
        links[net, side, b].append((a, w))
    rows = defaultdict(list)
    for (net, side, p), arms in links.items():
        if len(arms) != 2:
            continue
        for (a, w), (b, _) in (arms, arms[::-1]):
            d = simplify._direction(a, p)
            h = simplify._direction(p, b)
            if not all(d) or all(h) or d[0] * h[0] + d[1] * h[1] != 1:
                continue
            pitch = w + frame["clearance"]
            if not any(dist(q, a) <= pitch / 2 for q in pts[net, side]):
                continue
            along = 0 if h[0] else 1
            rows[side, d, h, a[along], p[along]].append((net, a[1 - along], pitch))
    result = Counter()
    for (side, d, h, row, depth), items in rows.items():
        for (n, x, w), (m, y, t) in combinations(items, 2):
            if n != m and abs(x - y) <= 10 * max(w, t):
                result[(*sorted((n, m)), side, d, h, row)] += 1
    return result


def compare(old, new, data, frame):
    terminals = Terminals(data, old["vias"])
    exits = terminals.changes(old["lines"], new["lines"])
    landings = differences(*(terminals.endpoints(r["lines"]) for r in (old, new)))
    a_rows, b_rows = (
        matched_exits(r["lines"], data, r["vias"], frame) for r in (old, new)
    )
    lost = sorted((a_rows - b_rows).elements())
    turns = differences(*(pitch_steps(r["lines"], frame) for r in (old, new)))
    # A new matched bend is welcome. Existing matched bends cannot be
    # discarded, or made less uniform to buy extra overlap elsewhere.
    for row in turns:
        a, b = row["before"], row["after"]
        row["worse"] = len(a) > len(b) or any(y > x + EPS for x, y in zip(a, b))
    return {
        "exits": exits,
        "landings": landings,
        "pitch_steps": turns,
        "lost_fanout": lost,
        "passed": not lost and not any(r["worse"] for r in exits + turns + landings),
    }
