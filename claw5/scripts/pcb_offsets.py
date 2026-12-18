"""Align long offsets between parallel trunks. All coordinates in mm."""

from itertools import pairwise
from math import dist

import shapely as sh

if __package__:
    from .pcb_sweep import chains, line
else:
    from pcb_sweep import chains, line


def variants(p, a, b, q, width):
    """Substitute a short crossbar with two symmetric 45 degree exits."""
    axis = 0 if abs(a[1] - p[1]) < 1e-6 else 1
    side = 1 - axis
    if abs(a[side] - p[side]) > 1e-6 or abs(q[side] - b[side]) > 1e-6:
        return
    dx = b[axis] - a[axis]
    dy = b[side] - a[side]
    span = abs(dx)
    if span < 1.2 or abs(span - abs(dy)) > 1e-6:
        return
    if (a[axis] - p[axis]) * dx <= 0 or (q[axis] - b[axis]) * dx <= 0:
        return
    # Preserve both headings, endpoints and minimum straight lengths.
    for cut in sorted({max(0.3, 1.25 * width), 0.4, 0.5, 0.6}):
        if span - 2 * cut < max(0.4, width) - 1e-6:
            continue
        for fraction in (
            0.5,
            0.375,
            0.625,
            0.25,
            0.75,
            0.125,
            0.875,
            0,
            1,
            -0.25,
            1.25,
            -0.5,
            1.5,
            -1,
            2,
        ):

            def pt(u, v):
                s = round(a[axis] + dx * u, 6)
                t = round(a[side] + dy * v, 6)
                return (t, s) if axis else (s, t)

            t = cut / span
            start = (1 - 2 * t) * fraction
            seq = [
                p,
                pt(start, 0),
                pt(start + t, t),
                pt(start + t, 1 - t),
                pt(start + 2 * t, 1),
                q,
            ]
            if (seq[1][axis] - p[axis]) * dx <= 0 or (
                q[axis] - seq[-2][axis]
            ) * dx <= 0:
                continue
            if min(dist(x, y) for x, y in pairwise(seq)) >= 0.39999:
                yield seq


def _options(path, anchor, u, v, w):
    p, q = u[3], w[4]
    _, _, _, a, b, width, _ = v
    for seq in variants(p, a, b, q, width):
        # A long diagonal via departure can share the new trunk.
        if u is path[1] and anchor[0] == "via" and not path[0][-1]:
            start = path[0][3]
            dx, dy = p[0] - start[0], p[1] - start[1]
            if abs(abs(dx) - abs(dy)) < 1e-6 and abs(dx) > 1.2:
                axis = 0 if abs(a[1] - b[1]) < 1e-6 else 1
                if (p[axis] - start[axis]) * (a[axis] - p[axis]) > 0:
                    for cut in (0.35, 0.5, 0.65):
                        t = cut / abs(dx)
                        x, y = list(start), list(p)
                        x[1 - axis] = round(
                            p[1 - axis] + (start[1 - axis] - p[1 - axis]) * t,
                            6,
                        )
                        y[axis] = round(start[axis] + (p[axis] - start[axis]) * t, 6)
                        if (seq[1][axis] - y[axis]) * (b[axis] - a[axis]) > 0 and dist(
                            y, seq[1]
                        ) >= 0.4:
                            yield [start, tuple(x), tuple(y), *seq[1:]]
        yield seq


def align_offsets(edges, objects, fixed, layer, *, gap=0.182, via_gap=0.212):
    """Reserve original copper and committed proposals. Never move a branch or tap."""
    items = list(objects) + [
        (e[1], e[2], "wire", line(e).buffer(e[5] / 2)) for e in edges
    ]
    tree = sh.STRtree([t[3] for t in items])

    def clear(wire, seq, r, ids, n, l):
        for i in tree.query(
            wire,
            predicate="dwithin",
            distance=r + max(gap, via_gap) + 0.001,
        ):
            m, side, kind, g = items[i]
            if side != l or (i >= len(objects) and edges[i - len(objects)][0] in ids):
                continue
            if m != n:
                if (
                    wire.distance(g)
                    < r + (via_gap if kind in ("edge", "hole", "via") else gap) + 0.0001
                ):
                    return False
            elif wire.distance(g) < r - 0.0001 and (
                g.distance(sh.LineString(seq[1:-1])) < r
                or min(g.distance(sh.Point(x)) for x in (seq[0], seq[-1])) > r
            ):
                return False
        return True

    result = {}
    used = set()
    new = []
    for path, anchor, _ in chains(edges, objects):
        for u, v, w in zip(path, path[1:], path[2:]):
            k, n, l, _, _, width, _ = v
            ids = {u[0], k, w[0]}
            if l != layer or n in fixed or ids & used or any(e[-1] for e in (u, v, w)):
                continue
            p = u[3]

            original = ids.copy()
            for seq in _options(path, anchor, u, v, w):
                ids = original | {path[0][0]} if seq[0] != p else original
                wire = sh.LineString(seq)
                r = width / 2
                if any(wire.distance(g) < r + gap for g in new):
                    continue

                if not clear(wire, seq, r, ids, n, l):
                    continue
                result[k] = {
                    "ids": sorted(ids),
                    "route": [("", n, l, x, y, width, 0) for x, y in pairwise(seq)],
                }
                used.update(ids)
                new.append(wire.buffer(r))
                break
    return result
