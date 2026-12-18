"""Select complete independent routing groups from two fresh searches. No partial nets."""

import shutil
import sys
from collections import defaultdict
from math import dist
from pathlib import Path

import shapely as sh

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from portable import route
from portable.cohesion import measure
from portable.compare_plan import compare
from portable.lanes import protected
from portable.verify_bundle import _selected

read, write = route.read, route.write


def _objects(board):
    for n, x, y, u, v, l, w in board["lines"]:
        yield n, sh.LineString([(x, y), (u, v)]), l, w / 2
    for n, x, y, d, _ in board["vias"]:
        yield n, sh.Point(x, y), -1, d / 2


def dependencies(a, b, frame):
    # A new path might use space occupied by a different net in the
    # control run. In that case both paths must be swapped atomically.
    rows = list(_objects(a))
    tree = sh.STRtree([row[1] for row in rows])
    gap = frame["clearance"]
    radius = max((r[3] for r in rows), default=0.0)
    edges = defaultdict(set)
    for n, x, l, r in _objects(b):
        for j in tree.query(x, predicate="dwithin", distance=radius + gap + r):
            m, y, k, t = rows[j]
            if (
                n != m
                and (l == k or min(l, k) < 0)
                and x.distance(y) < r + t + gap - 1e-6
            ):
                edges[n].add(m)
    return edges


def closure(names, edges):
    result = set(names)
    queue = list(names)
    while queue:
        for n in edges.get(queue.pop(), ()):
            if n not in result:
                result.add(n)
                queue.append(n)
    return frozenset(result)


def replace(a, b, selected):
    return {
        k: [r for r in a[k] if r[0] not in selected]
        + [r for r in b[k] if r[0] in selected]
        for k in ("lines", "vias")
    }


def _metrics(board, frame):
    layers = [
        measure([r for r in board["lines"] if r[5] == l], board["vias"], frame)
        for l in (0, 1)
    ]
    scores = [m[k] for m in layers for k in ("paired_mm", "uniform_mm", "corners")]
    return (
        scores,
        sum(m["total_mm"] for m in layers),
        sum(dist(r[1:3], r[3:5]) < 0.399999 for r in board["lines"]),
    )


def options(a, b, data, frame, plan):
    guard = protected(a["lines"] + b["lines"], data)
    edges = dependencies(a, b, frame)
    jobs = defaultdict(set)
    for r in plan["nets"]:
        if r["kind"] not in ("control", "signal"):
            guard.add(r["name"])
        else:
            jobs[r["group"]].add(r["name"])
    names = {n for g in jobs.values() for n in g} - guard

    def same(n):
        return _selected(replace(dict(lines=[], vias=[]), a, {n})) == _selected(
            replace(dict(lines=[], vias=[]), b, {n})
        )

    names = {n for n in names if not same(n)}
    original, length, short = _metrics(a, frame)

    def axial(lines):
        return sum(
            dist((x, y), (u, v)) for _, x, y, u, v, *_ in lines if x == u or y == v
        )

    floor = axial(a["lines"]) / max(length, 1e-9) - .005

    def evaluate(selected):
        trial = replace(a, b, selected)
        holes = len(a["vias"]) - len(trial["vias"])
        bends = len(a["lines"]) - len(trial["lines"]) - 2 * holes
        if holes < 0 or bends < 0:
            return None
        scores, mm, stubs = _metrics(trial, frame)
        diff = [v - u for u, v in zip(original, scores)]
        if min(diff) < -1e-6 or mm > 1.005 * length or stubs > short:
            return None
        # A union of individually useful module edits may exceed the existing
        # axial-loss limit. Preserve the single native replay for a viable mix.
        if plan.get("strategy") == "shared" and axial(trial["lines"]) < floor * mm - 1e-6:
            return None
        benefit = (
            sum(d * w for d, w in zip(diff, (1, 1.3, 5) * 2)) + holes * 5 + bends * 2
        )
        if benefit < 0.05:
            return None
        return benefit + 0.4 * (length - mm) + short - stubs

    seen = set()
    good = []
    for start in [g & names for g in jobs.values()] + [{n} for n in sorted(names)]:
        s = closure(start, edges)
        if not s or not s <= names or s in seen:
            continue
        seen.add(s)
        score = evaluate(s)
        if score is not None:
            good.append((score, sorted(s)))
    groups = sorted(good, reverse=True)
    used = set()
    for _, group in groups:
        if not used.issuperset(group) and evaluate(used.union(group)) is not None:
            used.update(group)
    return [sorted(used)] + [s for score, s in groups if set(s) != used] if used else []


def materialize(base, dest, board):
    # Rebuild over the original *unrouted* source, refill and sign the
    # actual saved board. No proposed metrics can stand in for a DRC.
    route.stage(base, dest)
    for name in ("input.json", "policy.json", "begin.json"):
        shutil.copyfile(base / name, dest / name)
    shutil.copytree(base / "geometry", dest / "geometry")
    write(dest / "selected.json", board)
    work = dest / "build"
    route.stage(base, work)
    write(work / "selected.json", board)
    added = route.copper(work, "add")
    if added["unconnected"]:
        return False
    out = dest / "candidate"
    route.stage(base, out)
    shutil.copyfile(work / "routed.kicad_pcb", out / "board.kicad_pcb")
    checks = route.bench.inspect_board(out, timeout=330)
    saved = route.copper(out, "saved")
    from portable.verify_bundle import _audit, _clean

    hard = (
        _clean(checks)
        and not saved["unconnected"]
        and saved["layout"] == added["layout"] == read(base / "input.json")["layout"]
    )
    write(
        dest / "result.json",
        dict(
            hard=hard,
            opens=saved["unconnected"],
            checks=checks,
            warnings=_audit(out, checks),
            layout=saved["layout"],
            selection="module-replay",
        ),
    )
    return hard


def _evidence(root):
    import csv

    base = root / "unbundled"
    runs = []
    for p in sorted(base.glob("*/execution.json")):
        stage = p.parent
        receipt = read(p)
        for fname, key in (
            ("plan.json", "plan_sha256"),
            ("dispatch.txt", "command_sha256"),
            ("execution.tsv", "trace_sha256"),
        ):
            if route.digest(stage / fname) != receipt[key]:
                raise ValueError("Changed scheduling evidence")
        plan = read(stage / "plan.json")
        if plan["strategy"] == "shared":
            from portable.dispatch import commands
            from portable.shared import corridors, identity, price_boxes

            data = read(base / "input.json")
            expected = read(base / "policy.json").get("contract_sha256")
            if expected:
                if route.digest(base / "modules.json") != expected:
                    raise ValueError("Saved module contract changed")
                data["module_contract"] = read(base / "modules.json")
            frame = read(stage / "frame.json")
            contract, aliases = identity(data)
            if "banks" in plan or read(base / "policy.json").get("planning") == "banks":
                from portable import bank_plan

                if "banks" not in plan:
                    raise ValueError("Missing bank guides")
                bank_plan.verify(stage, plan, data)
            global_plan = corridors(data, frame, contract, plan["bundles"])
            if (contract != plan["contract"] or aliases != plan["aliases"]
                    or frame != plan["frame"] or global_plan != plan["corridors"]
                    or price_boxes(global_plan, frame) != plan["strips"]
                    or commands(plan) != (stage / "dispatch.txt").read_text(encoding="ascii")):
                raise ValueError("Inconsistent global planning evidence")
        with (stage / "execution.tsv").open() as f:
            actual = [
                (int(r["net"]), int(r["group"]))
                for r in csv.DictReader(f, delimiter="\t")
                if int(r["turn"]) == 1
            ]
        if actual != [(r["id"], r["group"]) for r in plan["nets"]] or receipt[
            "first"
        ] != [n for n, _ in actual]:
            raise ValueError("Incorrect schedule execution")
        runs.append((stage, plan))
    if not runs:
        raise ValueError("No verified planned pass")
    return runs


def _publish(winner, d, decision, stages):
    result = read(winner / "result.json")
    for key in ("candidate", "geometry"):
        if (winner / key).is_dir():
            shutil.copytree(winner / key, d / key)
    for file in (
        "board.kicad_pcb",
        "board.kicad_pro",
        "board.kicad_dru",
        "input.json",
        "begin.json",
        "selected.json",
        "policy.json",
    ):
        if (winner / file).is_file():
            shutil.copyfile(winner / file, d / file)
    if stages:
        main = max(stages, key=lambda run: len(run[1]["nets"]))[0]
        for name in (
            "plan.json",
            "plan.html",
            "dispatch.txt",
            "execution.tsv",
            "execution.json",
        ):
            shutil.copyfile(main / name, d / name)
        decision["active_pass"] = main.name
        decision["passes"] = [
            dict(stage=p.name, **read(p / "execution.json")) for p, plan in stages
        ]
    from portable.verify_bundle import _audit

    _audit(d / "candidate", result["checks"])
    decision.update(
        result_sha256=route.digest(winner / "result.json"),
        route_sha256=_selected(read(winner / "selected.json")),
    )
    write(d / "decision.json", decision)
    result["planning"] = decision["selection"]
    write(d / "result.json", result)
    return result


def finish(base, trial, d, alternative=None, *, replay_limit=1):
    """Publish the best passing route with direct trace links; never copy a failed attempt."""
    base, trial, d = map(lambda p: Path(p).resolve(), (base, trial, d))
    if type(replay_limit) is not int or not 1 <= replay_limit <= 4:
        raise ValueError("Module replay budget must be between one and four")
    attempts = [trial] + ([Path(alternative).resolve()] if alternative else [])
    if any(d == p or p in d.parents for p in [base, *attempts]):
        raise ValueError("Independent destination required")
    d.mkdir(parents=True, exist_ok=True)
    if any(
        (d / p).exists()
        for p in ("result.json", "decision.json", "candidate", "evaluation")
    ):
        raise FileExistsError("Use a new run directory")
    if not read(base / "result.json")["hard"]:
        raise ValueError("No validated control board")
    original = read(base / "selected.json")
    decision = dict(selection="control", trials=[], nets=[])
    winner = base
    stages = []
    donor = None
    for index, root in enumerate(attempts):
        folder = d / "evaluation" / str(index)
        rows = _evidence(root)
        if not stages:
            stages = rows
        verdict = compare(base, root, folder / "whole")
        decision["trials"].append(
            dict(
                index=index,
                failed=[k for k, v in verdict["gates"].items() if not v],
                failure=verdict.get("failure"),
                accepted=verdict["accepted"],
                result_sha256=route.digest(root / "result.json"),
            )
        )
        if verdict["accepted"]:
            winner = root
            decision.update(selection="planned", source=index)
            stages = rows
            break
        if not all(
            verdict["gates"].get(k)
            for k in (
                "same_inputs",
                "same_profile",
                "before.native",
                "before.replay",
                "after.native",
                "after.replay",
                "after.rules",
                "after.layout",
                "before.layout",
                "before.rules",
            )
        ):
            raise ValueError("Invalid comparison evidence; see evaluation")
        plan = max(rows, key=lambda run: len(run[1]["nets"]))[1]
        eligible = options(
            original,
            read(root / "selected.json"),
            read(root / "input.json"),
            read(base / "geometry/frame.json"),
            plan,
        )
        write(folder / "groups.json", eligible)
        if eligible and donor is None:
            donor = root, index, eligible[:replay_limit], rows
    if winner == base and donor:
        root, index, proposals, rows = donor
        decision.update(replay_limit=replay_limit, replays=[])
        for number, group in enumerate(proposals):
            # Restart each atomic replacement from the verified control,
            # including the original copper of every failed group.
            suffix = str(number + 1) if number else ""
            path = d / "evaluation" / ("mix" + suffix)
            record = dict(source=index, nets=group, path=path.name, accepted=False)
            decision["replays"].append(record)
            decision["proposed"] = dict(source=index, nets=group)
            board = replace(original, read(root / "selected.json"), group)
            if materialize(base, path, board):
                check = compare(base, path, d / "evaluation" / ("module" + suffix))
                if check["accepted"]:
                    winner = path
                    record["accepted"] = True
                    decision.update(selection="modules", source=index, nets=group)
                    stages = rows
                    break
                record["rejected"] = check.get("failure") or [
                    k for k, v in check["gates"].items() if not v
                ]
            else:
                record["rejected"] = "native"
        if winner == base:
            decision["rejected_mix"] = record["rejected"]
    return _publish(winner, d, decision, stages)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("base", "trial", "dest"):
        parser.add_argument(key, type=Path)
    parser.add_argument("--alternative", type=Path)
    parser.add_argument("--replay-limit", type=int, choices=range(1, 5), default=1)
    opt = parser.parse_args()
    finish(opt.base, opt.trial, opt.dest, opt.alternative, replay_limit=opt.replay_limit)
