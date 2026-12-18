"""Open a return-plane channel between a signal via and a neighbouring trunk."""

from math import dist

import shapely as sh

if __package__:
    from .pcb_sweep import chains, line, reverse
else:
    from pcb_sweep import chains, line, reverse


def slides(path, anchor, via, radius, channel, clearance):
    """Move a tangent elbow and its trunk, keeping the via at the far end."""
    if anchor[0] != "via" or len(path) < 3:
        return
    lead, arc, trunk = path[-3:]
    _, _, _, p, q, width, r = trunk
    if r or lead[-1] or abs(arc[-1]) != 90:
        return
    axis = 0 if abs(p[1] - q[1]) < 1e-6 else 1
    side = 1 - axis
    if abs(p[side] - q[side]) > 1e-6 or abs(lead[3][axis] - lead[4][axis]) > 1e-6:
        return
    if not min(p[axis], q[axis]) < via[axis] < max(p[axis], q[axis]):
        return
    gap = abs(p[side] - via[side]) - radius - width / 2
    if gap >= channel + 2 * clearance or gap < 0:
        return
    sign = 1 if p[side] > via[side] else -1
    direction = 1 if q[axis] > p[axis] else -1
    for step in range(3, 11):
        shift = step / 10
        if gap + shift < channel + 2 * clearance:
            continue

        def shifted(point, offset):
            a = list(point)
            a[side] = round(a[side] + offset, 6)
            return tuple(a)

        t = shifted(lead[4], sign * shift)
        u = shifted(p, sign * shift)
        v = list(shifted(q, sign * shift))
        v[axis] = round(v[axis] - direction * shift, 6)
        v = tuple(v)
        if (
            direction * (v[axis] - u[axis]) < 0.4
            or (t[side] - lead[3][side]) * (lead[4][side] - lead[3][side]) <= 0
            or dist(t, lead[3]) < 0.4
        ):
            continue
        if (
            sh.LineString([u, v, q]).distance(sh.Point(via))
            < radius + width / 2 + channel + 2 * clearance
        ):
            continue
        yield [
            (*lead[:4], t, width, 0),
            (*arc[:3], t, u, width, arc[-1]),
            (*trunk[:3], u, v, width, 0),
            (*trunk[:3], v, q, width, 0),
        ]


def proposals(
    edges, objects, fixed, plane, layer, ground, *, channel=0.4, clearance=0.254
):
    """Target only contacts between the main plane and a separate return region."""
    parts = sorted(sh.get_parts(plane), key=lambda a: -a.area)
    if len(parts) < 2:
        return
    main = parts[0]
    islands = sh.union_all(parts[1:])
    vias = []
    for name, side, kind, g in objects:
        if side != layer or kind != "via" or name == ground:
            continue
        if max(main.distance(g), islands.distance(g)) > clearance + 0.05:
            continue
        vias.append(
            (name, tuple(g.centroid.coords[0]), (g.bounds[2] - g.bounds[0]) / 2)
        )
    traces = [(e[1], e[2], "wire", line(e).buffer(e[5] / 2)) for e in edges]
    items = objects + traces
    tree = sh.STRtree([o[-1] for o in items])
    for path, start, end in chains(edges, objects):
        _, net, side, _, _, width, _ = path[0]
        if side != layer or net == ground or net in fixed:
            continue
        for tr, anchor in ((path, end), (reverse(path), start)):
            for name, point, radius in vias:
                if name == net:
                    continue
                for route in slides(tr, anchor, point, radius, channel, clearance):
                    ids = [e[0] for e in tr[-3:]]
                    wire = sh.union_all([line(e) for e in route])
                    if not wire.is_simple:
                        continue
                    for j in tree.query(
                        wire, predicate="dwithin", distance=width / 2 + 0.22
                    ):
                        m, l, kind, g = items[j]
                        if l != layer or (
                            j >= len(objects) and edges[j - len(objects)][0] in ids
                        ):
                            continue
                        if m == net:
                            if (
                                wire.distance(g) < width / 2
                                and min(
                                    sh.Point(p).distance(g)
                                    for p in (route[0][3], route[-1][4])
                                )
                                > width / 2
                            ):
                                break
                        elif wire.distance(g) < width / 2 + (
                            0.212 if kind in ("edge", "hole", "via") else 0.182
                        ):
                            break
                    else:
                        yield {ids[0]: {"ids": ids, "route": route}}, point
                        break
