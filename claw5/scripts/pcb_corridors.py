"""Negotiate soft, layer-aware module corridors from blank-board geometry (mm).

The model estimates cross-section demand. It cannot certify escape, plane
connectivity, impedance, or clearance. Only the detailed router may add copper.
"""
import argparse
import json
import math
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median


def _tree(points):
    """Prim on unique pad centres. Tie-breaking uses geometry, never a net name."""
    pending = dict.fromkeys(sorted(points))
    if not pending:
        return
    a = min(pending)
    del pending[a]
    while pending:
        for b, previous in pending.items():
            edge = (abs(a[0] - b[0]) + abs(a[1] - b[1]), a)
            if previous is None or edge < previous:
                pending[b] = edge
        a = min(pending, key=pending.get)
        yield pending.pop(a)[1], a


def _elbows(p, q):
    x, y = p
    u, v = q
    if x == u or y == v:
        yield [p, q]
    else:
        yield [p, (u, y), q]
        yield [p, (x, v), q]
        yield [p, ((x + u) / 2, y), ((x + u) / 2, v), q]
        yield [p, (x, (y + v) / 2), (u, (y + v) / 2), q]


def _box(axis, start, end, side, width):
    a, b = sorted((start, end))
    c, d = side - width / 2, side + width / 2
    return (a, c, b, d) if axis == 0 else (c, a, d, b)


def _valid(box):
    return all(map(math.isfinite, box)) and box[0] < box[2] and box[1] < box[3]


def _intersect(a, b):
    return (max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3]))


def _free(box, axis, blockers):
    """Exclude drill/pad/keepout intersections even when hidden by coarse tiling."""
    lo, hi = box[axis], box[axis + 2]
    pieces = []
    for a, b in sorted((r[axis], r[axis + 2]) for z in blockers
                       if _valid(r := _intersect(box, z))):
        if a > lo:
            pieces.append((lo, a))
        lo = max(lo, b)
    if lo < hi:
        pieces.append((lo, hi))
    return pieces


def plan(contract, pads, widths, *, bounds, layers, clearance, bundles=(), obstacles=()):
    """Return a deterministic JSON plan. Layer order is top to bottom.

    pads: ref, net, x, y, w, h, layers. obstacles: box (min x/y, max x/y), layers.
    bundles: ordered nets, axis x/y, pitch; optional start, end and positions.
    Priority increases with electrical importance and competing resource use.
    """
    records = contract["nets"]
    layers = list(layers)
    if (not layers or len(set(layers)) != len(layers) or not _valid(bounds)
            or not math.isfinite(clearance) or clearance < 0):
        raise ValueError("invalid board")
    for n in records:
        if n not in widths or not math.isfinite(widths[n]) or widths[n] <= 0:
            raise ValueError("missing or invalid width: " + n)
    unit = median(widths[n] for n in records) + clearance if records else 1.
    # Bounded raster with a nominal six tracks per tile. All demands use mm.
    pitch = max(6 * unit, max(bounds[i + 2] - bounds[i] for i in (0, 1)) / 96)
    dims = [math.ceil((bounds[i + 2] - bounds[i]) / pitch) for i in (0, 1)]
    step = [(bounds[i + 2] - bounds[i]) / dims[i] for i in (0, 1)]

    def cells(layer, box):
        def indices(i):
            lo = math.floor((box[i] - bounds[i]) / step[i])
            hi = math.ceil((box[i + 2] - bounds[i]) / step[i])
            return range(max(0, lo), min(dims[i], hi))
        for x in indices(0):
            for y in indices(1):
                yield layer, x, y

    def tile(x, y):
        return tuple(bounds[i] + step[i] * (v + j) for j in (0, 1)
                     for i, v in enumerate((x, y)))

    points = defaultdict(lambda: defaultdict(set))
    blocks = defaultdict(list)
    occupied = Counter()
    area = step[0] * step[1]

    def block(rect, sides):
        if not _valid(rect) or not sides or not set(sides) <= set(layers):
            raise ValueError("invalid obstacle or pad")
        box = tuple(v + clearance * (-1 if i < 2 else 1) for i, v in enumerate(rect))
        for layer in sides:
            blocks[layer].append(box)
            for key in cells(layer, box):
                x, y, u, v = _intersect(box, tile(*key[1:]))
                occupied[key] += max(0, u - x) * max(0, v - y) / area

    for p in sorted(pads, key=lambda r: (r["x"], r["y"], r["w"], r["h"])):
        n, x, y, w, h = (p[k] for k in ("net", "x", "y", "w", "h"))
        block((x - w / 2, y - h / 2, x + w / 2, y + h / 2), p["layers"])
        if n:
            if n not in records:
                raise ValueError("pad missing from module contract: " + n)
            points[n][x, y].update(p["layers"])
    for z in sorted(obstacles, key=lambda r: tuple(r["box"])):
        block(z["box"], z["layers"])

    def capacity(k):
        # Conservative area approximation, overlapping obstacles saturate at zero.
        return min(step) * max(0., 1 - occupied[k])

    def pressure(k, need):
        return need / max(unit, capacity(k))

    jobs = []
    membership = {}
    rejected = []
    for b in sorted(bundles, key=lambda r: tuple(r["nets"])):
        names = tuple(b["nets"])
        if (b["axis"] not in ("x", "y") or len(set(names)) != len(names) or len(names) < 2
                or any(n in membership or n not in records for n in names)
                or not math.isfinite(b["pitch"]) or b["pitch"] <= 0):
            raise ValueError("invalid or duplicate bus")
        axis = "xy".index(b["axis"])
        side = 1 - axis
        if any(records[n]["kind"] in ("ground", "power", "crystal", "differential", "protected")
               for n in names):
            rejected.append(dict(nets=list(names), reason="protected electrical class"))
            continue
        if any(len(points[n]) < 2 for n in names):
            rejected.append(dict(nets=list(names), reason="insufficient terminals"))
            continue
        lo = max(min(p[axis] for p in points[n]) for n in names)
        hi = min(max(p[axis] for p in points[n]) for n in names)
        lo, hi = max(lo, b.get("start", lo)), min(hi, b.get("end", hi))
        if hi - lo < unit:
            rejected.append(dict(nets=list(names), reason="no common span"))
            continue
        gap = max(b["pitch"], max(widths[n] for n in names) + clearance)
        width = (len(names) - 1) * gap + max(widths[n] for n in names)
        center = median(b.get("positions") or [p[side] for n in names for p in points[n]])
        if not math.isfinite(center):
            raise ValueError("invalid lane positions")
        choices = []
        # Bounded lateral negotiation retains the declared lane order and pitch.
        for i in (0, -1, 1, -2, 2, -4, 4):
            c = center + i * gap
            box = _box(axis, lo, hi, c, width)
            if _intersect(box, bounds) != box:
                continue
            positions = [c + (j - (len(names) - 1) / 2) * gap for j in range(len(names))]
            for layer in layers:
                if any(records[n]["kind"] == "crystal" for n in names) and layer != layers[0]:
                    continue
                free = _free(box, axis, blocks[layer])
                if not free:
                    continue
                a, z = max(free, key=lambda p: p[1] - p[0])
                if z - a < gap:
                    continue
                corridor = _box(axis, a, z, c, width)
                # Estimate each lane separately so wide buses span several tiles.
                loads = Counter()
                for n, pos in zip(names, positions):
                    # Charge one crossing per occupied tile per lane, including
                    # an orthogonal escape from each terminal to the trunk.
                    occupied_lane = set(cells(layer, _box(axis, a, z, pos, widths[n])))
                    for point in points[n]:
                        along = min(z, max(a, point[axis]))
                        segments = (_box(axis, along, point[axis], point[side], widths[n]),
                                    _box(side, point[side], pos, along, widths[n]))
                        for r in segments:
                            if _valid(r):
                                occupied_lane.update(cells(layer, r))
                    for k in sorted(occupied_lane):
                        loads[k] += widths[n] + clearance
                penalty = 4 * ((hi - lo) - (z - a)) / pitch + abs(i) / 2
                penalty += sum(layer not in sides for n in names for sides in points[n].values()) / len(names)
                choices.append((penalty, loads, layer, [(axis, corridor)], positions))
        if not choices:
            rejected.append(dict(nets=list(names), reason="blocked trunk"))
            continue
        membership.update(dict.fromkeys(names, names))
        jobs.append((names, "bus", width, gap, choices))

    sensitive = {"clock", "analog", "crystal", "differential", "protected"}
    for n in sorted(records):
        if n in membership:
            continue
        rec = records[n]
        kind = rec["kind"]
        category = {"ground": "ground", "power": "supply"}.get(
            kind, "critical" if kind in sensitive else "ordinary")
        allowed = layers[:1] if kind == "crystal" else layers
        for a, b in _tree(points[n]):
            choices = []
            for path in _elbows(a, b):
                for layer in allowed:
                    penalty = len(path) - 2
                    penalty += 3 * sum(layer not in points[n][p] for p in (a, b))
                    if kind == "ground":
                        penalty = 0 if layer == layers[-1] else 8
                        penalty += len(path) - 2
                    rects, loads = [], {}
                    for p, q in zip(path, path[1:]):
                        axis = int(p[0] == q[0])
                        box = _intersect(_box(axis, p[axis], q[axis], p[1-axis], widths[n]), bounds)
                        if _valid(box):
                            rects.append((axis, box))
                            for k in cells(layer, box):
                                loads[k] = widths[n] + clearance
                    choices.append((penalty, loads, layer, rects, []))
            jobs.append(((n,), category, widths[n], 0., choices))

    def rank(job):
        names, category, _, _, _ = job
        return (-max(80 if category == "bus" else 0, *(records[n]["priority"] for n in names)),
                names)

    jobs.sort(key=rank)
    used = Counter()
    picked = {}
    # Negotiate in reverse on the second pass. Keep the owner's previous trunk
    # out of demand while evaluating its alternatives.
    changes = 0
    for order in (range(len(jobs)), reversed(range(len(jobs)))):
        for i in order:
            names, kind, width, gap, choices = jobs[i]
            if i in picked:
                used.subtract(picked[i][1])

            def cost(choice):
                base, loads, _, _, _ = choice
                if kind == "bus":
                    # A shortened band must not win merely by visiting fewer tiles.
                    scale = 1 / max(1, len(loads))
                else:
                    scale = 1
                total = 0.
                for k, w in loads.items():
                    available = capacity(k)
                    excess = max(0., used[k] + w - available) - max(0., used[k] - available)
                    total += .18 * pressure(k, used[k] + w) + 2 * excess / unit
                return base + total * scale

            choice = min(choices, key=cost)
            changes += i in picked and choice is not picked[i]
            picked[i] = choice
            used.update(choice[1])

    reservations = []
    booked = defaultdict(list)
    affected = defaultdict(set)
    routes = defaultdict(set)
    for i, (names, kind, width, gap, _) in enumerate(jobs):
        _, loads, layer, rects, positions = picked[i]
        for k in loads:
            affected[k].update(names)
        for n in names:
            routes[n].update(loads)
        if kind == "ordinary":
            continue
        for axis, box in rects:
            foreign = [r for other, r in booked[layer] if other != names]
            pieces = _free(box, axis, blocks[layer] + foreign)
            if kind == "bus":
                pieces = [max(pieces, key=lambda p: p[1] - p[0])] if pieces else []
                if not pieces or pieces[0][1] - pieces[0][0] < gap:
                    rejected.append(dict(nets=list(names), reason="critical corridor conflict"))
                    continue
            for a, b in pieces:
                if b - a < unit:
                    continue
                rect = list(box)
                rect[axis], rect[axis + 2] = a, b
                row = dict(nets=list(names), kind=kind, layer=layer, axis="xy"[axis],
                           width=width, box=rect)
                if kind == "bus":
                    row.update(positions=positions, pitch=gap)
                reservations.append(row)
                expanded = tuple(v + clearance * (-1 if j < 2 else 1)
                                 for j, v in enumerate(rect))
                booked[layer].append((names, expanded))

    groups = defaultdict(list)
    nets = {}
    for n, rec in sorted(records.items()):
        owners = sorted(rec["modules"])
        identity = (["bus", *membership[n]] if n in membership else
                    [rec["kind"], rec["scope"], *owners])
        group = json.dumps(identity, separators=(",", ":"))
        groups[group].append(n)
        congestion = max((pressure(k, used[k]) for k in routes[n]), default=0)
        base = max(rec["priority"], 80 if n in membership else 0)
        score = base + (100 - base) * .4 * min(1., congestion / 2)
        nets[n] = dict(priority=round(score, 4), group=group, congestion=round(congestion, 4),
                       modules=owners, scope=rec["scope"], kind=rec["kind"],
                       lane=membership[n].index(n) if n in membership else -1,
                       terminals=len(points[n]))

    schedule = []
    for g, names in groups.items():
        order = sorted(names, key=lambda n: (nets[n]["lane"], -nets[n]["priority"], n))
        schedule.append(dict(group=g, nets=order, priority=max(nets[n]["priority"] for n in names)))
    schedule.sort(key=lambda row: (-row["priority"], row["group"]))
    # The same interface belongs to both modules. Report it to each but
    # account for it only once in shared layer demand.
    module_nets = defaultdict(set)
    for name, rec in records.items():
        for m in rec["modules"]:
            module_nets[m].add(name)
    summaries = {}
    for m in sorted(contract.get("modules", module_nets)):
        names = module_nets[m]
        touched = {k for n in names for k in routes[n]}
        summaries[m] = dict(nets=sorted(names), cells=len(touched),
                            cross=sum(records[n]["scope"] == "cross" for n in names),
                            overfull=sum(used[k] > capacity(k) + 1e-8 for k in touched),
                            peak=max((nets[n]["congestion"] for n in names), default=0.))
    usage = [[l, x, y, round(used[l, x, y], 5), round(capacity((l, x, y)), 5)]
             for l, x, y in sorted(affected)]
    contested = []
    for k, names in sorted(affected.items()):
        if used[k] <= capacity(k) + 1e-8:
            continue
        contested.append(dict(layer=k[0], cell=list(k[1:]), nets=sorted(names),
                              modules=sorted({m for n in names for m in records[n]["modules"]}),
                              demand=round(used[k], 5), capacity=round(capacity(k), 5)))
    return dict(format="claw5.corridors/v1", units="mm", bounds=list(bounds), layers=layers,
                step=step, shape=dims, nets=nets, schedule=schedule, conflicts=contested,
                modules=summaries, usage_columns=["layer", "x", "y", "demand", "capacity"],
                usage=usage,
                reservations=reservations, rejected_bundles=rejected, reassigned=changes)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("input", type=Path, help="JSON object with the arguments to plan()")
    args = p.parse_args()
    print(json.dumps(plan(**json.loads(args.input.read_text(encoding="utf8"))), allow_nan=False))
