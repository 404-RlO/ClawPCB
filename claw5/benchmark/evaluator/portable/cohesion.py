"""Measure parallel coverage, not electrical quality, for fixed-layout routes.

Lengths use the union on *each* conductor. Three 5 mm aligned tracks thus
contribute 15 mm, not the sum over track pairs. Ground and short traces are
retained in the denominator and as obstacles. No reference layout is used.
"""

import re
from collections import defaultdict
from dataclasses import dataclass
from math import gcd, hypot, sqrt

_EPS = 1e-6  # KiCad integer nanometres expressed in millimetres
_GROUND = re.compile(
    r"(?:[ADPS]?GND(?:[ADPS]|REF)?|GROUND|EARTH|0V|VSS[AD]?)(?:\d+|[_-].*)?$"
)


def _union(spans):
    out = []
    for left, right in sorted(spans):
        if out and left <= out[-1][1] + _EPS:
            out[-1] = (out[-1][0], max(right, out[-1][1]))
        else:
            out.append((left, right))
    return out


def _length(spans):
    return sum(b - a for a, b in _union(spans))


@dataclass(slots=True)
class _Run:
    net: str
    layer: int
    axis: tuple
    offset: float
    lo: float
    hi: float
    width: float
    start: tuple
    end: tuple
    eligible: bool


def _point(x, y):
    return round(x * 1e6), round(y * 1e6)


def _runs(lines, excluded):
    """Merge touching collinear pieces first, including reversed duplicates."""
    buckets = defaultdict(list)
    for net, x, y, u, v, layer, width in lines:
        a, b = sorted((_point(x, y), _point(u, v)))
        if a == b:
            continue
        dx, dy = b[0] - a[0], b[1] - a[1]
        scale = gcd(dx, dy)
        dx, dy = dx // scale, dy // scale
        offset = dx * a[1] - dy * a[0]
        buckets[layer, (dx, dy), offset, net].append((a, b, width))

    runs = []
    for (layer, axis, offset, net), pieces in buckets.items():
        dx, dy = axis
        unit = hypot(dx, dy) * 1e6
        eligible = bool(
            net
            and net not in excluded
            and not _GROUND.fullmatch(net.rsplit("/", 1)[-1].upper())
        )
        merged = []
        for a, b, width in sorted(pieces):
            if merged and a <= merged[-1][1]:
                first, last, w = merged[-1]
                merged[-1] = (first, max(last, b), max(w, width))
            else:
                merged.append((a, b, width))
        for a, b, width in merged:
            lo = (a[0] * dx + a[1] * dy) / unit
            hi = (b[0] * dx + b[1] * dy) / unit
            runs.append(
                _Run(net, layer, axis, offset / unit, lo, hi, width, a, b, eligible)
            )
    return runs


def _adjacent(ids, runs, clearance):
    """Sweep along the common axis. Blocked spans never skip an intervening rail."""
    events = defaultdict(list)
    for i in ids:
        r = runs[i]
        events[r.lo].append((i, True))
        events[r.hi].append((i, False))
    active = set()
    prev = None
    spans = defaultdict(list)
    for pos, changes in sorted(events.items()):
        if len(active) >= 2 and pos > prev:
            order = sorted(active, key=lambda k: runs[k].offset)
            for a, b in zip(order, order[1:]):
                left, right = runs[a], runs[b]
                if not left.eligible or not right.eligible or left.net == right.net:
                    continue
                pitch = right.offset - left.offset
                nominal = (left.width + right.width) / 2 + clearance
                if nominal - _EPS <= pitch <= 2 * nominal + _EPS:
                    bucket = spans[a, b]
                    if bucket and bucket[-1][1] == prev:
                        bucket[-1] = (bucket[-1][0], pos)
                    else:
                        bucket.append((prev, pos))
        for index, enters in changes:
            if enters:
                active.add(index)
            else:
                active.remove(index)
        prev = pos
    for (a, b), ranges in spans.items():
        pitch = runs[b].offset - runs[a].offset
        kept = [(lo, hi) for lo, hi in ranges if hi - lo + _EPS >= max(1, 3 * pitch)]
        if kept:
            yield a, b, kept


def _uniform(runs, neighbors):
    coverage = defaultdict(list)
    for mid, near in neighbors.items():
        m = runs[mid]
        for a, left in near.items():
            d1 = m.offset - runs[a].offset
            if d1 <= 0:
                continue
            for b, right in near.items():
                d2 = runs[b].offset - m.offset
                if d2 <= 0 or runs[a].net == runs[b].net:
                    continue
                if abs(d1 - d2) > 0.1 * min(d1, d2) + _EPS:
                    continue
                minimum = max(1, 3 * max(d1, d2))
                for x, y in left:
                    for u, v in right:
                        lo, hi = max(x, u), min(y, v)
                        if hi - lo + _EPS >= minimum:
                            for i in (a, mid, b):
                                coverage[i].append((lo, hi))
    return coverage


def _corners(runs, neighbors, vias):
    """Match a bend only when both rays have the same signed parallel offset."""
    holes = {(net, _point(x, y)) for net, x, y, *_ in vias}
    ends = defaultdict(list)
    for i, r in enumerate(runs):
        if r.eligible:
            ends[r.net, r.layer, r.start].append((i, 1))
            ends[r.net, r.layer, r.end].append((i, -1))
    bends = set()
    for (net, _, point), links in ends.items():
        if (net, point) in holes or len(links) != 2:
            continue
        (a, sa), (b, sb) = sorted(links, key=lambda item: runs[item[0]].axis)
        ax, ay = runs[a].axis
        bx, by = runs[b].axis
        cosine = sa * sb * (ax * bx + ay * by) / (hypot(ax, ay) * hypot(bx, by))
        if abs(cosine + sqrt(0.5)) < _EPS:
            bends.add((a, sa, b, sb))
    count = 0
    for a, sa, b, sb in bends:
        for c, spans in neighbors.get(a, {}).items():
            if a >= c:
                continue
            for d, other in neighbors.get(b, {}).items():
                if (c, sa, d, sb) not in bends:
                    continue
                p = (runs[c].offset - runs[a].offset) * sa
                q = (runs[d].offset - runs[b].offset) * sb
                if abs(p + q) > 0.1 * min(abs(p), abs(q)) + _EPS:
                    continue
                # Require the matched span to reach the inside bend on each arm.
                if all(
                    abs(
                        (interval[0][0] - max(runs[i].lo, runs[j].lo))
                        if sign > 0
                        else (interval[-1][1] - min(runs[i].hi, runs[j].hi))
                    )
                    <= _EPS
                    for i, j, sign, interval in ((a, c, sa, spans), (b, d, sb, other))
                ):
                    count += 1
    return count


def measure(lines, vias, frame):
    """Return JSON metrics for [net,x,y,u,v,layer,width] lines in millimetres.

    A neighboring pitch must lie in [1, 2] times clearance + half-width sum.
    Continuous overlap must reach 1 mm and three pitches. Three consecutive
    distinct nets need pitch agreement within 10 percent of the smaller pitch.
    Percentages use all unique centerline length, including excluded nets.
    """
    runs = _runs(lines, set(frame.get("ground_nets", ())))
    groups = defaultdict(list)
    total = eligible = 0.0
    for i, r in enumerate(runs):
        groups[r.layer, r.axis].append(i)
        total += r.hi - r.lo
        if r.eligible:
            eligible += r.hi - r.lo
    neighbors = defaultdict(dict)
    for ids in groups.values():
        for a, b, spans in _adjacent(ids, runs, frame["clearance"]):
            neighbors[a][b] = neighbors[b][a] = spans
    paired = sum(
        _length(s for spans in near.values() for s in spans)
        for near in neighbors.values()
    )
    uniform = sum(_length(spans) for spans in _uniform(runs, neighbors).values())
    return dict(
        total_mm=round(total, 6),
        eligible_mm=round(eligible, 6),
        paired_mm=round(paired, 6),
        uniform_mm=round(uniform, 6),
        paired_pct=round(100 * paired / total, 6) if total else 0.0,
        uniform_pct=round(100 * uniform / total, 6) if total else 0.0,
        corners=_corners(runs, neighbors, vias),
    )
