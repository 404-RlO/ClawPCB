"""Simultaneous equal-pitch registration of parallel three-segment runs."""

from collections import defaultdict
from itertools import pairwise
from math import dist, hypot

import shapely as sh

from .align import _coordinates, _dot, _shift
from .cohesion import measure
from .lanes import family, protected, simple
from .simplify import _chains, _direction, _point, _Scene


def _groups(rows, scene, blocked, groups):
    fixed, _ = scene.anchors(rows)
    families = defaultdict(list)
    for ids, path, _, _ in _chains(rows, fixed):
        for j in range(len(path) - 3):
            a, b, c, d = part = path[j : j + 4]
            h, m, r = vec = tuple(_direction(x, y) for x, y in pairwise(part))
            i = ids[j + 1]
            net, _, _, layer, w = rows[i]
            if any(rows[k][-1] != w for k in ids[j : j + 3]):
                continue
            if (
                net in blocked
                or r == m
                or h == m
                or _dot(m, r) != 1
                or _dot(h, m) != 1
                or not simple(part)
            ):
                continue
            axis, offset, lo, hi = _coordinates(b, c)
            if hi - lo < 3:
                continue
            key = (groups.get(net, family(net)), layer, w, axis)
            families[key].append(
                (offset, lo, hi, tuple(ids[j : j + 3]), part, vec, net)
            )
    for key, items in families.items():
        pitch = key[2] + scene.frame["clearance"]
        items.sort()
        for length in range(min(len(items), 8), 2, -1):
            for i in range(len(items) - length + 1):
                run = items[i : i + length]
                if len({x[-1] for x in run}) < length:
                    continue
                if (
                    all(
                        abs(y[0] - x[0] - (run[1][0] - run[0][0])) < 0.01
                        for x, y in pairwise(run)
                    )
                    and run[1][0] - run[0][0] < 1.95 * pitch
                ):
                    continue
                if any(y[0] - x[0] > 7 * pitch for x, y in pairwise(run)):
                    continue
                if min(x[2] for x in run) - max(x[1] for x in run) < max(2, pitch * 5):
                    continue
                yield key, run


def _fit(run, axis, pitch):
    # Legal origins are the intersection of the displacement intervals
    # from all fixed leads. S bends preserve length. Other turns may change it.
    lower, upper = -1e8, 1e8
    origins = []
    slopes = []
    for i, (offset, _, _, ids, (a, b, c, d), (h, m, r), net) in enumerate(run):
        slope = (axis[0] * h[1] - axis[1] * h[0]) / hypot(*axis)
        origin = offset - i * pitch
        span = hypot(*h)
        if h == r:
            bounds = sorted(
                [
                    origin + slope * (0.402 - dist(a, b)) / span,
                    origin + slope * (dist(c, d) - 0.402) / span,
                ]
            )
        else:
            lo = (0.402 - min(dist(a, b), dist(c, d))) / span
            hi = (dist(b, c) - 0.402) / hypot(h[0] + r[0], h[1] + r[1])
            bounds = sorted([origin + slope * lo, origin + slope * hi])
        lower = max(lower, bounds[0], origin - 4 * pitch)
        upper = min(upper, bounds[1], origin + 4 * pitch)
        if lower > upper:
            return
        origins.append(origin)
        slopes.append(slope)
    seen = set()
    for target in (
        sum(origins) / len(run),
        (lower + upper) / 2,
        *origins,
        lower,
        upper,
    ):
        target = max(lower, min(upper, target))
        if round(target, 5) in seen:
            continue
        seen.add(round(target, 5))
        trial = []
        for origin, slope, (_, _, _, ids, path, v, net) in zip(origins, slopes, run):
            part = _shift(path, v, (target - origin) / slope)
            if not simple(part) or min(dist(a, b) for a, b in pairwise(part)) < 0.4:
                break
            trial.append((ids, net, part))
        else:
            yield trial


def register(lines, vias, data, frame):
    blocked = protected(lines, data)
    groups = {n: i for i, g in enumerate(data.get("alignment_groups", ())) for n in g}
    rows = [(n, _point(x, y), _point(u, v), l, w) for n, x, y, u, v, l, w in lines]
    scene = _Scene(data, frame, vias, rows)
    out = list(lines)
    trace = []
    used = set()
    for (_, side, width, axis), run in sorted(
        _groups(rows, scene, blocked, groups), key=lambda pair: -len(pair[1])
    ):
        indices = {j for x in run for j in x[3]}
        if used & indices:
            continue
        # Swap the entire group atomically. Test against the remaining
        # board and each new sibling, never against a sibling's old center.
        local = [r for i, r in enumerate(out) if r[5] == side and i not in indices]

        def metrics(added):
            return measure(local + added, vias, frame)

        base = metrics([out[i] for i in indices])
        p = frame["clearance"] + width
        obstacle = _Scene(
            data,
            frame,
            vias,
            [(n, (x, y), (a, b), l, w) for n, x, y, a, b, l, w in local],
        )
        best = None
        for pitch in sorted(
            {
                round(v, 5)
                for v in [p * 1.25, p * 1.55, p * 1.82]
                + [
                    b[0] - a[0]
                    for a, b in pairwise(run)
                    if 1.08 * p <= b[0] - a[0] <= 1.94 * p
                ]
            }
        ):
            for trial in _fit(run, axis, pitch):
                shapes = []
                replacements = {}
                for ids, net, path in trial:
                    if not obstacle.clear(net, side, width, path):
                        break
                    shape = sh.LineString(path)
                    if any(shape.distance(g) < p + 0.006 for g in shapes):
                        break
                    shapes.append(shape)
                    for j, (a, b) in zip(ids, pairwise(path)):
                        replacements[j] = [net, *a, *b, side, width]
                else:
                    cand = metrics(list(replacements.values()))
                    delta = [
                        cand[k] - base[k]
                        for k in ("paired_mm", "uniform_mm", "corners")
                    ]
                    if (
                        min(delta) < -1e-5
                        or max(delta) < 0.1
                        or cand["total_mm"] - base["total_mm"]
                        > base["total_mm"] * 0.001
                    ):
                        continue
                    score = delta[0] + 1.3 * delta[1] + 5 * delta[2]
                    if not best or score > best[0]:
                        best = (score, replacements, pitch, delta)
        if best:
            score, updates, pitch, delta = best
            for j, value in updates.items():
                out[j] = value
            used.update(indices)
            trace.append(
                dict(layer=side, nets=[x[-1] for x in run], pitch=pitch, gain=delta)
            )
    return out, trace
