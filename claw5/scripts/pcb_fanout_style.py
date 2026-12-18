"""Prefer axial and 45-degree fanouts on routed copper, in millimetres."""

import argparse
import json
from math import dist
from pathlib import Path

import shapely as sh

if __package__:
    from .pcb_channels import alignment, lost_pairs
    from .pcb_sweep import center, chains, cost, length, line, reverse
else:
    from pcb_channels import alignment, lost_pairs
    from pcb_sweep import center, chains, cost, length, line, reverse


def exits(path, pad, other):
    """The pad is at path[0]. Work in the outgoing leg's local axial frame."""
    _key, n, l, p, _q, w, r = path[0]
    elbow = not r and len(path) >= 3 and abs(path[1][-1]) == 90 and not path[2][-1]
    via_link = other[0] == "via" and len(path) == 2 and not r and path[1][-1] != 0
    if not r and not elbow and not via_link:
        return

    def segment(a, b, angle=0):
        return ("", n, l, a, b, w, angle)

    def point(a):
        return tuple(round(x, 6) for x in a)

    def move(a, i, x):
        c = list(a)
        c[i] = x
        return point(c)

    def free(a):
        return pad.covers(sh.Point(a))

    c = pad.centroid.coords[0]
    # A direct via link may need a single diagonal plus a straight section.
    if len(path) == 1 or via_link:
        if other[0] != "via":
            return
        via = other[1]
        b = point(via.centroid.coords[0])
        if not via.covers(sh.Point(b)):
            return
        axis = max([0, 1], key=lambda i: abs(c[i] - b[i]))
        cross = 1 - axis
        sign = 1 if b[axis] > c[axis] else -1
        face = pad.bounds[axis + (2 if sign > 0 else 0)]
        z = b
        a = move(c, cross, z[cross])
        if pad.covers(sh.Point(a).buffer(0.5 * w)):
            yield "straight", [segment(a, z)]
        for y in dict.fromkeys((c[cross], p[cross])):
            h = abs(z[cross] - y)
            a = move(move(c, cross, y), axis, z[axis] - sign * h)
            if free(a) and sign * (face - a[axis]) >= 0.3 * w:
                yield "diagonal", [segment(a, z)]
            if sign * (a[axis] - face) > 0.35 * w and h > 0.01 and free(move(c, cross, y)):
                yield "axial", [segment(move(c, cross, y), a), segment(a, z)]
            for entry in (0.6 * w, 0.35 * w, 0):
                a = move(move(c, cross, y), axis, face - sign * entry)
                m = move(z, axis, a[axis] + sign * h)
                if sign * (z[axis] - m[axis]) < 0.5 * w or not free(a) or h < 0.4 * w:
                    continue
                yield "diagonal", [segment(a, m), segment(m, z)]
        return
    skip = 2 if elbow else 1
    if r and len(path) >= 3 and path[1][-1] == -r:
        skip = 2
    if path[skip][-1]:
        return
    u, b = path[skip][3:5]
    axis = 0 if u[1] == b[1] else 1
    cross = 1 - axis
    if u[cross] != b[cross]:
        return
    sign = 1 if b[axis] > u[axis] else -1
    tail = path[skip + 1 :]
    # A straight line can sometimes reach both lands without any transition.
    if not tail and other[0] in ("via", "pad"):
        for y in (c[cross], b[cross], p[cross]):
            a = move(c, cross, y)
            z = move(b, cross, y)
            if (
                pad.covers(sh.Point(a).buffer(0.5 * w))
                and other[1].covers(sh.Point(z).buffer(0.5 * w))
                and dist(b, z) < 0.6 * w
            ):
                yield "straight", [segment(a, z)]
    if free(move(p, cross, b[cross])) and abs(c[cross] - b[cross]) < 0.2 * w:
        yield "straight", [segment(move(p, cross, b[cross]), b)] + tail
    # Slide the entire first run and its adjacent elbow together.
    if len(tail) >= 2 and abs(tail[0][-1]) == 90 and not tail[1][-1]:
        z, d = tail[0][4], tail[1][4]
        if z[axis] == d[axis]:
            for y in (c[cross], p[cross]):
                a = move(p, cross, y)
                t = move(b, cross, y)
                v = move(z, cross, z[cross] + y - b[cross])
                if free(a) and (d[cross] - v[cross]) * (d[cross] - z[cross]) > 0:
                    yield (
                        "straight",
                        [segment(a, t), segment(t, v, tail[0][-1]), segment(v, d)] + tail[2:],
                    )
    # On side-entry pads, keep the old contact or move it a little inside.
    bounds = pad.bounds
    face = bounds[axis + (2 if sign > 0 else 0)]
    outer = bounds[cross + (2 if b[cross] > c[cross] else 0)]
    s = 1 if b[cross] > c[cross] else -1
    for y in dict.fromkeys(
        [
            p[cross],
            c[cross],
            c[cross] + s * 0.25 * w,
            outer - s * 0.55 * w,
            outer - s * 0.8 * w,
            c[cross] - s * 0.25 * w,
            c[cross] - s * 0.3 * w,
            c[cross] - s * 0.45 * w,
        ]
    ):
        h = abs(b[cross] - y)
        if h < 0.25 * w:
            continue
        for x in (
            p[axis],
            face - sign * 0.55 * w,
            face - sign * 0.35 * w,
            face - sign * 0.25 * w,
            face - sign * 0.025 * w,
            c[axis],
            p[axis] - sign * 0.2 * w,
        ):
            a = point((x, y) if axis == 0 else (y, x))
            m = move(b, axis, x + sign * h)
            if not free(a) or sign * (b[axis] - m[axis]) < 0.5 * w:
                continue
            if pad.covers(sh.Point(m)):
                continue
            # Continue the same 45-degree centreline inside the land when the end
            # cap would otherwise protrude, especially on round-ended fingers.
            for depth in (
                () if pad.covers(sh.Point(a).buffer(w / 2)) else (0.5 * w, 0.35 * w, 0.25 * w, 0.2 * w)
            ):
                inset = move(
                    move(a, axis, x - sign * depth), cross, y - (1 if b[cross] > y else -1) * depth
                )
                if pad.covers(sh.Point(inset).buffer(0.5 * w)):
                    a = inset
                    break
            yield "diagonal", [segment(a, m), segment(m, b)] + tail
    if elbow:
        return
    h = abs(b[cross] - c[cross])
    if h > 0.25 * w:
        for runway in (w, 2 * w, 3 * w):
            a = move(c, axis, face - sign * 0.8 * w)
            m = move(c, axis, face + sign * runway)
            z = move(b, axis, m[axis] + sign * h)
            if free(a) and sign * (b[axis] - z[axis]) > 0.5 * w:
                yield "axial", [segment(a, m), segment(m, z), segment(z, b)] + tail


def curved(t, end, other):
    return end[0] == "pad" and (
        t[0][-1] != 0
        or (other[0] == "via" and len(t) == 2 and t[1][-1] != 0)
        or (len(t) >= 3 and abs(t[1][-1]) == 90 and not t[2][-1] and length(t[0]) < 1.5)
    )


def fanouts(edges, objects, fixed, guard, ground, *, gap, via_gap, margin, bundle=None, shift=0):
    """Try the entire contact, never snap or alter a fixed via, keep the baseline on conflict."""
    if len({e[0] for e in edges}) != len(edges):
        raise ValueError("Each native segment must have a unique ID")
    protected = set(fixed) | {ground}

    def lanes(wires):
        return (
            alignment(
                bundle,
                [
                    (n, l, (a[0] - shift, a[1]), (b[0] - shift, b[1]))
                    for k, n, l, a, b, w, r in wires
                    if not r
                ],
            )
            if bundle
            else None
        )

    wires = list(edges)
    baseline = lanes(wires)
    shapes = objects + [(e[1], e[2], "trace", line(e).buffer(e[5] / 2)) for e in edges]
    tree = sh.STRtree([o[3] for o in shapes])
    added = []
    retired = set()
    changes = {}

    def legal(route, start, end, ids, origin):
        _, n, l, _, _, w, _ = route[0]
        s = center(route)
        if not s.is_simple:
            return False
        if start[0] == "pad" and not start[1].covers(sh.Point(route[0][3])):
            return False
        if end[0] == "pad" and not end[1].covers(sh.Point(route[-1][4])):
            return False
        if l in guard:
            diff = s.buffer(w / 2).difference(origin)
            if not diff.is_empty and len(guard[l].query(diff, predicate="dwithin", distance=margin)):
                return False
        for j in tree.query(s, predicate="dwithin", distance=w / 2 + max(gap, via_gap) + 0.001):
            m, layer, kind, g = shapes[j]
            if layer != l:
                continue
            if kind == "trace" and edges[j - len(objects)][0] in ids | retired:
                continue
            if m == n:
                if g.distance(s) < w / 2 and g.distance(origin) > 0.0001:
                    return False
            elif g.distance(s) < w / 2 + (
                0.0005 + (via_gap if kind in ("via", "hole", "edge") else gap)
            ):
                return False
        for m, ll, g in added:
            if ll != l:
                continue
            if m == n:
                if g.distance(s) < w / 2 and g.distance(origin) > 0.0001:
                    return False
            elif s.distance(g) < w / 2 + gap + 0.0005:
                return False
        return True

    def choices(t, start, end):
        if not curved(t, start, end):
            yield t
            return
        if not t[0][-1]:
            yield t
        for _, seq in exits(t, start[1], end):
            if cost(seq) and all(length(e) > 0.0001 for e in seq):
                yield seq

    pending = []
    for t, start, end in chains(edges, objects):
        if t[0][1] in protected or not t[0][1]:
            continue
        if curved(t, start, end) or curved(reverse(t), end, start):
            pending.append((t, start, end))
    # A neighbouring escape can free a corridor. Each round must retire a chain.
    for _ in range(len(pending)):
        progress = False
        for t, start, end in pending[:]:
            k, n, l, _p, _, w, _ = t[0]
            ids = {e[0] for e in t}
            origin = center(t).buffer(w / 2 + 0.0001)
            old = cost(t)
            if not old:
                continue

            variants = []
            for seq in choices(t, start, end):
                for back in choices(reverse(seq), end, start):
                    trial = reverse(back)
                    c = cost(trial)
                    if trial == t:
                        continue
                    if any(not e[0] and length(e) < 0.5 * w for e in trial):
                        continue
                    if (
                        not c
                        or c[1] > old[1] + 2
                        or any(
                            not e[-1]
                            and min(abs(x - y) for x, y in zip(*e[3:5])) > 1e-5
                            and length(e) > 2.8
                            for e in trial
                        )
                    ):
                        continue
                    if not (t[0][-1] or t[-1][-1]) and (
                        c[0] >= old[0] or c[3] > old[3] + 1.5 or c[1] > old[1] + 0.05
                    ):
                        continue
                    if len(trial) == 1 and trial[0][-1]:
                        continue
                    # Prefer the same centred, axial launch on adjacent pad-to-via links.
                    skew = 0
                    if {start[0], end[0]} == {"via", "pad"} and len(trial) == 2:
                        a, b = trial[0 if start[0] == "pad" else -1][3:5]
                        pad = start[1] if start[0] == "pad" else end[1]
                        skew = (
                            2
                            if min(abs(u - v) for u, v in zip(a, b)) > 1e-5
                            else int(sh.LineString([a, b]).distance(pad.centroid) > 0.00001)
                        )
                    shallow = sum(
                        s[0] == "pad" and not s[1].covers(sh.Point(point).buffer(w * 0.15))
                        for s, point in [(start, trial[0][3]), (end, trial[-1][4])]
                    )
                    variants.append(((c[0], c[4], skew, shallow, c[3], c[1]), trial))
            for _, trial in sorted(variants):
                if not legal(trial, start, end, ids, origin):
                    continue
                new = [e for e in wires if e[0] not in ids] + trial
                if bundle:
                    after = lanes(new)
                    if lost_pairs(baseline, after):
                        continue
                    baseline = after
                wires = new
                changes[k] = {"net": n, "layer": l, "ids": sorted(ids), "route": trial}
                retired.update(ids)
                added.append((n, l, center(trial).buffer(w / 2)))
                pending.remove((t, start, end))
                progress = True
                break
        if not progress:
            break
    return changes


def pad_arcs(edges, objects):
    """Count contacts, including each end of an arc joining two lands."""
    return sum(
        int(s[0] == "pad" and e[-1] != 0)
        for t, a, b in chains(edges, objects)
        for e, s in ((t[0], a), (t[-1], b))
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("record", type=Path, help="fanout step JSON written by sweep.py")
    changes = json.loads(parser.parse_args().record.read_text(encoding="utf8"))["changes"]
    print(json.dumps({"chains": len(changes), "nets": len({v["net"] for v in changes.values()})}))
