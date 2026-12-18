"""Jointly register two constrained paths in a routed, fixed-placement KiCad run.

Both shoulders move at once. There is no pad, via, layer, heading, net or width
change. The geometry pool is a screen only. Native tests, CAM and a separate
per-pad return audit are needed before adopting any result.
"""

import argparse
import re
import shutil
import sys
from collections import defaultdict
from itertools import combinations, pairwise
from math import dist, hypot
from pathlib import Path

import shapely as sh

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from portable import (
    align,
    appearance,
    cam,
    cohesion,
    compare_plan,
    lanes,
    route,
    verify_bundle,
)
from portable.simplify import _chains, _direction, _point

EPS = 1e-6
KEYS = ("paired_mm", "uniform_mm", "corners")
read, write = route.read, route.write


def _pairs(lines, frame):
    """Hold every original neighbour pair, even when increase elsewhere is larger."""
    runs = cohesion._runs(lines, set(frame.get("ground_nets", ())))
    groups = defaultdict(list)
    for i, r in enumerate(runs):
        groups[r.layer, r.axis].append(i)
    spans = defaultdict(float)
    for ids in groups.values():
        for i, j, intervals in cohesion._adjacent(ids, runs, frame["clearance"]):
            a, b = runs[i], runs[j]
            spans[a.layer, a.axis, a.net, b.net] += cohesion._length(intervals)
    return spans


def _delta(before, after):
    return [round(after[k] - before[k], 6) for k in KEYS]


def _score(gain):
    return gain[0] + 1.3 * gain[1] + 5 * gain[2]


def _work(lines, data, plan):
    # A plan is allowed to remove eligible nets, never to clear a denial.
    blocked = lanes.protected(lines, data)
    blocked.update(data.get("locked_nets", ()))
    # Reject analogue connectors on any board. A matching family alone
    # cannot authorize moving headphone or microphone circuits.
    for pad in data["pads"]:
        if re.search(r"TRRS|AUDIO|HEADPHONE|MICROPHONE", pad.get("value", "").upper()):
            blocked.add(pad["net"])
    for row in lines:
        token = re.sub("[^A-Z0-9]", "", row[0].upper())
        if re.fullmatch(r"V(IN|OUT|IO)|V?BAT(T|TERY)?|ISET|SYS(RAW|FUSED|SW)", token):
            blocked.add(row[0])
    graph = plan.get("contract", {})
    blocked.update(graph.get("protected", ()))
    blocked.update(n for group in graph.get("pairs", ()) for n in group)
    for n, row in graph.get("nets", {}).items():
        if row["kind"] not in ("signal", "control"):
            blocked.add(n)
    return {
        r["name"]: r
        for r in plan["nets"]
        if r["kind"] in ("signal", "control") and r["name"] not in blocked
    }


def _together(a, b):
    if a["name"] == b["name"]:
        return False
    return bool(
        (a.get("family") and a["family"] == b.get("family"))
        or (
            a.get("group") is not None
            and a["group"] == b.get("group")
            and a.get("module")
            and a["module"] == b.get("module")
        )
    )


def _translate(path, vectors, amount):
    """Only shift the two shared vertices, keeping fixed endpoints and tangents."""
    trial = align._shift(path, vectors, amount)
    for (a, b), (x, y), direction in zip(pairwise(path), pairwise(trial), vectors):
        if _direction(x, y) != direction:
            return None
        if dist(x, y) < min(0.4, dist(a, b)) - EPS:
            return None
        dx, dy = abs(x[0] - y[0]), abs(x[1] - y[1])
        if min(dx, dy) > EPS and abs(dx - dy) > EPS:
            return None
    return trial


def _lengths(path):
    parts = [(dist(a, b), a[0] == b[0] or a[1] == b[1]) for a, b in pairwise(path)]
    return (sum(d for d, _ in parts), sum(d for d, axial in parts if not axial))


def _geometry(index, i, amount):
    ids, path, vectors = index.eligible[i]
    trial = _translate(path, vectors, amount)
    if not trial:
        return None
    return _window(index, ids, path, trial)


def _window(index, ids, path, trial):
    name, _, _, side, w = index.rows[ids[0]]
    if path[0] != trial[0] or path[-1] != trial[-1]:
        return None
    for (a, b), (x, y) in zip(pairwise(path), pairwise(trial)):
        if (
            _direction(a, b) != _direction(x, y)
            or dist(x, y) < min(0.4, dist(a, b)) - EPS
        ):
            return None
        if (
            x[0] != y[0]
            and x[1] != y[1]
            and abs(abs(x[0] - y[0]) - abs(x[1] - y[1])) > 1e-8
        ):
            return None
    scene = index.scene
    line = sh.LineString(trial)
    if not line.is_simple:
        return None
    if w not in scene.inner:
        scene.inner[w] = scene.boundary.buffer(
            -scene.frame.get("edge", 0) - w / 2 - 0.006
        )
    if not scene.inner[w].covers(line):
        return None
    old = sh.LineString(path)
    blocked = set()
    for j in scene.tree.query(line, predicate="dwithin", distance=scene.radius + w / 2):
        obj, net, layers, gap, kind = scene.obstacles[j]
        if side not in layers or (isinstance(kind, int) and kind in ids):
            continue
        if net == name:
            if kind in ("pad", "via"):
                # Preserving endpoints suffices for ordinary contacts but
                # do not introduce a new, non-terminal pad connection.
                rad = (
                    0 if kind == "pad" else scene.via_radius[net, _point(obj.x, obj.y)]
                )
                if line.distance(obj) <= rad + w / 2 + 0.006 < old.distance(obj):
                    return None
            if isinstance(kind, int):
                _, a, b, _, other = index.rows[kind]
                if path[0] in (a, b) or path[-1] in (a, b):
                    continue
                if line.distance(obj) < (other + w) / 2 + 0.006:
                    return None
            continue
        if line.distance(obj) + EPS < gap + w / 2 + 0.006:
            if not isinstance(kind, int):
                return None
            blocked.add(kind)
    changes = {k: [name, *a, *b, side, w] for k, (a, b) in zip(ids, pairwise(trial))}
    lengths = tuple(v - u for u, v in zip(_lengths(path), _lengths(trial)))
    return changes, line, blocked, lengths


def _legal(a, b, pitch):
    if not (a and b):
        return
    A, x, left, la = a
    B, y, right, lb = b
    if not left.issubset(B) or not right.issubset(A):
        return
    # The original envelopes are no longer obstacles. The new paths must
    # clear each other and must jointly preserve both length and axial share.
    if x.distance(y) < pitch + 0.006 - EPS:
        return
    if max(*la, *lb) > EPS:
        return
    return {**A, **B}


def _coverage(a, b, pitch):
    total = 0
    for p in a:
        for q in b:
            d, u, l, h = p
            e, v, x, y = q
            if d != e:
                continue
            gap = abs(u - v)
            length = min(h, y) - max(l, x)
            if pitch - EPS <= gap <= 2 * pitch + EPS and length + EPS >= max(
                1, 3 * gap
            ):
                total += length
    return total


def _targets(index, i, j, pitch):
    """Move a parallel pair together, or exchange width between their shoulders."""
    a, p, x, y = index.spans[i]
    b, q, u, v = index.spans[j]
    if a != b or abs(q - p) > 5 * pitch or min(y, v) - max(x, u) < -pitch:
        return
    # Project signed lane offsets back onto each incoming tangent.
    slopes = []
    for k in (i, j):
        h, _, _ = index.eligible[k][2]
        slopes.append((a[0] * h[1] - a[1] * h[0]) / hypot(*a))
    sa, sb = slopes
    if not sa or not sb:
        return
    steps = [0.08, 0.15, 0.25, 0.4, 0.6, 0.8, 1.0, 1.35, 1.7, 2.0]
    choices = set()
    for tick in steps:
        for direction in (-1, 1):
            shift = direction * tick * pitch
            for other in (-shift, shift):
                choices.add((shift / sa, other / sb))
    for target in (1.22, 1.4, 1.6, 1.8, 1.92):
        delta = q - p - (1 if q > p else -1) * pitch * target
        for ratio in (0.25, 0.5, 0.75):
            choices.add((ratio * delta / sa, (ratio - 1) * delta / sb))
    for left, right in sorted({(round(l, 6), round(r, 6)) for l, r in choices}):
        if min(abs(left), abs(right)) < 0.01:
            continue
        if (q - p) * (q - p + sb * right - sa * left) <= 0:
            continue
        yield left, right


def _apply(lines, edits):
    return [edits.get(i, r) for i, r in enumerate(lines)]


def _options(index, groups):
    usable = [i for i in index.eligible if index.rows[i][0] in groups]
    cache = {}

    def moved(i, amount):
        key = i, amount
        if key not in cache:
            cache[key] = _geometry(index, i, amount)
        return cache[key]

    for i, j in combinations(usable, 2):
        name, _, _, side, w = index.rows[i]
        other, _, _, layer, width = index.rows[j]
        if side != layer or w != width or not _together(groups[name], groups[other]):
            continue
        pitch = w + index.gap
        before = _coverage(
            *[[index.spans[k] for k in index.eligible[t][0]] for t in (i, j)], pitch
        )
        local = []
        for left, right in _targets(index, i, j, pitch):
            a, b = moved(i, left), moved(j, right)
            trial = _legal(a, b, pitch)
            if not trial:
                continue
            spans = [
                [align._coordinates(line[1:3], line[3:5]) for line in t[0].values()]
                for t in (a, b)
            ]
            gain = _coverage(*spans, pitch) - before
            if gain < -EPS:
                continue
            local.append((gain, -abs(left) - abs(right), left, right, trial))
        # Permit equal-coverage shifts to reveal a third, previously uneven neighbour.
        for gain, _, left, right, trial in sorted(local, reverse=True)[:14]:
            yield (
                {
                    "nets": [name, other],
                    "ids": [i, j],
                    "side": side,
                    "shifts": [left, right],
                    "local_mm": gain,
                },
                trial,
            )


def _solve(left, right, index, pitch):
    """Optimize two chains in one linear program at fixed headings.

    For each interior segment, sliding its two ends along adjoining
    rays is a continuous degree of freedom. Superimpose those shifts
    and constrain the length of every shared interval by its four ends.
    """
    import numpy as np
    from scipy.optimize import linprog

    n = len(left[0])
    k = n - 2
    dim = 2 * k + n
    constraints = []
    upper = []

    # Last column contains the constant term of an affine expression.
    def value(x):
        a = np.zeros(dim + 1)
        a[-1] = x
        return a

    def unit(i):
        a = value(0)
        a[i] = 1
        return a

    def nonpositive(a):
        constraints.append(a[:-1])
        upper.append(-a[-1])

    def move(chain, start):
        ids, path = chain
        points = np.array([[value(x), value(y)] for x, y in path])
        for i in range(k):
            a, b, c, d = path[i : i + 4]
            h, r = _direction(a, b), _direction(c, d)
            for j, (dx, dy), sign in ((i + 1, h, 1), (i + 2, r, 1 if h == r else -1)):
                points[j, 0] += unit(i + start) * (sign * dx)
                points[j, 1] += unit(i + start) * (sign * dy)
        total = value(0)
        diagonal = value(0)
        spans = []
        for i, e in enumerate(ids):
            (x, y), _, lo, hi = index.spans[e]

            def project(q, axis=(x, y)):
                return (axis[0] * q[0] + axis[1] * q[1]) / hypot(*axis)

            l, h = sorted(
                (project(points[i]), project(points[i + 1])), key=lambda a: a[-1]
            )
            offset = (x * points[i, 1] - y * points[i, 0]) / hypot(x, y)
            length = h - l
            diff = length - value(hi - lo)
            nonpositive(value(min(0.405, hi - lo)) - length)
            total += diff
            if x and y:
                nonpositive(length - value(max(3.0, hi - lo)))
                diagonal += diff
            spans.append((offset, l, h))
        nonpositive(total)
        nonpositive(diagonal)
        return spans, points

    aa, pa = move(left, 0)
    bb, pb = move(right, k)
    gain = value(0)
    by_axis = defaultdict(lambda: value(0))
    prev = None
    for i, ((o, x, y), (t, u, v)) in enumerate(zip(aa, bb)):
        gap = (o - t) * np.sign(o[-1] - t[-1])
        old = min(y[-1], v[-1]) - max(x[-1], u[-1])
        if not (pitch <= gap[-1] <= 2 * pitch and old >= max(1, 3 * gap[-1]) - EPS):
            prev = None
            continue
        nonpositive(gap - value(2 * pitch - 0.0005))
        nonpositive(value(max(pitch + 0.01, gap[-1] * 0.92)) - gap)
        overlap = unit(i + 2 * k)
        for end in (y, v):
            for begin in (x, u):
                nonpositive(overlap + begin - end)
        nonpositive(value(1.001) - overlap)
        nonpositive(3 * gap + value(0.0001) - overlap)
        if prev is not None:
            # Preserve an existing constant pitch through diagonal shoulders.
            limit = value(abs(prev[-1] - gap[-1]))
            nonpositive(gap - prev - limit)
            nonpositive(prev - gap - limit)
        prev = gap
        by_axis[index.spans[left[0][i]][0]] += overlap - value(old)
        gain += overlap - value(old)
    for e in by_axis.values():
        nonpositive(-e)
    result = linprog(
        -gain[:-1],
        A_ub=constraints,
        b_ub=upper,
        bounds=[(-pitch, pitch)] * (2 * k) + [(0, None)] * n,
        method="highs",
    )
    if result.success:
        amounts = np.r_[result.x, 1]
        if gain @ amounts > 0.02:
            yield amounts[: 2 * k], pa, pb


def _chains_joint(index, groups):
    """Match finite runs of two actual conductors, in either trace orientation."""
    fixed, terminals = index.scene.anchors(index.rows)
    chains = []
    for ids, path, *_ in _chains(index.rows, fixed | terminals):
        if (
            4 <= len(ids) <= 12
            and all(i in index.eligible for i in ids[1:-1])
            and index.rows[ids[0]][0] in groups
        ):
            chains.append((ids, path))
    for a, b in combinations(chains, 2):
        name, _, _, side, w = index.rows[a[0][0]]
        other, _, _, layer, width = index.rows[b[0][0]]
        if side != layer or w != width or not _together(groups[name], groups[other]):
            continue
        axes = [index.spans[i][0] for i in a[0]]
        if axes != [index.spans[i][0] for i in b[0]]:
            b = (b[0][::-1], b[1][::-1])
            if axes != [index.spans[i][0] for i in b[0]]:
                continue
        pitch = w + index.gap
        old = _coverage(*[[index.spans[i] for i in c[0]] for c in (a, b)], pitch)
        if old < 2 * pitch:
            continue
        for coefficients, pa, pb in _solve(a, b, index, pitch):
            for factor in (1.0, 0.75, 0.5, 0.25):
                steps = (coefficients * factor).round(6)
                if not all(
                    any(abs(v) > 0.01 for v in part)
                    for part in (steps[: len(a[0]) - 2], steps[len(a[0]) - 2 :])
                ):
                    continue
                values = [*steps, *([0] * len(a[0])), 1]
                paths = [
                    [_point(float(x), float(y)) for x, y in matrix @ values]
                    for matrix in (pa, pb)
                ]
                trial = _legal(
                    *[_window(index, *c, p) for c, p in zip((a, b), paths)], pitch
                )
                if trial:
                    yield (
                        {
                            "nets": [name, other],
                            "ids": [a[0], b[0]],
                            "side": side,
                            "solver": "synchronized",
                            "shifts": steps.tolist(),
                        },
                        trial,
                    )


def pool(lines, vias, data, frame, plan):
    """Collect independently remeasured paired proposals. No individual net is committed."""
    groups = _work(lines, data, plan)
    index = align._Plan(lines, vias, data, frame)
    rows = [[t for t in lines if t[5] == side] for side in range(2)]
    orig = [cohesion.measure(layer, vias, frame) for layer in rows]
    pairs = _pairs(lines, frame)
    plans = []
    from itertools import chain

    for detail, trial in chain(_options(index, groups), _chains_joint(index, groups)):
        side = detail["side"]
        selected = _apply(lines, trial)
        layer = [t for t in selected if t[5] == side]
        delta = _delta(orig[side], cohesion.measure(layer, vias, frame))
        if min(delta) < 0 or max(delta) < 0.05:
            continue
        new = _pairs(layer, frame)
        if any(n[0] == side and new[n] + 1e-5 < length for n, length in pairs.items()):
            continue
        if not appearance.compare(
            {"lines": lines, "vias": vias},
            {"lines": selected, "vias": vias},
            data,
            frame,
        )["passed"]:
            continue
        detail.update(gain=delta)
        plans.append((detail, trial))
    plans.sort(
        key=lambda p: (-_score(p[0]["gain"]), sum(abs(v) for v in p[0]["shifts"]))
    )
    return plans


def _verify_no_locks(candidate):
    """Check native tracks, including their parent group locks."""
    import subprocess

    code = (
        "import sys,pcbnew as p,wx;wx.DisableAsserts();"
        # Headless wx logging avoids a modal warning during LoadBoard.
        "sink=wx.LogStderr();wx.Log.SetActiveTarget(sink);"
        "b=p.LoadBoard(sys.argv[1]);"
        "sys.exit(int(any(t.IsLocked() for t in b.GetTracks())))"
    )
    subprocess.run(
        [
            route.bench.KPY,
            "-B",
            "-W",
            "ignore",
            "-c",
            code,
            str(candidate / "board.kicad_pcb"),
        ],
        timeout=90,
        check=True,
        capture_output=True,
    )


def _base(policy, case, old_cam):
    base = Path(policy["cases"][case]["base"]).resolve()
    config = policy["cases"][case]
    run = compare_plan._load(base)
    graph = (base / config["plan"]).resolve() if config.get("plan") else None
    if graph and base not in graph.parents:
        raise ValueError("Plan is not part of the original run")
    old = read(old_cam / "cam.json")
    source = run["selected"]
    checks = run["result"]["checks"]
    locked = {
        base / "geometry/frame.json": "frame",
        base / "selected.json": "selected",
        base / "input.json": "input",
    }
    if graph:
        locked[graph] = "plan_sha"
    if not (
        old["status"] == "REVIEW"
        and old["source"] == config["board"] == checks["artifacts"]["board.kicad_pcb"]
        and old["inputs"] == config["blank"]
        and old["layout"] == run["data_layout"]
        and not any(old[k] for k in ("missing", "opens", "shorts", "unconnected"))
        and old["artifacts"] == route.bench.hashes(old_cam / "export")
        and old["selected_sha256"] == config["selected"]
        and run["rules"]
        and run["result"]["hard"]
        and verify_bundle._clean(checks)
        and config["blank"] == run["frozen"]
        and config["routes"] == verify_bundle._selected(source)
        and all(route.digest(p) == config[k] for p, k in locked.items())
    ):
        raise ValueError("Blocked, stale or different original run")
    _verify_no_locks(base / "candidate")
    if graph:
        return base, source, read(graph)
    from portable.shared import identity

    contract, _ = identity(read(base / "input.json"))
    nets = [
        {
            "name": n,
            "kind": r["kind"],
            "family": r["family"],
            "group": r["modules"],
            "module": r["modules"],
        }
        for n, r in contract["nets"].items()
    ]
    return base, source, {"contract": contract, "nets": nets}


def _attempt(base, trial, lines, source, proposal):
    trial.mkdir(parents=True)
    write(trial / "selected.json", {"lines": lines, "vias": source["vias"]})
    write(
        trial / "proposal.json",
        {
            "edits": proposal,
            "source": route.digest(base / "selected.json"),
            "code": {p.name: route.digest(p) for p in route.HERE.glob("*.py")},
        },
    )
    verification = verify_bundle.verify(base, trial)
    report = {
        "accepted": False,
        "proposal": proposal,
        "native": verification["gates"],
        "source_verified": verification["before"].get("route_sha256")
        == verify_bundle._selected(source),
    }
    if not (verification["hard"] and report["source_verified"]):
        report["failure"] = verification.get("failure", "native gates")
        return report
    for file in (
        *verify_bundle.FILES,
        "input.json",
        "policy.json",
        "begin.json",
        "geometry/frame.json",
    ):
        if (base / file).is_file():
            (trial / file).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(base / file, trial / file)
    after = verification["after"]
    route.copper(trial / "candidate", "saved")
    write(
        trial / "result.json",
        {
            "hard": True,
            "checks": after["checks"],
            "layout": after["layout"],
            "opens": after["opens"],
            "warnings": verification["warnings"]["after"],
            "selection": "joint",
        },
    )
    cmp = compare_plan.compare(base, trial, trial.parent / (trial.name + "-compare"))
    report["comparison"] = cmp["gates"]
    if not cmp["before"]:
        report["failure"] = cmp.get("failure", "comparison incomplete")
        return report
    extra = {}
    for layer, metrics in cmp["before"]["layers"].items():
        fresh = cmp["after"]["layers"][layer]
        for key in ("bends", "short", "right", "tracks", "mm", "hv_pct"):
            extra[layer + "." + key] = (
                fresh[key] >= metrics[key]
                if key == "hv_pct"
                else fresh[key] <= metrics[key]
            )
    report["layer_gates"] = extra
    if not (cmp["accepted"] and all(extra.values())):
        return report
    actual = cam.check(trial, trial.parent / (trial.name + "-cam"))
    report.update(accepted=actual["status"] == "REVIEW", cam=actual["status"])
    return report


def run(root, case, old_cam, rank=0, preview=False):
    root = Path(root).resolve()
    policy = read(root / "policy.json")
    if not case.isalnum() or not 0 <= rank < policy["budget"]["profile_limit"]:
        raise ValueError("Invalid case or proposal rank")
    dest = root / case
    if any(read(p).get("accepted") for p in dest.glob("try*/outcome.json")):
        raise ValueError("Previous proposal passed. Check return paths before adopting")
    limit = min(policy["budget"]["max_native_per_case"], 3)
    index = len([p for p in dest.glob("try[0-9]") if p.is_dir()])
    if index >= limit:
        raise ValueError("Native budget used")
    base, source, plan = _base(policy, case, Path(old_cam))
    if base == dest or base in dest.parents or dest in base.parents:
        raise ValueError("Use an independent work directory")
    data = read(base / "input.json")
    frame = read(base / "geometry/frame.json")
    proposals = pool(source["lines"], source["vias"], data, frame, plan)
    proposals = [
        (info, edits)
        for info, edits in proposals
        if appearance.material(frame, 0, *info["gain"])
    ]
    print(case, "pool", len(proposals), flush=True)
    if preview or rank >= len(proposals):
        print([d for d, _ in proposals[:5]])
        return
    trial = dest / ("try" + str(index))
    detail, edits = proposals[rank]
    result = _attempt(base, trial, _apply(source["lines"], edits), source, detail)
    result.update(
        rank=rank,
        screened=len(proposals),
        policy=route.digest(root / "policy.json"),
        checks_pending=[
            "per-pad returns",
            "manual manufacturing and electrical review",
        ],
    )
    write(trial / "outcome.json", result)
    print(case, trial.name, result)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "root", type=Path, help="study folder containing frozen policy.json"
    )
    parser.add_argument("case")
    parser.add_argument(
        "old_cam", type=Path, help="independent baseline CAM receipt directory"
    )
    parser.add_argument("--rank", type=int, default=0)
    parser.add_argument("--preview", action="store_true")
    settings = parser.parse_args()
    result = run(**vars(settings))
    if not settings.preview and not (result and result["accepted"]):
        sys.exit(1)
