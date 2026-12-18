"""Channel search on an octilinear arrangement, driven by neighboring live copper.

Each guide supplies a normal offset. Intersections of 45-degree escape rays
with the guide define exact entry and exit vertices. No snap to a board-specific
template and no motion of junctions, vias, terminal coordinates or layers.
"""

import re
from collections import defaultdict
from itertools import chain, pairwise
from math import dist, hypot

import shapely as sh

from .align import _guards
from .cohesion import measure
from .simplify import _chains, _cost, _direction, _point, _Scene

DIRS = ((1, 0), (0, 1), (1, 1), (1, -1))
TOL = 1e-5


def family(n):
    return re.sub(r"\d+", "#", n.upper())


def protected(lines, data):
    names = {r[0] for r in lines}
    block = _guards(names, data)
    for n in names:
        if re.search(
            r"ADC|DAC|TEMP|NTC|RF_|ANTENNA|AUDIO|MCLK|ANALOG|RESET|RSENSE|_\+|_-|~\{",
            n.upper(),
        ):
            block.add(n)
    return block


def axis(a, b):
    x, y = _direction(a, b)
    if x and y and abs(abs(a[0] - b[0]) - abs(a[1] - b[1])) > TOL:
        return None
    if x < 0 or (not x and y < 0):
        return -x, -y
    return x, y


def project(p, d):
    x, y = p
    u, v = d
    return (x * u + y * v, y * u - x * v)


def point(s, t, d):
    u, v = d
    k = u * u + v * v
    return _point((s * u - t * v) / k, (s * v + t * u) / k)


def weight(a, b, groups):
    if a == b:
        return 0
    if a in groups or b in groups:
        return 1.0 if groups.get(a) == groups.get(b) else 0
    if all(re.search(r"(?:^|[_/])(?:TX|RX)(?:D?\d*)?$", n.upper()) for n in (a, b)):
        return 0.8
    if family(a) == family(b):
        return 1.0
    if re.sub("[0-9.]", "", a) == re.sub("[0-9.]", "", b):
        return 0.9

    # Only members of the same named interface or explicitly related ports.
    def tokens(n):
        return set(re.findall("[A-Z]{2,}", n.upper())) - {
            "IN",
            "OUT",
            "NET",
            "READ",
            "GEN",
        }

    if tokens(a) & tokens(b):
        return 0.8
    if re.sub(r"[0-9/_]", "", a.upper()) in ("RX", "TX") and re.sub(
        r"[0-9/_]", "", b.upper()
    ) in ("RX", "TX"):
        return 0.75
    return 0


def _tracks(rows, side, net, block, groups):
    by = defaultdict(list)
    allowed = {}
    for name, a, b, l, w in rows:
        if l != side or name == net or name in block or dist(a, b) < 1:
            continue
        if name not in allowed:
            allowed[name] = weight(net, name, groups)
        if not allowed[name]:
            continue
        d = axis(a, b)
        if d not in DIRS:
            continue
        x, t = project(a, d)
        y, _ = project(b, d)
        by[d].append((min(x, y), max(x, y), t, name, allowed[name]))
    return by


def score(a, b, by, pitch, nominal):
    d = axis(a, b)
    if d not in by:
        return 0.0
    k = hypot(*d)
    x, t = project(a, d)
    y, _ = project(b, d)
    lo, hi = sorted((x, y))
    total = 0
    for u, v, offset, other, scale in by[d]:
        gap = abs(offset - t) / k
        if nominal - 1e-5 <= gap <= nominal * 2 + 1e-5:
            overlap = (min(hi, v) - max(lo, u)) / k
            if overlap >= max(1.0, 3 * gap) - TOL:
                total += (
                    scale
                    * overlap
                    * (0.66 + 0.34 * max(0.0, 1 - abs(gap - pitch) / (0.28 * pitch)))
                )
    return total


def candidates(a, b, by, pitch, nominal, max_shift):
    # One common channel. Vary entry/exit directions and the lane datum.
    for d, runs in by.items():
        x, f = project(a, d)
        y, g = project(b, d)
        k = hypot(*d)
        if abs(x - y) < max(2, 4 * pitch) * k:
            continue
        sign = 1 if y > x else -1
        l, h = sorted((x, y))
        offsets = set()
        for u, v, mid, other, _ in runs:
            if min(h, v) - max(l, u) < max(1.8, 4 * pitch) * k:
                continue
            if mid < min(f, g) - k * max_shift or mid > max(f, g) + k * max_shift:
                continue
            for direction in (-1, 1):
                offsets.add(round(mid + direction * pitch * k, 6))
            # Expand an existing pair with exactly its existing lane pitch.
            for uu, vv, mm, who, _ in runs:
                if who == other or min(vv, v, h) - max(uu, u, l) < 1.5 * k:
                    continue
                if nominal * 1.05 < abs(mm - mid) / k < nominal * 1.95:
                    offsets.add(round(mid * 2 - mm, 6))
                if nominal * 2.1 < abs(mm - mid) / k < nominal * 3.8:
                    offsets.add(round((mid + mm) / 2, 6))
        for t in sorted(offsets):
            u = x + abs(t - f) * sign
            v = y - abs(t - g) * sign
            if sign * (v - u) < k * 1.6:
                continue
            start = point(u, t, d)
            end = point(v, t, d)
            if dist(a, start) < TOL:
                start = a
            if dist(b, end) < TOL:
                end = b
            mid = [start, end]
            yield ([a] if a != start else []) + mid + ([b] if b != end else [])
            # Alternatively depart perpendicular to the trunk, rounding the
            # corner through a short diagonal, avoiding tiny right-angle jogs.
            for left in (True, False):
                span = abs(f - t if left else g - t)
                cut = min(span / 2, k * 0.9)
                if cut < 0.45 * k:
                    continue
                if left:
                    yield [
                        a,
                        point(x, t + (cut if f > t else -cut), d),
                        point(x + sign * cut, t, d),
                        end,
                    ] + ([b] if end != b else [])
                else:
                    yield ([a] if a != start else []) + [
                        start,
                        point(y - sign * cut, t, d),
                        point(y, t + (cut if g > t else -cut), d),
                        b,
                    ]


def _elbows(by):
    """Paired 45-degree turns from a continuous neighboring signal."""
    links = defaultdict(list)
    for d, runs in by.items():
        for l, h, t, n, _ in runs:
            if h - l < 1.5 * hypot(*d):
                continue
            a, b = point(l, t, d), point(h, t, d)
            links[n, a].append((d, 1))
            links[n, b].append((d, -1))
    for (_, o), edges in links.items():
        if len(edges) != 2:
            continue
        for (a, i), (b, j) in (edges, edges[::-1]):
            d = (-a[0] * i, -a[1] * i)
            e = (b[0] * j, b[1] * j)
            if d[0] * e[0] + d[1] * e[1] != 1:
                continue
            yield (o, d, e)


def _join(a, o, d):
    # Ray to the shifted guide. Entry turns by exactly 45 degrees.
    t, s = project((a[0] - o[0], a[1] - o[1]), d)
    if t + abs(s) >= -1.3 * hypot(*d):
        return
    if abs(s) < TOL:
        return [a]
    x, y = point(t + abs(s), 0, d)
    return [a, _point(x + o[0], y + o[1])]


def _corners(a, b, elbows, pitch):
    for o, d, e in elbows:
        if dist(o, a) + dist(o, b) > dist(a, b) * 1.38 + 2:
            continue
        for h in (pitch, -pitch):
            u, v = d
            x, y = e
            # miter intersection at equal Euclidean distance to both rays
            cross = u * y - v * x
            if not cross:
                continue
            k = h * hypot(*d)
            j = h * hypot(*e)
            z = _point(o[0] + (x * k - u * j) / cross, o[1] + (y * k - v * j) / cross)
            left = _join(a, z, d)
            if not left:
                continue
            right = _join(b, z, (-x, -y))
            if right:
                yield left + [z] + right[::-1]


def simple(path):
    prev = None
    for a, b in pairwise(path):
        u, v = abs(a[0] - b[0]), abs(a[1] - b[1])
        if (min(u, v) > 0.0000004 and abs(u - v) > 0.0000004) or max(u, v) < 0.001:
            return False
        d = _direction(a, b)
        if prev and (d == prev or d[0] * prev[0] + d[1] * prev[1] <= 0):
            return False
        prev = d
    return True


def _splice(a, b, by, pitch, nominal):
    """Keep a fixed fanout and collect only the unobstructed common span."""
    d = axis(a, b)
    if d not in by:
        return
    x, t = project(a, d)
    y, _ = project(b, d)
    k = hypot(*d)
    if abs(x - y) / k < 12:
        return
    lo, hi = sorted((x, y))
    for u, v, off, n, _ in by[d]:
        start = max(lo, u)
        end = min(hi, v)
        shift = abs(t - off) - pitch * k
        if shift < 0.3 * k or shift > 5 * k or end - start < max(4 * shift, 8 * k):
            continue
        offset = off + (pitch * k if t > off else -pitch * k)
        for margin in (1.0, 2.5, 4.5, 7.0):
            l = max(lo + shift, start + margin * k)
            h = min(hi - shift, end - margin * k)
            if h - l < max(4 * shift, k * 6):
                continue
            for left, right in ((l, h), (lo + shift, h), (l, hi - shift)):
                q = [
                    point(a, b, d)
                    for a, b in (
                        (lo, t),
                        (left - shift, t),
                        (left, offset),
                        (right, offset),
                        (right + shift, t),
                        (hi, t),
                    )
                ]
                q = [p for i, p in enumerate(q) if not i or dist(q[i - 1], p) > 0.0001]
                if x > y:
                    q.reverse()
                q[0] = a
                q[-1] = b
                yield q


def search(
    lines,
    vias,
    data,
    frame,
    *,
    factor=1.47,
    reverse=False,
    steps=2,
    relax=True,
    splice=False,
):
    """Re-search fixed-terminal subpaths; return a candidate, never an approval."""
    blocked = protected(lines, data)
    groups = {n: i for i, g in enumerate(data.get("alignment_groups", [])) for n in g}
    nominal = frame["width"] + frame["clearance"]
    pitch = round(nominal * factor, 4)
    base = measure(lines, vias, frame)
    length_left = base["total_mm"] * 0.0045 if relax else 0.0
    bends_left = 0
    init_len = base["total_mm"]
    delta_diag = init_len * 0.003 if relax else 0.0
    trace = []
    for step in range(steps):
        rows = [(n, _point(x, y), _point(u, v), l, w) for n, x, y, u, v, l, w in lines]
        scene = _Scene(data, frame, vias, rows)
        fixed, terminals = scene.anchors(rows)
        chains = []
        for ids, p, lock_a, lock_b in _chains(rows, fixed):
            n, _, _, l, w = rows[ids[0]]
            if n in blocked or any(rows[ix][4] != w for ix in ids):
                continue
            size = sum(dist(a, b) for a, b in pairwise(p))
            if size >= 3:
                chains.append((size, ids, p, lock_a, lock_b))
        output = [[v] for v in lines]
        dirty = False
        for size, ids, p, lock_a, lock_b in sorted(
            chains, reverse=(reverse == (step % 2 == 0))
        ):
            n, _, _, l, w = rows[ids[0]]
            if (n, l, p[0]) in terminals:
                lock_a = False
            if (n, l, p[-1]) in terminals:
                lock_b = False
            by = _tracks(
                (
                    q
                    for segs in output
                    for r in segs
                    for q in [(r[0], (r[1], r[2]), (r[3], r[4]), r[5], r[6])]
                ),
                l,
                n,
                blocked,
                groups,
            )
            if not by:
                continue
            elbows = list(_elbows(by))
            old = _cost(p, terminals, n, l)
            best = []
            seen = set()
            for i in range(len(p) - 1):
                for j in range(i + 1 if splice else i + 2, min(i + 9, len(p))):
                    if dist(p[i], p[j]) < 2.4:
                        continue
                    window = p[i : j + 1]
                    old_score = sum(
                        score(a, b, by, pitch, nominal) for a, b in pairwise(window)
                    )
                    for trial in (
                        _splice(p[i], p[j], by, pitch, nominal)
                        if j == i + 1
                        else chain(
                            candidates(p[i], p[j], by, pitch, nominal, 7),
                            _corners(p[i], p[j], elbows, pitch),
                        )
                    ):
                        if len(trial) > len(window) + min(
                            4 if j == i + 1 else 2, bends_left
                        ):
                            continue
                        if not simple(p[max(0, i - 1) : i] + trial + p[j + 1 : j + 2]):
                            continue
                        if (
                            lock_a
                            and i == 0
                            and _direction(*p[:2]) != _direction(*trial[:2])
                        ):
                            continue
                        if (
                            lock_b
                            and j == len(p) - 1
                            and _direction(*p[-2:]) != _direction(*trial[-2:])
                        ):
                            continue
                        q = p[:i] + trial + p[j + 1 :]
                        if tuple(q) in seen:
                            continue
                        seen.add(tuple(q))
                        new = _cost(q, terminals, n, l)
                        if not old or not new or new[0] > old[0] or new[2] > old[2]:
                            continue
                        bends = new[1] - old[1]
                        extra = new[4] - old[4]
                        diag = new[5] - old[5]
                        if (
                            bends > min(4 if j == i + 1 else 2, bends_left)
                            or extra > min(length_left, size * 0.075) + 1e-5
                            or diag > delta_diag + 1e-5
                        ):
                            continue
                        gain = (
                            sum(
                                score(a, b, by, pitch, nominal)
                                for a, b in pairwise(trial)
                            )
                            - old_score
                        )

                        if gain < 0.6 and not (
                            gain >= -TOL and bends < 0 and extra <= 0.0
                        ):
                            continue
                        merit = gain - 1.6 * extra - 2.2 * bends - 0.16 * diag
                        if merit < 1:
                            continue
                        best.append((merit, q, trial, bends, extra, diag, gain))
            for merit, q, trial, bends, extra, diag, gain in sorted(best, reverse=True):
                if not scene.clear(n, l, w, trial) or not sh.LineString(q).is_simple:
                    continue
                newlines = [[n, *a, *b, l, w] for a, b in pairwise(q)]
                previous = [output[ix] for ix in ids]
                for ix in ids:
                    output[ix] = []
                output[ids[0]] = newlines
                changed = measure(
                    [line for group in output for line in group], vias, frame
                )
                if any(
                    changed[k] + 1e-5 < base[k]
                    for k in ("paired_mm", "uniform_mm", "corners")
                ):
                    for ix, part in zip(ids, previous):
                        output[ix] = part
                    continue
                scene.record(q, n, l, w)
                base = changed
                trace.append(dict(net=n, layer=l, old=p, new=q, score=changed))
                length_left -= extra
                bends_left -= bends
                delta_diag -= diag
                dirty = True
                break
        lines = [line for group in output for line in group]
        if not dirty:
            break
    return lines, trace
