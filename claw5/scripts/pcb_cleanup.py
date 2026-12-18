"""Copper simplification, with optional recentering of a pad feed.

Input lengths are in mm. Proposed edits still require actual refill, DRC,
connectivity and a per-terminal return-path comparison before selection.
"""

import argparse
from math import dist

import shapely as sh

if __package__:
    from .pcb_sweep import chains, length, line, reverse
else:
    from pcb_sweep import chains, length, line, reverse


def oriented(edge):
    yield edge
    yield reverse([edge])[0]


def axis(edge):
    if edge[-1]:
        return None
    a, b = edge[3:5]
    if a[1] == b[1]:
        return 0
    if a[0] == b[0]:
        return 1
    return None


def parallel_feed(branch, traces, lands, guard, *, gap, via_gap, margin):
    """A short pad tap duplicates a through run from the same trunk.

    Restrict to one plain tap, one shared trunk and one pass-through of
    identical width. Never collapse arbitrary cycles, paired vias or buses.
    """
    key, n, l, p, q, w, _ = branch
    i = axis(branch)
    if i is None or length(branch) < 4 * w:
        return
    j = 1 - i
    pads = [g for m, s, k, g in lands if m == n and s == l and k == "pad" and g.covers(sh.Point(q))]
    if len(pads) != 1:
        return
    pad = pads[0]
    if abs(pad.centroid.coords[0][j] - q[j]) > 0.25 * w:
        return

    def on(e, point):
        return line(e).distance(sh.Point(point)) < 1e-5

    peers = [e for e in traces if e[0] != key and e[1:3] == (n, l)]
    trunks = [e for e in peers if axis(e) == j and on(e, p)]
    if len(trunks) != 1:
        return
    trunk = trunks[0]
    sign = 1 if q[i] > p[i] else -1
    for e in peers:
        if e == trunk or axis(e) != i or e[5] != w:
            continue
        for run in oriented(e):
            a, b = run[3:5]
            if not (
                w < dist(a, p) <= 2 * w and a[i] == p[i] and on(trunk, a) and (b[i] - q[i]) * sign > w
            ):
                continue
            if not line(run).intersects(pad):
                continue
            # Centre the surviving feed by moving its tangent elbow and
            # extending the next leg. The opposite endpoint stays fixed.
            followers = [v for v in peers if v != e and on(v, b)]
            if len(followers) != 1:
                continue
            corner = next((v for v in oriented(followers[0]) if v[3] == b), None)
            if not corner or abs(corner[-1]) != 90 or corner[5] != w:
                continue
            c = corner[4]
            exits = [v for v in peers if v != followers[0] and on(v, c)]
            if len(exits) != 1:
                continue
            tail = next((v for v in oriented(exits[0]) if v[3] == c), None)
            if not tail or axis(tail) != j or tail[5] != w:
                continue
            delta = p[j] - a[j]

            def move(t, delta=delta):
                z = list(t)
                z[j] = round(z[j] + delta, 6)
                return tuple(z)

            d = tail[4]
            if (d[j] - c[j]) * (d[j] - move(c)[j]) <= 0 or dist(d, move(c)) < 0.4:
                continue
            old = [branch, run, corner, tail]
            ids = [v[0] for v in old]
            old_copper = sh.union_all([line(v).buffer(w / 2) for v in old])
            changed = sh.union_all([line(v).buffer(w / 2) for v in old[:3]])
            if any(m == n and s == l and g is not pad and changed.intersects(g) for m, s, k, g in lands):
                continue
            if any(
                v[0] not in ids and v != trunk and line(v).distance(changed) <= v[5] / 2 for v in peers
            ):
                continue
            new = [
                ("", n, l, x, y, w, r)
                for x, y, r in [(p, move(b), 0), (move(b), move(c), corner[-1]), (move(c), d, 0)]
            ]
            copper = sh.union_all([line(v).buffer(w / 2) for v in new])
            diff = copper.difference(old_copper)
            if l in guard and len(guard[l].query(diff, predicate="dwithin", distance=margin)):
                continue
            if any(
                s == l
                and m != n
                and copper.distance(g) < (via_gap if k in ("via", "hole", "edge") else gap) + 0.001
                for m, s, k, g in lands
            ):
                continue
            if any(
                v[2] == l
                and v[0] not in ids
                and v != trunk
                and line(v).distance(diff if v[1] == n else copper)
                < v[5] / 2 + (0.001 if v[1] == n else gap + 0.001)
                for v in traces
            ):
                continue
            return {"net": n, "layer": l, "route": new, "ids": ids, "reason": "shared_pad_feed"}


def simplify(edges, objects, fixed, ground, guard, *, gap, via_gap, margin, pour_layers, retain=()):
    """Only pass unprotected automatically routed copper. Keep user-placed copper fixed."""
    if len({e[0] for e in edges}) != len(edges):
        raise ValueError("duplicate edge ID")
    edits = {}
    spatial = sh.STRtree([line(e) for e in edges])
    land_index = sh.STRtree([o[3] for o in objects])
    held = set(retain)
    wires = list(edges)
    for e in edges:
        k, n, l, p, q, w, r = e
        if n in fixed or not n or k in held or e not in wires:
            continue
        # Exact copper containment, including short remnants inside pads.
        s = line(e).buffer(w / 2)
        contained = next(
            (
                kind
                for m, j, kind, g in (objects[i] for i in land_index.query(s))
                if m == n and j == l and kind in ("pad", "via") and g.covers(s)
            ),
            None,
        )
        if contained:
            reason = "inside_" + contained
        elif any(
            v[0] != k
            and v[1:3] == (n, l)
            and v[5] >= w
            and line(v).buffer(v[5] / 2 + 0.000001).covers(s)
            for v in (edges[i] for i in spatial.query(s))
            if v[0] not in edits
        ):
            reason = "covered"
        else:
            continue
        edits[k] = {"net": n, "layer": l, "ids": [k], "route": [], "reason": reason}
        wires.remove(e)
    for e in wires[:]:
        k, n, l, p, q, w, r = e
        if n in fixed or n == ground or not n or r or e not in wires:
            continue
        if not any(
            objects[i][0:3] == (n, l, "pad") for pt in (p, q) for i in land_index.query(sh.Point(pt))
        ):
            continue
        for v in oriented(e):
            edit = parallel_feed(v, wires, objects, guard, gap=gap, via_gap=via_gap, margin=margin)
            if not edit or held.intersection(edit["ids"]):
                continue
            edits[k] = edit
            held.update(edit["ids"])
            wires = [u for u in wires if u[0] not in edit["ids"]]
            wires.extend(
                (uid, *new[1:])
                for uid, new in zip(edit["ids"][: len(edit["route"])], edit["route"], strict=True)
            )
            break
    if ground and ground not in fixed:
        # Removing a dangling trunk can expose its taps. Stop at a fixed
        # point. Never classify a junction or width transition as an open tip.
        while True:
            removed = set()
            for t, a, b in chains(wires, objects):
                k, n, l, p, q, w, r = t[0]
                if n != ground or l not in pour_layers or "end" not in (a[0], b[0]):
                    continue
                tips = [pt for pt, stop in [(t[0][3], a), (t[-1][4], b)] if stop[0] == "end"]
                if not any(sum(pt in e[3:5] for e in wires if e[1:3] == (n, l)) == 1 for pt in tips):
                    continue
                ids = [e[0] for e in t]
                if held.intersection(ids):
                    continue
                edits[k] = {"net": n, "layer": l, "ids": ids, "route": [], "reason": "pour_candidate"}
                removed.update(ids)
            if not removed:
                break
            wires = [v for v in wires if v[0] not in removed]
    return edits


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("record", help="cleanup step JSON from sweep.py")
    import json
    from collections import Counter
    from pathlib import Path

    report = json.loads(Path(parser.parse_args().record).read_text(encoding="utf8"))
    print(Counter(item["reason"] for item in report["changes"].values()))
