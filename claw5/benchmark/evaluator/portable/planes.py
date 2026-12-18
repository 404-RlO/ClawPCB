"""Discard redundant route items only on nets backed by real, filled polygons.

A fast copper graph proposes edits. It is deliberately conservative near gaps.
Every proposal still requires a new native fill, connectivity check and DRC.
"""

from collections import defaultdict
from math import hypot


def prune(route, data, connect):
    import shapely as sh

    lines = route["lines"]
    vias = route["vias"]
    removed = set()

    def geom(polys):
        return [sh.Polygon(r, h).buffer(0) for r, *h in polys if len(r) >= 3]

    for net in sorted({v["net"] for v in connect["planes"] if v["net"]}):
        parts = []
        pins = set()
        paid = {}

        def add(g, layers):
            parts.append((g, layers))
            return len(parts) - 1

        for pad in data["pads"]:
            if pad["net"] == net:
                pins.add(add(sh.union_all(geom(pad["shapes"])), pad["layers"]))
        if len(pins) < 2:
            continue
        planes = set()
        for v in connect["planes"]:
            if v["net"] == net:
                for g in geom(v["polys"]):
                    if g.area > 0.1:
                        planes.add(add(g, [v["side"]]))
        if not planes:
            continue
        for i, (name, x, y, u, v, l, w) in enumerate(lines):
            if name == net:
                g = sh.LineString([(x, y), (u, v)]).buffer(w / 2 - 0.002)
                paid[add(g, [l])] = (hypot(u - x, v - y), i)
        if not paid:
            continue
        for i, (name, x, y, d, h) in enumerate(vias):
            if name == net:
                paid[add(sh.Point(x, y).buffer(d / 2 - 0.002), [0, 1])] = (
                    4.0,
                    i + len(lines),
                )
        adj = defaultdict(set)
        tree = sh.STRtree([g for g, _ in parts])
        for i, (g, sides) in enumerate(parts):
            for j in tree.query(g, predicate="intersects"):
                if i <= j or not set(sides).intersection(parts[j][1]):
                    continue
                adj[i].add(int(j))
                adj[int(j)].add(i)

        # Keep every pin and the major islands in the original connected component.
        def reach(skip):
            seen = {next(iter(pins))}
            stack = list(seen)
            while stack:
                for j in adj[stack.pop()]:
                    if j not in seen and j != skip:
                        seen.add(j)
                        stack.append(j)
            return seen

        connected = reach(None)
        if not pins <= connected:
            continue
        required = pins | {u for u in planes & connected if parts[u][0].area >= 1}
        # Deleting the middle of a trace can leave a stub in poured copper.
        # Collapse the whole freed branch, or undo the proposal together.
        anchors = {}
        for i, (_, k) in paid.items():
            if k >= len(lines):
                continue
            _, x, y, u, v, _, width = lines[k]
            anchors[i] = [
                {j for j in adj[i] - planes if parts[j][0].distance(pt) < 0.01}
                for pt in (sh.Point(x, y), sh.Point(u, v))
            ]
        for i in sorted(paid, key=paid.get, reverse=True):
            if paid[i][1] in removed:
                continue
            pending = [i]
            snapshot = {}
            while pending:
                k = pending.pop()
                if k in snapshot:
                    continue
                snapshot[k] = adj[k].copy()
                for j in adj[k]:
                    adj[j].discard(k)
                    if j in anchors and any(not (adj[j] & s) for s in anchors[j]):
                        pending.append(j)
                adj[k].clear()
            if required <= reach(None):
                removed.update(paid[k][1] for k in snapshot)
            else:
                for k, others in snapshot.items():
                    for j in others:
                        adj[k].add(j)
                        adj[j].add(k)
    return dict(
        lines=[x for i, x in enumerate(lines) if i not in removed],
        vias=[x for i, x in enumerate(vias, len(lines)) if i not in removed],
    )


def trim_tips(route, data):
    """Remove sub-width, one-ended tails. Require an independent refill afterwards."""
    import shapely as sh

    lines = route["lines"]
    points = defaultdict(list)
    for i, (n, x, y, u, v, l, w) in enumerate(lines):
        for a, b in ((x, y), (u, v)):
            points[(n, l, round(a, 6), round(b, 6))].append(i)
    pads = defaultdict(list)
    for p in data["pads"]:
        for l in p["layers"]:
            for r, *h in p["shapes"]:
                if len(r) >= 3:
                    pads[p["net"], l].append(sh.Polygon(r, h).buffer(0))
    for n, x, y, d, _ in route["vias"]:
        for l in range(2):
            pads[n, l].append(sh.Point(x, y).buffer(d / 2))
    keep = []
    for i, line in enumerate(lines):
        n, x, y, u, v, l, w = line
        free = False
        if hypot(u - x, v - y) < w * 0.9:
            for a, b in ((x, y), (u, v)):
                if len(points[(n, l, round(a, 6), round(b, 6))]) != 1:
                    continue
                pt = sh.Point(a, b)
                if any(g.distance(pt) <= w / 2 for g in pads[n, l]):
                    continue
                if any(
                    j != i
                    and t[0] == n
                    and t[5] == l
                    and sh.LineString([t[1:3], t[3:5]]).distance(pt) < 0.001
                    for j, t in enumerate(lines)
                ):
                    continue
                free = True
        if not free:
            keep.append(line)
    return dict(lines=keep, vias=route["vias"])
