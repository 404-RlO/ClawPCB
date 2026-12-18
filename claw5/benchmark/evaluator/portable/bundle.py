"""Collect fixed-layout routes into lanes and revalidate the selected board in KiCad."""

import argparse
import shutil
import sys
from collections import Counter
from itertools import product
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from portable import route
from portable.verify_bundle import _areas, _audit, _selected, verify

read, write = route.read, route.write

# Target centre spacing in multiples of width + clearance. Sweep both orders.
PROFILES = (
    dict(factor=1.60, reverse=True, splice=True, steps=3),
    dict(factor=1.68, reverse=True, steps=2),
    dict(factor=1.52, reverse=False, splice=True, steps=3, prealign=True),
    dict(factor=1.42, reverse=False, steps=2),
)
KEYS = ("paired_mm", "uniform_mm", "corners")


def gain(a, b):
    changes = [b[k] - a[k] for k in KEYS]
    if min(changes) < -1e-5 or max(changes) < 0.1:
        return 0.0
    return changes[0] + 1.3 * changes[1] + 5 * changes[2]


def safe(r):
    if not r["hard"]:
        return False
    a, b = r["before"], r["after"]
    return (
        all(b[k] <= a[k] for k in ("bends", "short", "right"))
        and b["mm"] <= 1.005 * a["mm"]
        and b["hv_pct"] >= a["hv_pct"] - 0.5
        and all(
            v >= -0.01
            for sides in r["ground"]["delta"].values()
            for v in sides.values()
        )
    )


def _areas_fast(c):
    totals = Counter()
    for z in c["zones"]:
        totals[z["net"], z["side"]] += z["area"]
    return {n: {"F.Cu": totals[n, 0], "B.Cu": totals[n, 1]} for n, _ in totals}


def _signature(lines):
    return _selected(dict(lines=lines, vias=[]))


def pool(base, dest, source, data, frame):
    from portable.align import align
    from portable.cohesion import measure
    from portable.lanes import protected, search

    lines, vias = source["lines"], source["vias"]
    guard = protected(lines, data)
    data = dict(data, protected_nets=sorted(guard))

    def locked(rows):
        return _signature([r for r in rows if r[0] in guard])

    def layer(rows, side):
        return [r for r in rows if r[5] == side]

    a = measure(lines, vias, frame)
    old = _areas_fast(read(base / "candidate/saved.json"))
    choices = [{"original": layer(lines, i)} for i in range(2)]
    known = [{_signature(side["original"])} for side in choices]
    history = []
    for index, profile in enumerate(PROFILES):
        label = f"p{index}"
        opts = profile.copy()
        trial = (
            align(lines, vias, data, frame, bundles_only=True)
            if opts.pop("prealign", False)
            else lines
        )
        trial, trace = search(trial, vias, data, frame, **opts)
        if locked(lines) != locked(trial):
            raise ValueError("Protected routes changed")
        parts = [layer(trial, i) for i in range(2)]
        signs = list(map(_signature, parts))
        if all(k in known[i] for i, k in enumerate(signs)):
            continue
        # Screening only. The final check unions overlapping ground pours.
        folder = dest / "profiles" / label
        route.stage(base, folder)
        write(folder / "selected.json", dict(lines=trial, vias=vias))
        write(folder / "trace.json", trace)
        probe = route.copper(folder, "add")
        delta = _areas(old, _areas_fast(probe))[0]["delta"]
        history.append(dict(label=label, delta=delta, opens=probe["unconnected"]))
        if probe["unconnected"]:
            continue
        for i, key in enumerate(("F.Cu", "B.Cu")):
            if signs[i] in known[i] or any(v[key] < -0.01 for v in delta.values()):
                continue
            original = choices[i]["original"]
            if not gain(measure(original, vias, frame), measure(parts[i], vias, frame)):
                continue
            known[i].add(signs[i])
            choices[i][label] = parts[i]
    ranked = []
    # Vias never move. Each layer can be selected independently, but budgets
    # and native routing checks are always applied to the complete board.
    for left, right in product(*choices):
        if left == right == "original":
            continue
        rows = choices[0][left] + choices[1][right]
        b = measure(rows, vias, frame)
        score = gain(a, b)
        if not score or b["total_mm"] > a["total_mm"] * 1.005:
            continue
        ranked.append((score, left, right, b, rows))
    from portable.register import register

    # Solve the shared pitch as one transaction, keeping the unregistered
    # version available if a ground pour or native check rejects the group.
    front, back, initial = ("original", "original", lines)
    if ranked:
        _, front, back, _, initial = max(ranked)
    trial, trace = register(initial, vias, data, frame)
    if trace:
        if locked(trial) != locked(lines):
            raise ValueError("Group moved a protected route")
        b = measure(trial, vias, frame)
        score = gain(a, b)
        if score and b["total_mm"] <= a["total_mm"] * 1.005:
            ranked.append((score, front, back, b, trial))
            write(
                dest / "registration.json",
                dict(trace=trace, route_sha256=_signature(trial)),
            )
    return a, sorted(ranked, key=lambda row: row[:3], reverse=True), history


def improve(base, dest):
    base, dest = Path(base).resolve(), Path(dest).resolve()
    if base == dest or base in dest.parents or dest in base.parents:
        raise ValueError("Separate run and output directories required")
    result = read(base / "result.json")
    if not result["hard"]:
        raise ValueError("Needs a verified routed board")
    _audit(base / "candidate", result["checks"])
    if any(
        route.digest(base / k) != v
        for k, v in read(base / "policy.json")["inputs"].items()
    ):
        raise ValueError("Run no longer matches its frozen input")
    source = read(base / "selected.json")
    data = read(base / "input.json")
    frame = read(next(base.glob("*/frame.json")))
    route.stage(base, dest)
    for name in ("input.json", "policy.json", "begin.json"):
        if (base / name).exists():
            shutil.copyfile(base / name, dest / name)
    write(dest / "geometry/frame.json", frame)
    a, ranked, history = pool(base, dest, source, data, frame)
    decision = dict(
        before=a,
        after=a,
        selection="original",
        profiles=PROFILES,
        screen=history,
        attempts=[],
        code={p.name: route.digest(p) for p in route.HERE.glob("*.py")},
    )
    registration = dest / "registration.json"
    signature = read(registration)["route_sha256"] if registration.exists() else None
    winner = base
    for i, (_, front, back, b, lines) in enumerate(ranked[:3]):
        attempt = dest / f"try{i}"
        write(attempt / "selected.json", dict(lines=lines, vias=source["vias"]))
        report = verify(base, attempt)
        approved = safe(report) and report["before"]["route_sha256"] == _selected(
            source
        )
        decision["attempts"].append(
            dict(
                name=attempt.name,
                front=front,
                back=back,
                registered=signature == _signature(lines),
                proposed=b,
                accepted=approved,
                gates=report["gates"],
                failure=report.get("failure"),
            )
        )
        if approved:
            winner = attempt
            decision.update(after=b, selection=attempt.name)
            result.update(
                checks=report["after"]["checks"],
                warnings=report["warnings"]["after"],
                opens=report["after"]["opens"],
                layout=report["after"]["layout"],
            )
            break
    shutil.copytree(winner / "candidate", dest / "candidate")
    shutil.copyfile(winner / "selected.json", dest / "selected.json")
    if winner != base:
        saved = route.copper(dest / "candidate", "saved")
        if saved["unconnected"] or saved["layout"] != result["layout"]:
            raise ValueError("Invalid final copy")
    _audit(dest / "candidate", result["checks"])
    write(dest / "decision.json", decision)
    result["bundle"] = decision["selection"]
    write(dest / "result.json", result)
    print(
        dest.name,
        "lanes",
        decision["selection"],
        a["paired_mm"],
        "->",
        decision["after"]["paired_mm"],
        flush=True,
    )
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", help="verified directory from route-fixed")
    parser.add_argument("dest", help="fresh output directory outside base")
    improve(**vars(parser.parse_args()))
