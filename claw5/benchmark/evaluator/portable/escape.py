"""Generate guarded breakout and dogleg replacements on Claw5-routed two-layer boards.

No layout or via movement. A whole connected span is the smallest transaction.
A changed landing must fit in its original copper with a track-radius inset.
"""

import argparse
import re
import sys
from collections import Counter, defaultdict
from itertools import pairwise
from math import dist, hypot
from pathlib import Path

import shapely as sh

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from portable import appearance, cohesion, functional, lanes
from portable import simplify as sim
from portable.verify_bundle import _selected

EPS = 1e-6
AXES = ((1, 0), (0, 1), (1, 1), (1, -1))


def _snap(a):
    return tuple(round(t, 6) for t in a)


def _shape(path):
    """No new corners sharper than 45 degrees, including the two joins."""
    length = oblique = 0.0
    short = turns = 0
    prev = None
    for a, b in pairwise(path):
        dx, dy = abs(a[0] - b[0]), abs(a[1] - b[1])
        d = dist(a, b)
        if d < EPS / 2 or (min(dx, dy) > EPS / 2 and abs(dx - dy) > EPS / 2):
            return
        head = sim._direction(a, b)
        if prev:
            if prev[0] * head[0] + prev[1] * head[1] <= 0:
                return
            turns += prev != head
        prev = head
        length += d
        if min(dx, dy) > EPS / 2:
            oblique += d
        short += d < 0.4 - EPS
    return turns, short, round(length, 6), round(oblique, 6)


def _merge(path):
    out = []
    for p in path:
        if out and p == out[-1]:
            continue
        if len(out) > 1:
            a, b = out[-2:]
            cross = (b[0] - a[0]) * (p[1] - b[1]) - (b[1] - a[1]) * (p[0] - b[0])
            if abs(cross) < 1e-12 and sim._direction(a, b) == sim._direction(b, p):
                out.pop()
        out.append(p)
    return out


def _landing(node, scene, degree, width):
    net, _, p = node
    if degree[node] != 1:
        return None
    r = scene.via_radius.get((net, p))
    pad = scene.slide.get(node)
    if pad is not None:
        if r:
            return None
        region = pad.buffer(-width / 2 - 0.01)
    elif r:
        radius = min(width * 0.4, r - width / 2 - 0.01)
        if radius <= 0:
            return None
        region = sh.Point(p).buffer(radius)
    else:
        return None
    if region.is_empty:
        return None
    return region


def _projection(p, q, axis):
    """Project p onto the infinite line through q. Keep exact integer-nm headings."""
    x, y = axis
    t = round(((p[0] - q[0]) * x + (p[1] - q[1]) * y) / (x * x + y * y), 6)
    return _snap((q[0] + x * t, q[1] + y * t))


def _landings(a, b, region):
    yield a
    if region is None:
        return
    c = region.centroid.coords[0]
    points = set()
    for axis in AXES:
        for point in (a, c):
            points.add(_projection(point, b, axis))
    # A slight port offset may remove a stair without disturbing the trunk.
    for x, y in AXES:
        for delta in (0.05, 0.1, 0.2, 0.3, 0.5):
            for sign in (-1, 1):
                points.add(_snap((a[0] + sign * x * delta, a[1] + sign * y * delta)))
    for p in sorted(points, key=lambda p: (dist(p, a), p)):
        if p != a and region.covers(sh.Point(p)):
            yield p


def _options(path, a_zone, b_zone):
    """Replace a prefix or suffix, permitting a coordinated two-pad alignment."""
    for flip, zone in ((False, a_zone), (True, b_zone)):
        chain = path[::-1] if flip else path
        a = chain[0]
        for stop in range(len(chain) - 1, 1, -1):
            b = chain[stop]
            for p in _landings(a, b, zone):
                if p == b:
                    continue
                for seg in sim._alternatives(p, b, 0, None, None):
                    if len(seg) > stop + 1:
                        continue
                    trial = _merge(list(seg) + chain[stop + 1 :])
                    yield trial[::-1] if flip else trial
    if a_zone is not None and b_zone is not None:
        for axis in AXES:
            for f in (0.25, 0.5, 0.75):
                a, b = path[0], path[-1]
                ref = _snap([x + (y - x) * f for x, y in zip(a, b)])
                p, q = (_projection(x, ref, axis) for x in (a, b))
                if a_zone.covers(sh.Point(p)) and b_zone.covers(sh.Point(q)):
                    yield [p, q]


def _contacts(scene, net, side, width, path, exclude):
    shape = sh.LineString(path)
    hits = set()
    for j in scene.tree.query(
        shape, predicate="dwithin", distance=scene.radius + width / 2
    ):
        g, owner, sides, _, kind = scene.obstacles[j]
        if owner != net or side not in sides or kind is None:
            continue
        if isinstance(kind, int):
            if kind in exclude:
                continue
            margin = scene.obstacles[j][3] - scene.frame["clearance"]
        else:
            margin = scene.via_radius[net, sim._point(g.x, g.y)] if kind == "via" else 0
        if shape.distance(g) <= width / 2 + margin + EPS:
            hits.add(int(j))
    return hits


def _metrics(rows, vias, frame, layer):
    return cohesion.measure([x for x in rows if x[5] == layer], vias, frame)


def _ratio(lines):
    lengths = [hypot(x - u, y - v) for _, x, y, u, v, _, _ in lines]
    total = sum(lengths)
    return sum(
        length
        for length, (_, x, y, u, v, _, _) in zip(lengths, lines)
        if x == u or y == v
    ) / max(total, EPS)


def _swap(lines, moves):
    result = lines.copy()
    for a in moves:
        for i in a["ids"]:
            result[i] = None
    result = [r for r in result if r is not None]
    for a in moves:
        result.extend(a["rows"])
    return result


def _choices(
    path, indices, net, side, width, limits, scene, degree, terminals, internal=False
):
    def node(x):
        return net, side, x

    a, b = path[0], path[-1]
    # Preserve implicit T-junction contacts and do not relocate locked branches.
    zones = [
        _landing(node(p), scene, degree, width) if not lock else None
        for p, lock in zip((a, b), limits)
    ]
    cost = sim._cost(path, terminals, net, side)
    if not cost:
        return
    _, bends, short, _, length, diag = cost
    original = _contacts(scene, net, side, width, path, indices)
    exits = scene.ports.measure([[net, *p, *q, side, width] for p, q in pairwise(path)])
    seen = {tuple(path)}
    from .straighten import windows

    trials = (
        windows(path, width + scene.frame["clearance"])
        if internal
        else _options(path, *zones)
    )
    for trial in trials:
        key = tuple(trial)
        if key in seen or len(trial) < 2 or len(trial) > len(path):
            continue
        seen.add(key)
        if any(
            p != q and (z is None or not z.covers(sh.Point(q)))
            for p, q, z in zip((a, b), (trial[0], trial[-1]), zones)
        ):
            continue
        if any(
            lock and sim._direction(*x[:2]) != sim._direction(*y[:2])
            for lock, x, y in zip(limits, (path, path[::-1]), (trial, trial[::-1]))
        ):
            continue
        value = _shape(trial)
        if value is None:
            continue
        _, fragments, mm, d = value
        if mm > length + EPS or d > diag + EPS or fragments > short:
            continue
        # Count visible bends conservatively. A hidden elbow may not fund a new one.
        visible = sum(node(q) not in terminals for q in trial[1:-1])
        gain = bends - visible
        if gain < 0 or (not gain and fragments == short and diag - d < 0.04):
            continue
        if (
            not sh.LineString(trial).is_simple
            or not scene.clear(net, side, width, trial)
            or _contacts(scene, net, side, width, trial, indices) != original
        ):
            continue
        new = [[net, *p, *q, side, width] for p, q in pairwise(trial)]
        changes = appearance.differences(exits, scene.ports.measure(new))
        if any(r["worse"] for r in changes):
            continue
        yield {
            "centering": round(
                sum(sum(r["before"]) - sum(r["after"]) for r in changes), 6
            ),
            "ids": indices,
            "net": net,
            "layer": side,
            "was": path,
            "path": trial,
            "rows": new,
            "bends": gain,
            "short": short - fragments,
            "mm": round(length - mm, 6),
            "diag": round(diag - d, 6),
            "movement": round(dist(a, trial[0]) + dist(b, trial[-1]), 6),
        }


def protected_nets(lines, data, plan):
    guard = lanes.protected(lines, data)
    guard.update(data.get("locked_nets", ()))
    contract = (plan or {}).get("contract") or {}
    guard.update(contract.get("protected", ()))
    guard.update(n for pair in contract.get("pairs", ()) for n in pair)
    guard.update(
        n
        for n, info in contract.get("nets", {}).items()
        if info["kind"] not in functional._SIGNAL
    )
    for pad in data["pads"]:
        if re.search(r"TRRS|AUDIO|HEADPHONE|MICROPHONE", pad.get("value", "").upper()):
            guard.add(pad["net"])
    # Conservative aliases for supply nodes, sense/programming resistors and
    # analogue I/O. Sheet prefixes and KiCad subscript braces are optional.
    guard.update(
        n
        for n, *_ in lines
        if re.search(
            r"(?:^|[/_])(?:BAT(?:TERY)?|MIC(?:IN|OUT)?|HP(?:L|R)?|ISET|ISENSE|FUSED|V_?\{?(?:IO|IN|OUT)\}?)(?:$|[/_])",
            n.upper(),
        )
    )
    kinds = functional._kinds(data, {r[0] for r in lines})
    guard.update(n for n, k in kinds.items() if k not in functional._SIGNAL)
    graph = {} if not plan else {r["name"]: r for r in plan["nets"]}
    guard.update(n for n, r in graph.items() if r["kind"] not in functional._SIGNAL)
    return guard, graph


def discover(source, data, frame, plan=None, *, internal=False):
    lines, vias = source["lines"], source["vias"]
    rows = [
        (n, sim._point(x, y), sim._point(u, v), l, w) for n, x, y, u, v, l, w in lines
    ]
    if any(p == q for _, p, q, _, _ in rows):
        raise ValueError("zero-length input")
    degree = Counter((n, l, p) for n, a, b, l, _ in rows for p in (a, b))
    scene = sim._Scene(data, frame, vias, rows)
    scene.ports = appearance.Terminals(data, vias)
    fixed, terminals = scene.anchors(rows)
    guard, graph = protected_nets(lines, data, plan)
    offered = []
    for indices, path, left, right in sim._chains(rows, fixed):
        net, _, _, side, width = rows[indices[0]]
        if net in guard:
            continue
        options = sorted(
            _choices(
                path,
                indices,
                net,
                side,
                width,
                (left, right),
                scene,
                degree,
                terminals,
                internal,
            ),
            key=lambda x: (
                -x["bends"],
                -x["short"],
                -x["diag"],
                -x["mm"],
                -x["centering"],
                x["movement"],
                x["path"],
            ),
        )
        if not options:
            continue
        # Keep the Pareto front plus low-displacement alternatives.
        ranked = (
            options[:6]
            + sorted(
                options,
                key=lambda a: (a["movement"], -a["bends"], -a["short"], -a["diag"]),
            )[:5]
        )
        for m in {tuple(o["path"]): o for o in ranked}.values():
            m["module"] = graph.get(net, {}).get("module", "")
            offered.append(m)
    return offered, sorted(guard)


def proposals(source, data, frame, plan=None, *, internal=False):
    offered, guard = discover(source, data, frame, plan, internal=internal)
    lines, vias = source["lines"], source["vias"]
    sides = [[x for x in lines if x[5] == i] for i in range(2)]
    a = [_metrics(lines, vias, frame, i) for i in range(2)]
    ratios = list(map(_ratio, sides))
    kept = []
    for m in offered:
        l = m["layer"]
        trial = _swap(lines, [m])
        b = _metrics(trial, vias, frame, l)
        if any(b[k] < a[l][k] for k in ("paired_mm", "uniform_mm", "corners")):
            continue
        if _ratio([x for x in trial if x[5] == l]) + 1e-8 < ratios[l]:
            continue
        m["paired"] = round(b["paired_mm"] - a[l]["paired_mm"], 6)
        m["uniform"] = round(b["uniform_mm"] - a[l]["uniform_mm"], 6)
        m["corners"] = b["corners"] - a[l]["corners"]
        if not appearance.material(
            frame, m["bends"], m["paired"], m["uniform"], m["corners"]
        ):
            continue
        kept.append(m)

    def score(m):
        return (
            m["bends"],
            m["short"],
            m["uniform"],
            m["paired"],
            m["corners"],
            m["centering"],
            m["diag"],
            -m["movement"],
        )

    kept.sort(key=score, reverse=True)

    def group(items):
        moves = []
        for m in items:
            if any(set(m["ids"]).intersection(o["ids"]) for o in moves):
                continue
            curve = sh.LineString(m["path"])
            if any(
                o["layer"] == m["layer"]
                and curve.distance(sh.LineString(o["path"]))
                < (o["rows"][0][-1] + m["rows"][0][-1]) / 2 + frame["clearance"] + 0.006
                for o in moves
            ):
                continue
            moves.append(m)
        return moves

    choices = defaultdict(list)
    for m in kept:
        if m["bends"]:
            choices["turns"].append(m)
        if m["paired"] or m["uniform"] or m["corners"]:
            choices["paired"].append(m)
        if m["movement"] < 0.125:
            choices["small"].append(m)
        choices["layer" + str(m["layer"])].append(m)
        choices["module:" + m["module"]].append(m)
    groups = [group(kept), group(sorted(kept, key=lambda m: m["movement"]))]
    groups.extend(group(v) for v in choices.values())
    groups.extend([m] for m in kept)
    original = cohesion.measure(lines, vias, frame)
    ranked = {}
    for moves in groups:
        if not moves:
            continue
        proposal = {"lines": _swap(lines, moves), "vias": vias}
        h = _selected(proposal)
        if h in ranked:
            continue
        v = cohesion.measure(proposal["lines"], vias, frame)
        gains = [v[k] - original[k] for k in ("paired_mm", "uniform_mm", "corners")]
        turns = sum(m["bends"] for m in moves)
        if min(gains) < 0 or not appearance.material(frame, turns, *gains):
            continue
        scores = [_metrics(proposal["lines"], vias, frame, l) for l in (0, 1)]
        if any(
            scores[l][k] < a[l][k]
            for k in ("paired_mm", "uniform_mm", "corners")
            for l in (0, 1)
        ):
            continue
        rank = (
            turns,
            sum(m["short"] for m in moves),
            *gains,
            sum(m["centering"] for m in moves),
            sum(m["diag"] for m in moves),
        )
        if appearance.compare(source, proposal, data, frame)["passed"]:
            ranked[h] = (rank, moves, proposal)
    return sorted(ranked.values(), key=lambda x: x[0], reverse=True)[:18], {
        "protected": guard,
        "offers": len(offered),
        "feasible": len(kept),
        "profiles": min(18, len(ranked)),
    }


if __name__ == "__main__":
    from bench import read, write

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    args.out.mkdir(parents=True)
    path = args.base / "plan.json"
    variants, summary = proposals(
        read(args.base / "selected.json"),
        read(args.base / "input.json"),
        read(args.base / "geometry/frame.json"),
        read(path) if path.exists() else None,
    )
    write(
        args.out / "candidates.json",
        {
            "summary": summary,
            "choices": [
                {"rank": rank, "moves": moves, "signature": _selected(proposal)}
                for rank, moves, proposal in variants
            ],
        },
    )
    print(summary)
