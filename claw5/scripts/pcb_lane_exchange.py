"""Coordinate parallel trunks sharing a channel. All board coordinates are mm.

A terminal stays on its original via annulus. Translate elbows along their
approaches, preserving tangents. A displaced neighbour may yield space, but
all affected chains must be legal together before the exchange is published.
"""

import argparse
from itertools import pairwise
from math import copysign, dist, sqrt
from pathlib import Path
import json

import shapely as sh

if __package__:
    from .pcb_sweep import chains, cost, line
    from .pcb_channels import alignment, lost_pairs
else:
    from pcb_sweep import chains, cost, line
    from pcb_channels import alignment, lost_pairs


def translate(chain, index, axis, amount):
    """Solve both end constraints of a trunk without changing any headings."""
    path, start, end = chain
    if amount == 0:
        # One side may already be fixed at pads. Keep it in the joint
        # clearance check without imposing movable-via constraints on it.
        return path
    side = 1 - axis
    points = [e[3] for e in path] + [path[-1][4]]
    width = path[index][5]

    def shift(i, vector):
        return tuple(round(x + y, 6) for x, y in zip(points[i], vector))

    for i, direction, anchor in ((index, -1, start), (index + 1, 1, end)):
        j = i + direction
        if not 0 <= j < len(points):
            if anchor[0] != "via":
                return
            delta = [0.0, 0.0]
            delta[side] = amount
            q = shift(i, delta)
            disc = anchor[1]
            if dist(q, disc.centroid.coords[0]) > 0.4 * width + 1e-7 or not disc.covers(
                sh.Point(q).buffer(width / 2)
            ):
                return
            points[i] = q
            continue
        edge = path[min(i, j)]
        # Translate a short chamfer as a unit when it meets a perpendicular lead.
        corner = (
            0 <= j + direction < len(points)
            and not path[min(j, j + direction)][-1]
            and abs(points[j][axis] - points[j + direction][axis]) < 1e-6
        )
        if edge[-1] or corner:
            j += direction
        if not 0 <= j < len(points):
            return
        k = j - direction
        if path[min(j, k)][-1]:
            return
        span = points[j][side] - points[k][side]
        if abs(span) < 1e-6 or (span - amount) * span <= 0:
            return
        delta = [amount * (b - a) / span for a, b in zip(points[k], points[j])]
        # For an offset between two parallel runs, pay for extra diagonal
        # length out of the outside tail, keeping the shared interval intact.
        if (
            k == i
            and 0 <= j + direction < len(points)
            and not path[min(j, j + direction)][-1]
            and abs(points[j][side] - points[j + direction][side]) < 1e-6
            and delta[axis] * (points[j][axis] - points[i][axis]) < 0
        ):
            tail = [0.0, 0.0]
            tail[axis] = -delta[axis]
            if (points[j + direction][axis] - points[j][axis] - tail[axis]) * (
                points[j + direction][axis] - points[j][axis]
            ) <= 0:
                return
            points[j] = shift(j, tail)
            delta[axis] = 0.0
        for m in range(i, j, direction):
            points[m] = shift(m, delta)
    result = []
    for e, (a, b) in zip(path, pairwise(points)):
        if dist(a, b) + 1e-6 < min(0.4, dist(e[3], e[4])):
            return
        result.append((*e[:3], a, b, *e[5:]))
    if cost(result) is None:
        return
    return result


def landings(path, start, end):
    """Shorten a diagonal approach using the radial freedom within the via.

    An axial escape can slide sideways without changing the junction at the
    opposite end of the diagonal. Keep the same straight headings and pitch.
    """
    if len(path) < 2:
        return
    for flip, anchor in ((False, start), (True, end)):
        if anchor[0] != "via":
            continue
        e, f = (path[-1], path[-2]) if flip else (path[0], path[1])
        if e[-1] or f[-1]:
            continue
        a, b, c = (e[4], e[3], f[3]) if flip else (e[3], e[4], f[4])
        w = e[5]
        first_diagonal = min(abs(p - q) for p, q in zip(a, b)) > 1e-6
        if first_diagonal:
            a, c = c, a
        axis = int(abs(a[0] - b[0]) < 1e-6)
        side = 1 - axis
        x, y = c[side] - b[side], c[axis] - b[axis]
        if (
            abs(a[side] - b[side]) > 1e-6
            or abs(abs(x) - abs(y)) > 1e-6
            or abs(x) < 1e-6
        ):
            continue
        center = anchor[1].centroid.coords[0]
        room = min(0.4 * w, abs(x) - max(0.4, w) / sqrt(2))
        if room < 0.01:
            continue
        u, v = list(a), list(b)
        if first_diagonal:
            c = list(c)
            c[side] = round(c[side] - copysign(room, x), 6)
        else:
            u[side] = round(a[side] + copysign(room, x), 6)
            v[side] = round(b[side] + copysign(room, x), 6)
        v[axis] = round(b[axis] + copysign(room, y), 6)
        contact = c if first_diagonal else u
        if (
            dist(contact, center) > 0.4 * w + 1e-6
            or not anchor[1].covers(sh.Point(contact).buffer(w * 0.93))
            or dist(u, v) < 0.4 - 1e-6
            or (u[axis] - v[axis]) * (a[axis] - b[axis]) <= 0
        ):
            continue
        if first_diagonal:
            c, u = u, c
        u, v, c = tuple(u), tuple(v), tuple(c)
        changed = path.copy()
        if flip:
            changed[-2:] = [(*f[:3], c, v, w, 0), (*e[:3], v, u, w, 0)]
        else:
            changed[:2] = [(*e[:3], u, v, w, 0), (*f[:3], v, c, w, 0)]
        if cost(changed) and cost(changed)[1] < cost(path)[1] - 1e-6:
            yield changed


def exchange(
    edges,
    objects,
    fixed,
    bundle,
    plan,
    *,
    shift=0.0,
    gap=0.182,
    via_gap=0.212,
    unit=0.1,
    depth=3,
    settle=True,
):
    """Search ordered bundles in electrical / congestion order, with atomic rollback."""
    pitch = bundle["spacing"] * unit
    labels = {int(k): v for k, v in bundle["names"].items()}

    def measure(changes):
        return alignment(
            bundle,
            [
                (n, l, (a[0] - shift, a[1]), (b[0] - shift, b[1]))
                for k, n, l, a, b, w, r in (changes.get(e[0], e) for e in edges)
                if not r
            ],
            unit,
        )

    base = measure({})
    stock = list(chains(edges, objects))
    owner = {e[0]: i for i, (path, _, _) in enumerate(stock) for e in path}
    cells = list(objects) + [
        (e[1], e[2], "wire", line(e).buffer(e[5] / 2)) for e in edges
    ]
    tree = sh.STRtree([o[3] for o in cells])
    allowed = {
        n for n, r in plan["nets"].items() if r["kind"] in ("signal", "control")
    } - set(fixed)
    steps = [
        unit * f for f in (0.25, 0.5, 0.75, 1.0, 1.25, 1.5, 1.75, 2.0, 2.5, 3.0, 4.0)
    ]

    def legal(routes):
        wires = {}
        for i, route in routes.items():
            _, n, l, _, _, w, _ = route[0]
            shape = sh.LineString([p for e in route for p in line(e).coords])
            if not shape.is_simple:
                return -1
            for k in tree.query(
                shape, predicate="dwithin", distance=w / 2 + max(gap, via_gap)
            ):
                net, layer, kind, geo = cells[k]
                if l != layer:
                    continue
                other = (
                    None if k < len(objects) else owner.get(edges[k - len(objects)][0])
                )
                if other in routes:
                    continue
                if n == net:
                    # Retain only previously attached end objects.
                    if kind in ("pad", "via") and any(
                        geo.covers(sh.Point(p)) for p in (route[0][3], route[-1][4])
                    ):
                        continue
                    if shape.distance(geo) < w / 2 - 1e-6:
                        return -1
                    continue
                separation = via_gap if kind in ("edge", "via", "hole") else gap
                if kind == "reserve":
                    # The keepout already includes the specified buffer. Do not
                    # approach an existing tight section any closer.
                    prior = min(line(e).distance(geo) for e in stock[i][0])
                    separation = max(0.001, min(separation, prior - w / 2))
                if shape.distance(geo) < w / 2 + separation - 1e-6:
                    return other if other is not None else -1
            for layer, prev, radius in wires.values():
                if layer == l and shape.distance(prev) < w / 2 + radius + gap - 1e-6:
                    return -1
            wires[i] = (l, shape, w / 2)
        return None

    def yield_space(routes, axis):
        conflict = legal(routes)
        if conflict is None:
            yield routes
            return
        if conflict < 0 or len(routes) >= depth:
            return
        other = stock[conflict][0]
        if other[0][1] not in allowed:
            return
        for j, e in enumerate(other):
            if (
                e[-1]
                or abs(e[3][1 - axis] - e[4][1 - axis]) > 1e-6
                or dist(e[3], e[4]) < 2 * pitch
            ):
                continue
            for d in steps:
                for sign in (-1, 1):
                    candidate = translate(stock[conflict], j, axis, sign * d)
                    if candidate:
                        yield from yield_space({**routes, conflict: candidate}, axis)

    def trunks(net, axis):
        for i, (path, _, _) in enumerate(stock):
            if path[0][1] != net:
                continue
            for j, e in enumerate(path):
                if not e[-1] and abs(e[3][1 - axis] - e[4][1 - axis]) < 1e-6:
                    yield i, j, e

    best, score = {}, None

    def rank(band):
        return max(plan["nets"][labels[t["id"]]]["priority"] for t in band["lanes"])

    for band in sorted(bundle["bundles"], key=rank, reverse=True):
        axis = band["axis"]
        side = 1 - axis
        for u, v in pairwise(labels[t["id"]] for t in band["lanes"]):
            if u not in allowed or v not in allowed:
                continue
            for i, j, a in trunks(u, axis):
                for m, k, b in trunks(v, axis):
                    if a[2] != b[2]:
                        continue
                    lo, hi = sorted([a[3][axis], a[4][axis]])
                    x, y = sorted([b[3][axis], b[4][axis]])
                    off = shift if axis == 0 else 0
                    span = min(hi, y, band["end"] * unit + off) - max(
                        lo, x, band["start"] * unit + off
                    )
                    diff = b[3][side] - a[3][side]
                    if span < 1 or not 0 < diff < pitch - 1e-6:
                        continue
                    need = round(pitch - diff, 6)
                    for amount in sorted(
                        {0, need, need / 2, *(s for s in steps if s < need)}
                    ):
                        pa = translate(stock[i], j, axis, -amount)
                        pb = translate(stock[m], k, axis, need - amount)
                        if not pa or not pb:
                            continue
                        for routes in yield_space({i: pa, m: pb}, axis):
                            changed = {
                                e[0]: e for path in routes.values() for e in path
                            }
                            now = measure(changed)
                            if (
                                lost_pairs(base, now)
                                or now["ordered"] <= base["ordered"]
                            ):
                                continue
                            delta = sum(
                                cost(t)[1] - cost(stock[q][0])[1]
                                for q, t in routes.items()
                            )
                            key = (
                                -now["ordered"],
                                now["tight"],
                                len(routes),
                                round(delta, 5),
                                sum(
                                    dist(e[3], f[3]) + dist(e[4], f[4])
                                    for q, t in routes.items()
                                    for e, f in zip(t, stock[q][0])
                                ),
                            )
                            if score is None or key < score:
                                best, score = routes, key
    if best and settle:
        # Only reconsider escapes in the affected modules. All previous lanes
        # and the complete committed obstacle set remain in the transaction.
        nets = plan["nets"]
        modules = {m for t in best.values() for m in nets[t[0][1]]["modules"]}
        narrow = min(e[5] for e in edges)
        current = measure({e[0]: e for t in best.values() for e in t})
        for i, (path, start, end) in enumerate(stock):
            name = path[0][1]
            if (
                name not in allowed
                or path[0][5] > narrow + 1e-6
                or not modules.intersection(nets[name]["modules"])
            ):
                continue
            for a, b in ((start, ("fixed", None)), (("fixed", None), end)):
                for trial in landings(best.get(i, path), a, b):
                    group = {**best, i: trial}
                    if legal(group) is not None:
                        continue
                    now = measure({e[0]: e for t in group.values() for e in t})
                    if not lost_pairs(current, now):
                        best, current = group, now
                        break
    return {
        path[0][0]: dict(ids=[e[0] for e in path], route=path) for path in best.values()
    }


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "problem",
        type=Path,
        help="edges, objects (geometry as WKT), fixed, bundle and plan",
    )
    a = cli.parse_args()
    data = json.loads(a.problem.read_bytes())
    data["objects"] = [(n, l, k, sh.from_wkt(wkt)) for n, l, k, wkt in data["objects"]]
    data["edges"] = [
        (k, n, l, tuple(a), tuple(b), w, r) for k, n, l, a, b, w, r in data["edges"]
    ]
    print(json.dumps(exchange(**data)))
