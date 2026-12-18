"""Octilinear smoothing of internal windows with fixed pad and via centres.

The two middle headings of each solution are solved exactly. The outer
shoulders are sampled at old breakpoints, pitch-based offsets and balanced
splits. No grid coordinates or terminal slides are required.
"""

from itertools import pairwise
from math import copysign, dist, hypot

from .simplify import _direction, _point

DIRS = ((1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1), (0, -1), (1, -1))


def cross(a, b):
    return a[0] * b[1] - a[1] * b[0]


def step(p, d, t):
    return _point(p[0] + d[0] * t, p[1] + d[1] * t)


def elbow(p, q, d, e):
    """Meet forward ray d and backward ray e, rejecting zero-length legs."""
    delta = q[0] - p[0], q[1] - p[1]
    det = cross(d, e)
    if not det or cross(delta, e) / det <= 0 or cross(d, delta) / det <= 0:
        return
    v = step(p, d, cross(delta, e) / det)
    if abs(cross((v[0] - q[0], v[1] - q[1]), e)) < 5e-7:
        return v


def _splits(w, d, pitch):
    p, q = w[0], w[-1]
    x, y = d
    projected = ((q[0] - p[0]) * x + (q[1] - p[1]) * y) / (x * x + y * y)
    scale = hypot(x, y)
    samples = {0.405 / scale, pitch, 2 * pitch}
    samples.update(projected * t for t in (0.25, 0.5, 0.75))
    for u, v in w[1:-1]:
        samples.add(((u - p[0]) * x + (v - p[1]) * y) / (x * x + y * y))
    # If the first and last arms are parallel, the middle leg is fixed.
    # Split the available straight run evenly as well as at old vertices.
    samples.add(
        (projected - abs(cross((q[0] - p[0], q[1] - p[1]), d)) / (x * x + y * y)) / 2
    )
    return sorted(
        {round(t, 6) for t in samples if t * scale >= 0.4 - 1e-6 and t <= dist(p, q)}
    )


def _bridge(w, pitch, four):
    p, q = w[0], w[-1]
    dx, dy = q[0] - p[0], q[1] - p[1]
    if min(abs(dx), abs(dy)) < 5e-7 or abs(abs(dx) - abs(dy)) < 5e-7:
        yield [p, q]
    for i, d in enumerate(DIRS):
        if dx * d[0] + dy * d[1] <= 0:
            continue
        for s in (-1, 1):
            e = DIRS[(i + s) % 8]
            v = elbow(p, q, d, e)
            if v:
                yield [p, v, q]
            if len(w) < 4:
                continue
            f = DIRS[(i + 2 * s) % 8]
            for t in _splits(w, d, pitch):
                a = step(p, d, t)
                for h in (d, f):
                    b = elbow(a, q, e, h)
                    if b:
                        yield [p, a, b, q]
            if not four or len(w) < 6:
                continue
            # Retain the two exit headings on a long window. Compute
            # both interior corners instead of moving one line at a time.
            if d != _direction(p, w[1]):
                continue
            g = _direction(w[-2], q)
            for h in (d, f):
                if h == g or h[0] * g[0] + h[1] * g[1] <= 0:
                    continue
                for t in _splits(w, d, pitch):
                    a = step(p, d, t)
                    for u in _splits(w[::-1], (-g[0], -g[1]), pitch):
                        c = step(q, g, -u)
                        b = elbow(a, c, e, h)
                        if b:
                            yield [p, a, b, c, q]


def windows(path, pitch):
    """Keep the same endpoints and avoid increasing the longest diagonal."""
    from .escape import _merge

    def longest(points):
        return max(
            (dist(p, q) for p, q in pairwise(points) if p[0] != q[0] and p[1] != q[1]),
            default=0,
        )

    limit = longest(path) + 1e-6
    for i in range(len(path) - 2):
        for j in range(min(i + 10, len(path) - 1), i + 1, -1):
            w = path[i : j + 1]
            if w[0] == w[-1]:
                continue
            for segment in _bridge(w, pitch, True):
                if len(segment) > len(w):
                    continue
                candidate = _merge(path[:i] + segment + path[j + 1 :])
                if len(candidate) < len(path) and longest(candidate) <= limit:
                    yield candidate


def _balanced(index, i, allowed):
    """Slide a straight trunk between parallel 45 degree shoulders.

    Use the pitch of actual neighbours if available. Otherwise prefer
    the widest pitch in the active channel. Ignore unrelated interfaces.
    """
    from . import joint_refine as joint

    _, (a, b, c, d), (h, m, t) = index.eligible[i]
    n, _, _, _, w = index.rows[i]
    if n not in allowed or h != t or all(m) or not all(h):
        return
    pitch = w + index.gap
    axis, x, lo, hi = index.spans[i]
    imbalance = (dist(c, d) - dist(a, b)) / hypot(*h)
    slope = cross(axis, h) / hypot(*axis)
    if not slope or abs(imbalance) < pitch:
        return
    counts = set()
    for j in index.near(i, 6 * pitch):
        other = index.rows[j][0]
        ax, y, l2, h2 = index.spans[j]
        if (
            other not in allowed
            or not joint._together(allowed[n], allowed[other])
            or ax != axis
            or min(hi, h2) - max(lo, l2) < 2 * pitch
        ):
            continue
        for gap in (2, 1.95, 1.9, 1.8, 1.7, 1.6):
            amount = round((y + copysign(pitch * gap, x - y) - x) / slope, 6)
            if amount in counts or not pitch * 0.25 <= abs(amount) <= 2.5 * pitch:
                continue
            if abs(imbalance - 2 * amount) > abs(imbalance) * 0.8:
                continue
            if (x - y) * (x + slope * amount - y) <= 0:
                continue
            geometry = joint._geometry(index, i, amount)
            if not geometry or geometry[2] or max(map(abs, geometry[3])) > 2e-6:
                continue
            counts.add(amount)
            yield (
                geometry[0],
                {
                    "net": n,
                    "neighbour": other,
                    "pitch_mm": round(abs(x + slope * amount - y), 6),
                    "original_pitch_mm": round(abs(x - y), 6),
                    "old_imbalance_mm": round(abs(imbalance) * hypot(*h), 6),
                    "new_imbalance_mm": round(
                        abs(imbalance - 2 * amount) * hypot(*h), 6
                    ),
                    "shift_mm": amount,
                    "indices": index.eligible[i][0],
                },
            )


def register(source, data, frame, plan):
    """Filter balanced alternatives against each original neighbouring run."""
    from . import align, appearance, cohesion, escape
    from . import joint_refine as joint

    rows, vias = source["lines"], source["vias"]
    index = align._Plan(rows, vias, data, frame)
    guard, _ = escape.protected_nets(rows, data, plan)
    allowed = {
        k: row for k, row in joint._work(rows, data, plan).items() if k not in guard
    }
    old = cohesion.measure(rows, vias, frame)
    spans = joint._pairs(rows, frame)
    offers = []
    for i in index.eligible:
        for edits, info in _balanced(index, i, allowed):
            after = joint._apply(rows, edits)
            gain = joint._delta(old, cohesion.measure(after, vias, frame))
            if min(gain) < 0 or not appearance.material(frame, 0, *gain):
                continue
            new = joint._pairs(after, frame)
            target = {info["net"], info["neighbour"]}
            if any(new[k] + 1e-5 < v for k, v in spans.items()):
                continue
            if any(
                v > spans[k] + 1e-5 and set(k[2:]) != target for k, v in new.items()
            ):
                continue
            if not any(
                v > spans[k] + 1e-5 and set(k[2:]) == target for k, v in new.items()
            ):
                continue
            candidate = {"lines": after, "vias": vias}
            if not appearance.compare(source, candidate, data, frame)["passed"]:
                continue
            rank = (
                gain[2],
                gain[1],
                info["old_imbalance_mm"] - info["new_imbalance_mm"],
                info["pitch_mm"],
                gain[0],
            )
            offers.append((rank, [info], candidate))
    offers.sort(key=lambda item: item[0], reverse=True)
    return offers[:18], {
        "protected": sorted(guard),
        "offers": len(offers),
        "profiles": min(18, len(offers)),
    }
