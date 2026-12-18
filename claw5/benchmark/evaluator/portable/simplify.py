"""Topology-preserving shortcuts for two-layer, octilinear grid tracks.

Coordinates are in mm. This is a candidate generator. Always re-fill zones
and validate with native DRC before accepting a new board.
"""
from collections import defaultdict
from itertools import pairwise
from math import dist

import shapely as sh

_EPS = 1e-6
_MARGIN = 0.006


def _polygons(raw):
    return sh.union_all([sh.Polygon(ring, holes).buffer(0)
                         for ring, *holes in raw if len(ring) >= 3])


def _point(x, y):
    return round(x, 6), round(y, 6)


def _direction(a, b):
    return ((b[0] > a[0]) - (b[0] < a[0]), (b[1] > a[1]) - (b[1] < a[1]))


def _alternatives(a, b, budget, start_pad, end_pad):
    """Shortest octilinear paths, including doglegs shifted off obstacles."""
    x, y = a
    u, v = b
    dx, dy = abs(u - x), abs(v - y)
    if dx and dy:
        for q in ((u, y), (x, v)):
            if start_pad is not None and start_pad.covers(sh.Point(q)):
                yield q, b
            if end_pad is not None and end_pad.covers(sh.Point(q)):
                yield a, q
    sx, sy = _direction(a, b)
    d = min(dx, dy)
    if d > .7:
        for cut in sorted({.3, round(budget / 2**.5, 6)}):
            if .3 <= cut < d - .39:
                yield a, _point(u - sx * cut, y), _point(u, y + sy * cut), b
                yield a, _point(x, v - sy * cut), _point(x + sx * cut, v), b
    if d < _EPS / 2 or abs(dx - dy) < _EPS / 2:
        yield (a, b)
        return
    corner = _point(x + sx * d, y + sy * d)
    other = _point(u - sx * d, v - sy * d)
    yield (a, corner, b)
    yield (a, other, b)
    for ratio in (.5, .25, .75):
        px, py = _point((other[0] - x) * ratio, (other[1] - y) * ratio)
        yield (a, _point(x + px, y + py), _point(corner[0] + px, corner[1] + py), b)


class _Scene:
    """Static copper and obstacles, plus a conservative index of replacements."""

    def __init__(self, data, frame, vias, lines):
        self.frame = frame
        self.boundary = _polygons(data["outline"])
        self.inner = {}
        self.obstacles = []
        gap = frame["clearance"]
        hole = frame.get("hole", 0)
        # Clearance is measured from the object's geometry to the track edge.
        def add(g, net, layers, space, kind=None):
            if not g.is_empty:
                self.obstacles.append((g, net, layers, space, kind))

        for pad in data["pads"]:
            owner = pad["net"] or None
            copper = _polygons(pad["shapes"])
            add(copper, owner, pad["layers"], gap, "pad")
            # Preserve the router's per-layer space for relief spokes. In a
            # full pass the adapter supplies no optional reservations.
            for side, extra in (pad.get("thermal") or {}).items():
                if extra > 0:
                    add(copper, owner, (int(side),), gap + extra)
            w, h = pad.get("drill", (0, 0))
            if w and h:
                add(sh.Point(*pad["xy"]), owner if pad.get("plated") else None,
                    (0, 1), hole + max(w, h) / 2)
        for net, x, y, d, drill in vias:
            add(sh.Point(x, y), net, (0, 1), max(d / 2 + gap, drill / 2 + hole), "via")
        for item in data.get("keepouts", ()):
            if item["tracks"]:
                add(_polygons(item["polys"]), None, item["layers"], 0)
        for plane in data.get("protected_planes") or ():
            add(_polygons(plane["polys"]), plane["net"] or None, (plane["side"],), gap)
        if data.get("masks"):
            from .mask import apply_masks
            names = [None] + sorted({p["net"] for p in data["pads"] if p["net"]})
            width = frame["width"]

            def mask(g, number, layers, track_gap, via_gap):
                add(g, names[number] if number > 0 else None, layers, track_gap - width / 2)

            apply_masks(data, mask, width, frame["via"], gap)
        self.via_radius = {(n, _point(x, y)): d / 2 for n, x, y, d, _ in vias}
        for i, (net, a, b, side, width) in enumerate(lines):
            add(sh.LineString([a, b]), net, (side,), gap + width / 2, i)
        self.tree = sh.STRtree([x[0] for x in self.obstacles])
        self.radius = max((row[3] for row in self.obstacles), default=0.0) + _MARGIN
        self.updates = []
        self.cache = None

    def anchors(self, lines):
        """Keep all terminal contacts and implicit mid-segment junctions."""
        fixed, terminals = set(), set()
        contacts = defaultdict(lambda: defaultdict(set))
        links = defaultdict(list)
        for net, a, b, side, width in lines:
            links[net, side, a].append(b)
            links[net, side, b].append(a)
        for i, (net, a, b, side, width) in enumerate(lines):
            line = sh.LineString([a, b])
            for j in self.tree.query(line, predicate="dwithin", distance=width / 2 + self.radius):
                g, other, layers, _, kind = self.obstacles[j]
                if other != net or side not in layers or kind is None or kind == i:
                    continue
                if isinstance(kind, int):
                    _, c, d, _, w = lines[kind]
                    if a in (c, d) or b in (c, d):
                        continue
                    # A hairpin with one tiny separating edge is a single
                    # chain. Do not mistake its overlapping round caps for a T.
                    if (any(c in links[net, side, p] or d in links[net, side, p]
                            for p in (a, b)) and not line.intersects(g)):
                        continue
                    if line.distance(g) <= (width + w) / 2 + _EPS:
                        fixed.update(((net, side, a), (net, side, b)))
                    continue
                radius = 0 if kind == "pad" else self.via_radius[net, _point(g.x, g.y)]
                if line.distance(g) > radius + width / 2 + _EPS:
                    continue
                contact = [p for p in (a, b) if g.distance(sh.Point(p)) <= radius + _EPS]
                if not contact:
                    fixed.update(((net, side, a), (net, side, b)))
                    continue
                group = contacts[net, side, j]
                for p in contact:
                    terminals.add((net, side, p))
                    group[p].update(contact)
        self.slide = {}
        protected = fixed.copy()
        # Keep one real contact for each connected run through a pad. Keep
        # separate runs separate even if they share the same pad polygon.
        for (net, side, j), group in contacts.items():
            geom, _, _, _, kind = self.obstacles[j]
            center = geom.centroid.coords[0]
            while group:
                queue, run = [next(iter(group))], set()
                while queue:
                    p = queue.pop()
                    if p not in run:
                        run.add(p)
                        queue.extend(group.pop(p))
                def priority(p):
                    node = net, side, p
                    return (kind == "via" and p != _point(*center),
                            len(links[node]) == 2 and node not in fixed, dist(p, center), p)
                node = net, side, min(run, key=priority)
                if node not in protected and len(links[node]) == 1:
                    # A leaf may align to a nearby axis only when the new
                    # endpoint stays wholly inside its original pad.
                    self.slide[node] = geom if kind == 'pad' and node not in self.slide else None
                fixed.add(node)
        return fixed, terminals

    def clear(self, net, side, width, path):
        if width not in self.inner:
            self.inner[width] = self.boundary.buffer(
                -self.frame.get("edge", 0) - width / 2 - _MARGIN)
            sh.prepare(self.inner[width])
        g = sh.LineString(path)
        if not self.inner[width].covers(g):
            return False
        radius = width / 2 + self.radius
        for j in self.tree.query(g, predicate="dwithin", distance=radius):
            obj, owner, layers, space, _ = self.obstacles[j]
            if side in layers and net != owner and g.distance(obj) < space + width / 2 + _MARGIN:
                return False
        if self.updates:
            if self.cache is None:
                self.cache = sh.STRtree([x[0] for x in self.updates])
            for j in self.cache.query(g, predicate="dwithin", distance=radius):
                obj, owner, layer, w = self.updates[j]
                if side == layer and net != owner and g.distance(obj) < (
                        self.frame["clearance"] + (w + width) / 2 + _MARGIN):
                    return False
        return True

    def record(self, path, net, side, width):
        self.updates.append((sh.LineString(path), net, side, width))
        self.cache = None


def _chains(lines, fixed):
    links = defaultdict(list)
    for i, (net, a, b, side, width) in enumerate(lines):
        links[net, side, a].append((i, b))
        links[net, side, b].append((i, a))
    seen = set()
    for (net, side, p), edges in links.items():
        if len(edges) != 2 or lines[edges[0][0]][4] != lines[edges[-1][0]][4]:
            fixed.add((net, side, p))
    for (net, side, start), edges in links.items():
        if (net, side, start) not in fixed:
            continue
        for first, end in edges:
            if first in seen:
                continue
            indices, path = [first], [start, end]
            seen.add(first)
            while (net, side, end) not in fixed:
                pair = links[net, side, end]
                nxt, end = pair[0] if pair[0][0] != indices[-1] else pair[1]
                indices.append(nxt)
                path.append(end)
                seen.add(nxt)
            if len(path) > 2 and start != end:
                yield indices, path, len(edges) > 1, len(links[net, side, end]) > 1


def _cost(path, terminals, net, side):
    # Compare actual visible turns, including boundary joins to unchanged edges.
    bends = sharp = short = 0
    length = diagonal = 0
    prev = None
    for a, b in pairwise(path):
        if a == b:
            return None
        d = dist(a, b)
        length += d
        short += d < .4 - _EPS
        vec = _direction(a, b)
        if vec[0] and vec[1]:
            diagonal += d
        if prev and vec != prev:
            if (net, side, a) not in terminals:
                bends += 1
                sharp += vec[0] * prev[0] + vec[1] * prev[1] <= 0
        prev = vec
    return sharp, bends, short, len(path), round(length, 6), round(diagonal, 6)


def _reduce(scene, path, terminals, net, side, width, start_lock, end_lock):
    """Try large windows first. A replacement cannot borrow from another net."""
    start_dir = _direction(*path[:2]) if start_lock else None
    end_dir = _direction(*path[-2:]) if end_lock else None
    def inner_pad(p):
        shape = scene.slide.get((net, side, p))
        return shape.buffer(-width / 2 - _MARGIN) if shape is not None else None
    start_pad, end_pad = inner_pad(path[0]), inner_pad(path[-1])
    i = 0
    while i + 2 < len(path):
        for j in range(min(i + 12, len(path) - 1), i + 1, -1):
            left = path[max(i - 1, 0):i]
            right = path[j+1:j+2]
            old = _cost(path[max(i - 1, 0):j+2], terminals, net, side)
            options = []
            budget = sum(dist(a, b) for a, b in pairwise(path[i:j+1])
                         if a[0] != b[0] and a[1] != b[1])
            for segment in _alternatives(path[i], path[j], budget,
                                         None if left else start_pad, None if right else end_pad):
                if len(segment) > j - i + 1:
                    continue
                if not i and start_dir and _direction(*segment[:2]) != start_dir:
                    continue
                if not right and end_dir and _direction(*segment[-2:]) != end_dir:
                    continue
                new = _cost(left + list(segment) + right, terminals, net, side)
                if not new or new[:5] >= old[:5] or any(x > y for x, y in zip(new[:5], old[:5])):
                    continue
                # Do not convert orthogonal trunks to long slanted runs merely
                # to improve the total length score.
                if new[5] > old[5] + _EPS:
                    continue
                options.append((new, segment))
            for _, segment in sorted(options):
                if (scene.clear(net, side, width, segment)
                        and sh.LineString(path[:i] + list(segment) + path[j+1:]).is_simple):
                    path[i:j+1] = segment
                    break
            else:
                continue
            break
        else:
            i += 1
    return path


def simplify(lines, vias, data, frame):
    """Return replacement tracks without editing inputs, placement or vias."""
    if len(lines) < 2:
        return list(lines)
    rows = [(n, _point(x, y), _point(u, v), side, width)
            for n, x, y, u, v, side, width in lines]
    if any(a == b for _, a, b, _, _ in rows):
        return list(lines)
    scene = _Scene(data, frame, vias, rows)
    fixed, terminals = scene.anchors(rows)
    out = [[line] for line in lines]
    for indices, path, start_lock, end_lock in _chains(rows, fixed):
        net, _, _, side, width = rows[indices[0]]
        if net in data.get("protected_nets", ()):
            continue
        result = _reduce(scene, path.copy(), terminals, net, side, width, start_lock, end_lock)
        if result == path:
            continue
        scene.record(result, net, side, width)
        for i in indices:
            out[i] = []
        out[min(indices)] = [(net, *a, *b, side, width) for a, b in pairwise(result)]
    return [line for group in out for line in group]

if __name__ == "__main__":
    import argparse
    argparse.ArgumentParser(description=__doc__).parse_args()
