"""Plan two-layer routes on an empty board using the actual fine-grid masks."""

import argparse
import sys
from collections import Counter, defaultdict
from heapq import heappop, heappush
from math import ceil, hypot
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np
from portable.functional import analyze


def capacity(field, vias, pitch, spacing):
    """Conservative estimates, in traces per tile. A closed cross-section has no capacity."""
    _, h, w = field.shape

    def tiles(a, fill):
        a = np.pad(a, ((0, 0), (0, -h % pitch), (0, -w % pitch)), constant_values=fill)
        return a.reshape(len(a), -1, pitch, a.shape[2] // pitch, pitch).transpose(
            0, 1, 3, 2, 4
        )

    open_cells = tiles(field == 0, False)
    # Estimate the larger of the horizontal / vertical bottlenecks.
    cross = np.maximum(open_cells.sum(3).min(3), open_cells.sum(4).min(3))
    cap = np.floor(cross / spacing).astype(int)
    allowed = tiles((~vias)[None, ...], False).any(axis=(3, 4))[0]
    return cap, allowed


def _walk(start, ends, cap, can_via, loads, *, width=1, planes=frozenset(), limit=6500):
    # Connected joint search over both layers. An inaccessible tile is
    # permitted as a source/goal only, never as a shortcut through a wall.
    _, height, columns = cap.shape

    def estimate(l, x, y):
        return min(
            10 * max(abs(x - u), abs(y - v))
            + 4 * min(abs(x - u), abs(y - v))
            + 35 * (l != k)
            for k, u, v in ends
        )

    queue = []
    cost = {}
    prev = {}
    for node in sorted(start):
        cost[node] = 0
        prev[node] = None
        heappush(queue, (estimate(*node), 0, node))
    while queue and limit > 0:
        _, g, z = heappop(queue)
        if g != cost[z]:
            continue
        if z in ends:
            seq = []
            while z is not None:
                seq.append(z)
                z = prev[z]
            return seq[::-1]
        limit -= 1
        l, x, y = z

        def relax(node, base):
            k, u, v = node
            c = int(cap[k, v, u])
            if c <= 0 and node not in ends:
                return
            load = loads.get(node, 0)
            price = (
                base
                + 3 * load // max(c, 1)
                + 9 * max(0, load + width - c)
                + 3 * (node in planes)
            )
            val = g + price
            if val >= cost.get(node, 10**12):
                return
            cost[node] = val
            prev[node] = z
            heappush(queue, (val + estimate(*node), val, node))

        for dx, dy in (
            (1, 0),
            (0, 1),
            (-1, 0),
            (0, -1),
            (1, 1),
            (1, -1),
            (-1, 1),
            (-1, -1),
        ):
            u, v = x + dx, y + dy
            if not 0 <= u < columns or not 0 <= v < height:
                continue
            if dx and dy and (not cap[l, y, u] or not cap[l, v, x]):
                continue
            relax((l, u, v), 14 if dx and dy else 10)
        if can_via[y, x]:
            relax((1 - l, x, y), 55)
    return []


def _refine(start, end, field, vias, owner, pitch):
    """Resolve coarse false negatives on the original masks, with a bounded search."""
    _, h, w = field.shape
    todo = []
    best = {}
    prev = {}

    def offer(t, cost, p):
        if best.get(t, 10**9) <= cost:
            return
        l, x, y = t
        estimate = min(
            10 * max(abs(x - u), abs(y - v))
            + 4 * min(abs(x - u), abs(y - v))
            + 120 * (k != l)
            for k, u, v in end
        )
        best[t] = cost
        prev[t] = p
        heappush(todo, (cost + estimate, cost, t))

    for t in sorted(start):
        offer(t, 0, None)
    while todo and len(best) < 30000:
        _, cost, t = heappop(todo)
        if cost != best[t]:
            continue
        if t in end:
            route = []
            while t is not None:
                l, x, y = t
                cell = (l, x // pitch, y // pitch)
                if not route or route[-1] != cell:
                    route.append(cell)
                t = prev[t]
            return route[::-1]
        l, x, y = t
        for dx, dy in (
            (1, 0),
            (-1, 0),
            (0, 1),
            (0, -1),
            (1, 1),
            (1, -1),
            (-1, 1),
            (-1, -1),
        ):
            a, b = x + dx, y + dy
            if not (0 <= a < w and 0 <= b < h) or field[l, b, a] not in (0, owner):
                continue
            if (
                dx
                and dy
                and (
                    field[l, y, a] not in (0, owner) or field[l, b, x] not in (0, owner)
                )
            ):
                continue
            offer((l, a, b), cost + (14 if dx and dy else 10), t)
        if not vias[y, x] and field[1 - l, y, x] in (0, owner):
            offer((1 - l, x, y), cost + 120, t)
    return []


def _banks(records, where, pitch, max_lanes=8):
    """Order geometrically compatible long MST branches by both port banks.
    Split inversions into non-crossing subgroups. Pin identities never move."""
    families = defaultdict(list)
    for n, r in records.items():
        if not r["family"] or not r["links"]:
            continue
        a, b = max(
            r["links"],
            key=lambda ab: hypot(*(x - y for x, y in zip(where[ab[0]], where[ab[1]]))),
        )
        p, q = where[a], where[b]
        axis = int(abs(q[1] - p[1]) > abs(q[0] - p[0]))
        if abs(q[axis] - p[axis]) < 3 * pitch:
            continue
        if q[axis] < p[axis]:
            p, q = q, p
        s = 1 - axis
        families[r["family"], axis].append((p[s], q[s], p[axis], q[axis], n))
    for (family, axis), items in sorted(families.items()):
        runs = []
        for a, b, x, y, n in sorted(items):
            compatible = [
                r
                for r in runs
                if r[-1][1] <= b
                and min(y, min(i[3] for i in r)) - max(x, max(i[2] for i in r))
                >= 2 * pitch
                and min(a - r[-1][0], b - r[-1][1]) <= 4 * pitch
                and len(r) < max_lanes
            ]
            if compatible:
                run = max(compatible, key=lambda r: r[-1][1])
            else:
                run = []
                runs.append(run)
            run.append((a, b, x, y, n))
        for run in runs:
            if len(run) < 2:
                continue
            # Fit the middle of the shared interval, leaving both ends free.
            lo = max(r[2] for r in run)
            hi = min(r[3] for r in run)

            def center(t):
                v = sum(a + (b - a) * (t - x) / (y - x) for a, b, x, y, _ in run) / len(
                    run
                )
                return (int(t // pitch), int(v // pitch))[:: 1 if axis == 0 else -1]

            margin = min(pitch, (hi - lo) / 5)
            yield family, [r[4] for r in run], center(lo + margin), center(hi - margin)


def _ground(planes, frame, pitch, shape):
    import re

    import shapely as sh

    h, w = shape
    ox, oy = frame["origin"]
    xs = ox + (np.arange(w)[None, :] + 0.5) * pitch / 10
    ys = oy + (np.arange(h)[:, None] + 0.5) * pitch / 10
    result = set()
    for item in planes:
        if not re.search(r"GND|GROUND|EARTH|VSS|^0V$", item["net"], re.I):
            continue
        for outer, *holes in item["polys"]:
            if len(outer) < 3:
                continue
            poly = sh.Polygon(outer, holes)
            sh.prepare(poly)
            for y, x in zip(*np.nonzero(sh.contains_xy(poly, xs, ys))):
                result.add((item["side"], int(x), int(y)))
    return result


def build(data, frame, ports, components, field, vias, planes=(), *, balanced=False,
          shared=False):
    spacing = (frame["width"] + frame["clearance"]) * 10
    pitch = max(16, min(64, ceil(spacing * 6)))
    cap, allowed = capacity(field, vias, pitch, spacing)
    returns = _ground(planes, frame, pitch, cap.shape[1:])
    contract = None
    if shared:
        from portable.shared import corridors, identity, price_boxes
        contract, aliases = identity(data)
    records = analyze(data, frame, ports, components, contract=contract)
    intent = data.get("intent")
    if intent:
        from pcb_intent import bonus
        # Existing banks still have to pass the geometric and physical port tests.
        for r in records.values():
            link = intent["links"].get(r["name"])
            if link and link["role"] == "bank" and r["kind"] == "signal":
                r["family"] = "intent/" + str(link["module"])
    where = {}
    terminals = defaultdict(set)
    exact = defaultdict(set)
    refined = []
    for n, pos, thru, i in ports:
        l, pt = divmod(int(pos), frame["H"] * frame["W"])
        y, x = divmod(pt, frame["W"])
        where[i] = (x, y)
        for k in range(2) if thru else [l]:
            exact[i].add((k, x, y))
            terminals[i].add((k, x // pitch, y // pitch))
    demand = Counter()
    spans = {}
    overflow = []
    # First project independently, so priorities are not artifacts of input order.
    for n, r in sorted(records.items()):
        paths = []
        visited = set()
        for a, b in r["links"]:
            path = _walk(terminals[a], terminals[b], cap, allowed, {}, planes=returns)
            if not path:
                path = _refine(exact[a], exact[b], field, vias, n, pitch)
                if path:
                    refined.append([n, a, b])
            if not path:
                overflow.append([n, a, b])
            paths.append(path)
            visited.update(path[1:-1])
        spans[n] = visited
        demand.update(visited)
        r.update(id=n, tracks=paths, lane=-1, bundle="")
    bundles = []
    reservations = {}
    for family, ids, start, end in _banks(
        records, where, pitch, 8 if balanced else max(2, int(pitch / spacing))
    ):
        sides = Counter(
            t[0] for n in ids for path in records[n]["tracks"] for t in path
        )
        candidates = []
        for layer in sorted((0, 1), key=lambda l: -sides[l]):
            # Permit a one-cell lateral shift when the center is blocked.
            def ends(p):
                x, y = p
                return {
                    (layer, u, v)
                    for u, v in ((x, y), (x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1))
                    if 0 <= u < cap.shape[2]
                    and 0 <= v < cap.shape[1]
                    and cap[layer, v, u] > 0
                }

            a, b = ends(start), ends(end)
            if not a or not b:
                continue
            foreign = {
                k: max(0, v - sum(k in spans[n] for n in ids))
                for k, v in demand.items()
            }
            path = _walk(a, b, cap, allowed, foreign, width=len(ids), planes=returns)
            if len(path) < 2:
                continue
            # Paths below capacity are diagnostic only; never sell the same slot twice.
            spare = [int(cap[l, y, x]) - foreign.get((l, x, y), 0) for l, x, y in path]
            score = (
                sum(max(0, len(ids) - c) for c in spare) * 12
                + len(path)
                + sum(t in returns for t in path)
                + sum(t in reservations for t in path) * 4
            )
            candidates.append((score, -sides[layer], path, spare))
        if not candidates:
            continue
        _, _, path, spare = min(candidates)
        label = "B" + str(len(bundles) + 1)
        for lane, n in enumerate(ids):
            records[n].update(bundle=label, lane=lane)
        booked = 0
        for node, free in zip(path, spare):
            if node not in reservations and free >= len(ids):
                reservations[node] = (ids[0], min(5, 1 + len(ids)))
                booked += 1
        bundles.append(
            dict(
                id=label,
                family=family,
                nets=ids,
                axis="x" if abs(end[0] - start[0]) >= abs(end[1] - start[1]) else "y",
                path=path,
                spacing=round(spacing / 10, 5),
                reserved=booked,
                shortfall=max(0, len(ids) - min(spare)),
            )
        )
    extra = {}
    if shared:
        global_plan = corridors(data, frame, contract, bundles)
        extra.update(contract=contract, aliases=aliases, corridors=global_plan,
                     strips=price_boxes(global_plan, frame))
    if intent:
        extra["intent_sha256"] = intent["plan_sha256"]
    sizes = {b["id"]: len(b["nets"]) for b in bundles}
    jobs = defaultdict(list)
    for n, r in records.items():
        cells = spans[n]
        crowded = [demand[l, x, y] / max(1, int(cap[l, y, x])) for l, x, y in cells]
        scarcity = min(1.0, max(crowded, default=0))
        pins = {t for i in r["ports"] for t in terminals[i]}
        escape = max(
            (1 - min(1.0, cap[l, y, x] * spacing / pitch) for l, x, y in pins),
            default=0.0,
        )
        block = min(1.0, sum(v > 0.6 for v in crowded) / 8)
        together = min(1.0, sizes.get(r["bundle"], 0) / 4)
        factors = dict(
            critical=r["critical"],
            scarcity=scarcity,
            bus=together,
            escape=float(escape),
            blocking=block,
        )
        score = round(
            sum(w * v for w, v in zip((30, 25, 20, 15, 10), factors.values())), 3
        )
        # Reserve the constrained electrical classes first. Relative ordering
        # inside a phase remains board-specific.
        phase = (
            0
            if r["kind"] in ("ground", "power")
            else 1
            if r["critical"] >= 0.7
            else 2
            if r["bundle"]
            else 3
        )
        if shared:
            advice = global_plan["nets"][r["name"]]
            # The shared order incorporates competition between modules.
            # Resolve ties and constrained escapes with KiCad's real masks.
            r.update(scope=advice["scope"], modules=advice["modules"],
                     global_group=advice["group"], local_score=score)
            factors["global_priority"] = advice["priority"]
            score = round(0.8 * advice["priority"] + 0.2 * score, 4)
        if intent:
            factors["intent"] = bonus(intent, r["name"])
            score += factors["intent"]
        r.update(score=score, factors=factors, phase=phase)
        # Different electrical priorities of a shared MCU are separate jobs.
        jobs[r["bundle"] or r.get("global_group") or ("M", r["module"], r["kind"])].append(r)
    dispatch = []
    nets = []
    for group, job in enumerate(
        sorted(
            jobs.values(),
            key=lambda j: (
                0 if balanced or shared else j[0]["phase"],
                -max(r["score"] for r in j),
                min(r["id"] for r in j),
            ),
        ),
        1,
    ):
        batch = sorted(job, key=lambda r: (r["lane"], -r["score"], r["name"]))
        dispatch.append(
            dict(
                group=group,
                phase=batch[0]["phase"],
                modules=sorted({m for r in job for m in r.get("modules", [r["module"]])}),
                nets=[r["id"] for r in batch],
                score=max(r["score"] for r in job),
            )
        )
        for r in batch:
            r.update(rank=len(nets) + 1, group=group)
            nets.append(r)
    # Constrained nets may override an overlapping signal reservation.
    priority = set()
    for r in nets:
        if r["critical"] < 0.7:
            continue
        for l, x, y in sorted(spans[r["id"]]):
            if balanced and cap[l, y, x] > 0:
                reservations.setdefault((l, x, y), (r["id"], 2))
            elif (
                cap[l, y, x] > 0
                and (l, x, y) not in priority
                and demand[l, x, y] >= cap[l, y, x]
            ):
                reservations[l, x, y] = (r["id"], 2)
                priority.add((l, x, y))
    for b in bundles:
        b["reserved"] = sum(
            reservations.get(k, (None,))[0] == b["nets"][0] for k in b["path"]
        )
    actual = np.zeros_like(cap)
    for (l, x, y), v in demand.items():
        actual[l, y, x] = v
    claims = [
        [l, x, y, records[n]["group"], price]
        for (l, x, y), (n, price) in sorted(reservations.items())
    ]
    return dict(
        frame=frame,
        pitch=pitch,
        capacity=cap.tolist(),
        demand=actual.tolist(),
        nets=nets,
        bundles=bundles,
        schedule=dispatch,
        reservations=claims,
        unresolved=overflow,
        refined=refined,
        strategy="shared" if shared else "balanced" if balanced else "phased",
        hotspots=int((actual > cap).sum()),
        reference_cells=len(returns),
        **extra,
    )


def emit(folder, plan, data):
    from bench import write
    from portable.plan_view import render

    write(folder / "plan.json", plan)
    (folder / "plan.html").write_text(render(plan, data), encoding="utf8")
    (folder / "dispatch.txt").write_text(commands(plan), encoding="ascii")


def commands(plan):
    """Serialize only the reservations and net order consumed by search.c."""
    pitch = plan["pitch"]
    layers = plan["capacity"]
    h = len(layers[0])
    w = len(layers[0][0])
    lines = [(pitch, w, h, len(plan["nets"]), len(plan["reservations"]))]
    lines.extend((r["id"], r["group"]) for r in plan["nets"])
    lines.extend(((l * h + y) * w + x, g, p) for l, x, y, g, p in plan["reservations"])
    if "strips" in plan:
        lines.append((len(plan["strips"]),))
        lines.extend(plan["strips"])
    if "banks" in plan:
        from portable.bank_plan import segments

        edges = list(segments(plan))
        lines.append((len(edges),))
        lines.extend(edges)
    return "".join(" ".join(map(str, r)) + "\n" for r in lines)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("dest", type=Path)
    args = parser.parse_args()
    from portable.route import preview

    preview(args.src, args.dest)
