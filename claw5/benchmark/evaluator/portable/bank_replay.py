"""Compare a fresh bank-aware search with a verified automatic baseline.

Transfer complete branches between identical terminals only. The planner never
sees the comparison geometry. All changes require native, CAM and return checks.
"""

from collections import defaultdict
from pathlib import Path

import shapely as sh
from portable import (
    appearance,
    bank_plan,
    escape,
    module_select,
    refine,
    route,
    simplify,
)
from portable.verify_bundle import _selected

read, write = route.read, route.write


def guides(stages):
    """Union by actual layer and owner in integer nanometres."""
    result = defaultdict(list)
    for _, plan in stages:
        frame = plan["frame"]
        ox, oy = frame["origin"]
        for side, x, y, u, v, n in bank_plan.segments(plan):
            pts = [
                (round((ox + i / 10) * 1e6), round((oy + j / 10) * 1e6))
                for i, j in ((x, y), (u, v))
            ]
            result[frame["names"][n], side].append(sh.LineString(pts))
    return {k: sh.union_all(v) for k, v in result.items()}


def overlap(rows, targets):
    actual = defaultdict(list)
    for name, x, y, u, v, side, _ in rows:
        if (name, side) in targets:
            actual[name, side].append(
                sh.LineString(
                    [(round(i * 1e6), round(j * 1e6)) for i, j in ((x, y), (u, v))]
                )
            )
    return round(
        sum(sh.union_all(v).intersection(targets[k]).length for k, v in actual.items())
        / 1e6,
        6,
    )


def _branches(board, data, targets):
    """A reusable branch ends on two pads. Vias, taps and width changes split it."""
    pads = defaultdict(list)
    for p in data["pads"]:
        for side in p["layers"]:
            if (p["net"], side) in targets:
                pads[p["net"], side].append(simplify._polygons(p["shapes"]))
    terminals = set()
    fixed = {
        (n, l, simplify._point(x, y)) for n, x, y, *_ in board["vias"] for l in (0, 1)
    }
    lines, ids = [], []
    for i, (n, x, y, u, v, side, w) in enumerate(board["lines"]):
        if (n, side) not in targets:
            continue
        a, b = simplify._point(x, y), simplify._point(u, v)
        for p in (a, b):
            if any(poly.covers(sh.Point(p)) for poly in pads[n, side]):
                terminals.add((n, side, p))
        lines.append((n, a, b, side, w))
        ids.append(i)
    index = defaultdict(list)
    used = set()

    def record(indices, path):
        n, _, _, side, width = lines[indices[0]]
        a, b = sorted((path[0], path[-1]))
        if (n, side, a) in terminals and (n, side, b) in terminals and a != b:
            index[n, side, width, a, b].append(([ids[i] for i in indices], path))

    for indices, path, *_ in simplify._chains(lines, fixed | terminals):
        used.update(indices)
        record(indices, path)
    for i, (_, a, b, _, _) in enumerate(lines):
        if i not in used:
            record([i], [a, b])
    return {k: v[0] for k, v in index.items() if len(v) == 1}


def options(a, b, data, frame, plan, targets):
    guard, _ = escape.protected_nets(a["lines"] + b["lines"], data, plan)
    left, right = (_branches(q, data, targets) for q in (a, b))
    scene = simplify._Scene(
        data,
        frame,
        a["vias"],
        [
            (n, simplify._point(x, y), simplify._point(u, v), l, w)
            for n, x, y, u, v, l, w in a["lines"]
        ],
    )
    candidates = []
    for key in sorted(left.keys() & right.keys()):
        name, side, width = key[:3]
        if name in guard:
            continue
        ids, old = left[key]
        donor, new = right[key]
        if old == new or old == new[::-1]:
            continue
        before, after = escape._shape(old), escape._shape(new)
        if not before or not after or any(v > u + 1e-6 for u, v in zip(before, after)):
            continue
        if not sh.LineString(new).is_simple or not scene.clear(name, side, width, new):
            continue
        if escape._contacts(scene, name, side, width, old, ids) != escape._contacts(
            scene, name, side, width, new, ids
        ):
            continue
        rows = [b["lines"][j] for j in donor]
        gain = overlap(rows, targets) - overlap([a["lines"][i] for i in ids], targets)
        if gain <= 1e-6:
            continue
        candidates.append(
            {
                "ids": ids,
                "rows": rows,
                "net": name,
                "side": side,
                "gain_mm": round(gain, 6),
                "turns": before[0] - after[0],
            }
        )
    groups = defaultdict(list)
    for m in candidates:
        groups[m["net"]].append(m)
    pool = [candidates, *groups.values(), *[[m] for m in candidates]]
    for pair in plan["banks"]["pairs"]:
        pool.append(
            [
                m
                for lane in pair["lanes"]
                for m in groups[plan["frame"]["names"][lane["net"]]]
            ]
        )
    base = module_select._metrics(a, frame)
    kept = {}
    seen = set()
    for group in pool:
        if not group:
            continue
        proposal = {"lines": escape._swap(a["lines"], group), "vias": a["vias"]}
        signature = _selected(proposal)
        if signature in seen:
            continue
        seen.add(signature)
        if not appearance.compare(a, proposal, data, frame)["passed"]:
            continue
        metrics = module_select._metrics(proposal, frame)
        delta = [round(v - u, 6) for u, v in zip(base[0], metrics[0])]
        turns = sum(m["turns"] for m in group)
        benefit = [sum(delta[k::3]) for k in range(3)]
        if min(delta) < 0 or not appearance.material(frame, turns, *benefit):
            continue
        if any(
            module_select.dependencies(
                proposal, {"lines": m["rows"], "vias": []}, frame
            )
            for m in group
        ):
            continue
        kept[signature] = (
            (turns, *benefit, sum(m["gain_mm"] for m in group)),
            group,
            proposal,
        )
    return sorted(kept.values(), key=lambda row: row[0], reverse=True), guard


def evaluate(base, base_cam, trial, dest, *, limit=5):
    base, base_cam, trial, dest = (
        Path(x).resolve() for x in (base, base_cam, trial, dest)
    )
    if not 1 <= limit <= 5 or any(
        dest == p or p in dest.parents for p in (base, base_cam, trial)
    ):
        raise ValueError("Independent destination and bounded budget required")
    dest.mkdir(parents=True)
    refine.check_cam(base, base_cam)
    if not read(base / "result.json")["hard"]:
        raise ValueError("Invalid baseline")
    policy = read(trial / "policy.json")
    if (
        policy["planning"] != "banks"
        or policy["inputs"] != read(base / "policy.json")["inputs"]
    ):
        raise ValueError("Mismatched blank or planning strategy")
    if not read(trial / "result.json")["hard"]:
        blocked = {
            "status": "RETAIN",
            "selected": None,
            "attempts": [],
            "reason": "native",
        }
        write(dest / "decision.json", blocked)
        return blocked
    source = refine.compare_plan._load(base)
    other = refine.compare_plan._load(trial)
    if (
        source["frozen"] != other["frozen"]
        or not source["rules"]
        or not other["rules"]
        or source["profile"] != other["profile"]
    ):
        raise ValueError("Comparison inputs differ")
    stages = module_select._evidence(trial)
    plan = max(stages, key=lambda z: len(z[1]["nets"]))[1]
    targets = guides(stages)
    a, b = source["selected"], other["selected"]
    state = {
        "status": "RETAIN",
        "attempts": [],
        "selected": None,
        "base": _selected(a),
        "trial": _selected(b),
        "target_mm": round(sum(v.length for v in targets.values()) / 1e6, 6),
        "before_mm": overlap(a["lines"], targets),
        "planned_mm": overlap(b["lines"], targets),
    }
    if not targets:
        state["reason"] = "no guides"
    else:
        refine.joint_refine._verify_no_locks(base / "candidate")
        frame = read(base / "geometry/frame.json")
        data = read(base / "input.json")
        offers, guard = options(a, b, data, frame, plan, targets)
        state["offers"] = len(offers)
        cache = {}
        for i, (rank, changes, board) in enumerate(offers[:limit]):
            step = dest / f"trial{i}"
            issue = refine.rebuild(base, step / "run", board, guard, "bank-replay")
            if not issue:
                issue = refine.evaluate(
                    base,
                    base_cam,
                    step / "run",
                    step / "check",
                    step / "cam",
                    step / "ground",
                    cache,
                )
            state["attempts"].append(
                {"rank": rank, "changes": changes, "failed": issue}
            )
            if not issue:
                state.update(status="REVIEW", selected=step.name)
                break
    write(dest / "decision.json", state)
    return state
