"""Jointly assign ordered escape paths on the blank fine grid before A*."""

from collections import defaultdict
from itertools import combinations, pairwise
from math import ceil, dist, hypot

import numpy as np
import shapely as sh


def templates(a, b, pitch):
    """Octilinear monotone alternatives with symmetric/short 45 degree shoulders."""
    x, y = a
    u, v = b
    dx, dy = abs(u - x), abs(v - y)
    if not min(dx, dy):
        if a != b:
            yield (a, b)
        return
    sx, sy = 1 if x < u else -1, 1 if y < v else -1
    h = min(dx, dy)
    paths = set()
    for k in sorted({h, min(h, pitch), min(h, 2 * pitch), min(h, 4)}):
        for p, q in [
            ((u - sx * k, y), (u, y + sy * k)),
            ((x, v - sy * k), (x + sx * k, v)),
        ]:
            paths.add(tuple(dict.fromkeys((a, p, q, b))))
    if dx != dy:
        for k in sorted({pitch, h // 2, h - pitch, 2 * pitch, h - 2 * pitch}):
            if 3 <= k <= h - 3:
                paths.add(
                    (
                        a,
                        (x + sx * k, y + sy * k),
                        (u - sx * (h - k), v - sy * (h - k)),
                        b,
                    )
                )
    yield from sorted(paths)


def points(path):
    """Enumerate each grid site once, including both terminals."""
    yield path[0]
    for (x, y), (u, v) in pairwise(path):
        d = max(abs(u - x), abs(v - y))
        if not d or abs(u - x) not in (0, d) or abs(v - y) not in (0, d):
            raise ValueError("Invalid bank segment")
        for i in range(1, d + 1):
            yield x + (u - x) // d * i, y + (v - y) // d * i


def _sections(path):
    for (x, y), (u, v) in pairwise(path):
        d = hypot(u - x, v - y)
        a, b = (u - x) / d, (v - y) / d
        yield (a, b), a * y - b * x, a * x + b * y, a * u + b * v


def _joint(a, b, gap):
    if a["shape"].distance(b["shape"]) < gap - 1e-8:
        return 0
    parallel = 0
    for d, y, x, u in a["sections"]:
        for e, v, p, q in b["sections"]:
            if d == e and gap <= abs(y - v) <= 2 * gap:
                parallel += max(0, min(u, q) - max(x, p))
    aligned = 0
    for side in (0, -1):
        if a["sections"][side][0] != b["sections"][side][0]:
            continue
        i = 1 if side == 0 else -2
        if len(a["path"]) > 2 and len(b["path"]) > 2:
            aligned += any(
                a["path"][side][j] == b["path"][side][j]
                and a["path"][i][j] == b["path"][i][j]
                and a["path"][i][j] != a["path"][side][j]
                for j in (0, 1)
            )
    if parallel < 2 * gap and not aligned:
        return 0
    return parallel + 4 * gap * aligned


def allocate(plan, data, ports, fields):
    """Bid on complete pairs, with clearance and exclusive access across groups."""
    from portable.escape import protected_nets

    frame = plan["frame"]
    w, h = frame["W"], frame["H"]
    widths = frame.get("net_widths", {})
    gap = frame["clearance"]
    guard, _ = protected_nets([(r["name"],) for r in plan["nets"]], data, plan)
    xy, layers = {}, defaultdict(set)
    for _, pos, thru, idx in ports:
        l, cell = divmod(int(pos), w * h)
        xy[idx] = (cell % w, cell // w)
        layers[idx].update((0, 1) if thru else (l,))
    banks = defaultdict(list)
    # Preserve plane and power claims. An existing bus may change its own lanes.
    blocked = np.zeros((2, h, w), dtype=bool)
    bus = {
        n
        for row in plan["corridors"]["reservations"]
        if row["kind"] == "bus"
        for n in row["nets"]
    }
    for side, x, y, u, v, n in plan["strips"]:
        if frame["names"][n] not in bus:
            blocked[side, y : v + 1, x : u + 1] = True
    for r in plan["nets"]:
        name = r["name"]
        if name in guard:
            continue
        width = widths.get(name, frame["width"])
        pitch = ceil(10 * (width + gap) + 0.03)
        for i, j in r["links"]:
            a, b = xy[i], xy[j]
            axis = int(abs(b[1] - a[1]) > abs(b[0] - a[0]))
            if a[axis] > b[axis]:
                a, b, i, j = b, a, j, i
            if b[axis] - a[axis] < 3 * pitch:
                continue
            refs = tuple(data["pads"][k]["ref"] for k in (i, j))
            key = ("family", r["family"]) if r["family"] else ("ports", *refs)
            for side in sorted(layers[i] & layers[j]):
                options = []
                for path in templates(a, b, pitch):
                    xs, ys = np.array(list(points(path))).T
                    mask = fields[width][side, ys, xs]
                    if ((mask != 0) & (mask != r["id"])).any() or blocked[
                        side, ys, xs
                    ].any():
                        continue
                    short = sum(dist(p, q) < 4 for p, q in pairwise(path))
                    shape = sh.LineString(path)
                    options.append(
                        {
                            "path": path,
                            "shape": shape,
                            "sections": list(_sections(path)),
                            "cost": shape.length
                            - dist(a, b)
                            + pitch * (len(path) - 2 + 2 * short),
                        }
                    )
                if options:
                    banks[key, axis, side].append(
                        (a, b, r["id"], i, j, width, options, r["score"])
                    )
    bids = []
    for (key, axis, side), branches in sorted(banks.items()):
        t = 1 - axis
        for f, g in combinations(
            sorted(branches, key=lambda z: (z[0][t], z[1][t], z[2])), 2
        ):
            if f[2] == g[2] or f[1][t] > g[1][t]:
                continue
            pitch = 10 * (gap + (f[5] + g[5]) / 2) + 0.03
            if min(dist(f[k], g[k]) for k in (0, 1)) > 10 * pitch:
                continue
            if min(f[1][axis], g[1][axis]) - max(f[0][axis], g[0][axis]) < 2 * pitch:
                continue
            choices = []
            for a in f[6]:
                for b in g[6]:
                    joint = _joint(a, b, pitch)
                    if joint:
                        choices.append((joint - 0.6 * (a["cost"] + b["cost"]), a, b))
            if choices:
                score, a, b = max(choices, key=lambda z: z[0])
                bids.append((score, max(f[7], g[7]), side, key, f, g, a, b))
    winners, taken, spatial = [], set(), [[], []]
    for score, priority, side, key, f, g, a, b in sorted(
        bids, key=lambda z: (-z[1], -z[0], z[2], z[4][2], z[5][2])
    ):
        pair = [(f, a), (g, b)]
        if any((r[2], *sorted(r[3:5])) in taken for r, path in pair):
            continue
        if any(
            path["shape"].distance(shape) < 10 * (gap + (r[5] + width) / 2) + 0.03
            for r, path in pair
            for shape, width, n in spatial[side]
            if r[2] != n
        ):
            continue
        lanes = []
        for r, path in pair:
            taken.add((r[2], *sorted(r[3:5])))
            spatial[side].append((path["shape"], r[5], r[2]))
            lanes.append(
                {
                    "net": r[2],
                    "pads": list(r[3:5]),
                    "path": [list(p) for p in path["path"]],
                }
            )
        winners.append(
            {
                "layer": side,
                "source": list(key),
                "score": round(score, 5),
                "lanes": lanes,
            }
        )

    # Disjoint layers or intervening obstacles can defeat a whole branch.
    # Reserve just the common launch, without forcing a via or a detour.
    rows = defaultdict(list)
    reserved = set()
    for pair in winners:
        for lane in pair["lanes"]:
            reserved.update((lane["net"], i) for i in lane["pads"])
    for r in plan["nets"]:
        if r["name"] in guard:
            continue
        width = widths.get(r["name"], frame["width"])
        for i, j in r["links"]:
            for p, q in ((i, j), (j, i)):
                if (r["id"], p) in reserved:
                    continue
                for axis in (0, 1):
                    delta = xy[q][axis] - xy[p][axis]
                    if abs(delta) < 30 * (gap + width):
                        continue
                    sign = 1 if delta > 0 else -1
                    for side in sorted(layers[p]):
                        key = (data["pads"][p]["ref"], axis, xy[p][axis], sign, side)
                        rows[key].append(
                            (xy[p][1 - axis], p, q, width, r["id"], r["score"])
                        )
    offers = []
    for (ref, axis, row, sign, side), items in sorted(rows.items()):
        for a, b in pairwise(sorted(items)):
            pitch = ceil(10 * (gap + (a[3] + b[3]) / 2) + 0.03)
            if a[4] == b[4] or not pitch <= b[0] - a[0] <= 8 * pitch:
                continue
            # Never flip the order of two facing banks.
            if xy[a[2]][1 - axis] > xy[b[2]][1 - axis]:
                continue
            span = min(abs(xy[t[2]][axis] - row) for t in (a, b))
            for length in (min(6 * pitch, span // 2), 2 * pitch):
                if length > span or length < 2 * pitch:
                    continue
                shapes = []
                for x, i, j, width, net, _ in (a, b):
                    end = (row + sign * length, x)[:: 1 if axis == 0 else -1]
                    path = (xy[i], end)
                    xs, ys = np.array(list(points(path))).T
                    mask = fields[width][side, ys, xs]
                    if ((mask != 0) & (mask != net)).any() or blocked[
                        side, ys, xs
                    ].any():
                        break
                    shapes.append(sh.LineString(path))
                if len(shapes) == 2:
                    offers.append((max(a[5], b[5]), length, side, ref, (a, b), shapes))
                    break
    for priority, length, side, ref, pair, shapes in sorted(
        offers, key=lambda z: (-z[0], -z[1], z[2], z[3], z[4])
    ):
        if any((t[4], t[1]) in reserved for t in pair):
            continue
        if any(
            shape.distance(other) < 10 * (gap + (t[3] + width) / 2) + 0.03
            for t, shape in zip(pair, shapes)
            for other, width, n in spatial[side]
            if t[4] != n
        ):
            continue
        lanes = []
        for t, shape in zip(pair, shapes):
            reserved.add((t[4], t[1]))
            spatial[side].append((shape, t[3], t[4]))
            lanes.append(
                {
                    "net": t[4],
                    "pads": [t[1]],
                    "path": [list(map(int, p)) for p in shape.coords],
                }
            )
        winners.append(
            {"layer": side, "source": ["launch", ref], "score": length, "lanes": lanes}
        )
    return {"bids": len(bids), "launch_bids": len(offers), "pairs": winners}


def verify(stage, plan, data):
    """Recompute assignments from the very masks and terminals read by search."""
    from portable.route import read

    frame = plan["frame"]
    sizes = sorted(set(frame.get("net_widths", {}).values())) or [frame["width"]]
    masks = np.fromfile(stage / "pads.bin", np.int16).reshape(
        len(sizes), 2, frame["H"], frame["W"]
    )
    ports = [
        list(map(int, line.split()))[:4]
        for line in (stage / "grid.txt").read_text().splitlines()
    ]
    if (
        read(stage.parent / "policy.json")["planning"] != "banks"
        or allocate(plan, data, ports, dict(zip(sizes, masks))) != plan["banks"]
    ):
        raise ValueError("Stale bank guides")


def segments(plan):
    for row in plan["banks"]["pairs"]:
        for lane in row["lanes"]:
            for p, q in pairwise(lane["path"]):
                yield (row["layer"], *p, *q, lane["net"])
