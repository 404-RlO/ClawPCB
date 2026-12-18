"""Rebuild local alternatives from a verified automatic route and audit each in KiCad.

Usage: refine.py BASE BEFORE_CAM DEST. BASE contains the blank, prior auto route
and native receipts. DEST must be new. No edits to the source or a reference.
"""

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from bench import digest, read, write
from portable import appearance, cam, compare_plan, escape, joint_refine, route, shared
from portable import verify_bundle as audit


def protected(rows, keys):
    return audit._selected({"lines": [r for r in rows if r[0] in keys], "vias": []})


def layer_failures(report):
    problems = []
    for side in audit.LAYERS:
        a, b = [report[k]["layers"][side] for k in ("before", "after")]
        for k in ("bends", "short", "right", "mm"):
            if b[k] > a[k]:
                problems.append(side + "." + k)
        for k in ("hv_pct", *compare_plan.BENEFITS):
            if b[k] < a[k]:
                problems.append(side + "." + k)
    return problems


def check_cam(root, folder):
    r = read(folder / "cam.json")
    if (
        r["status"] != "REVIEW"
        or not r["probes"]
        or r["unconnected"]
        or r["layout"] != read(root / "result.json")["layout"]
        or r["inputs"] != audit._files(root)
        or r["artifacts"] != route.bench.hashes(folder / "export")
        or r["source"] != digest(root / "candidate/board.kicad_pcb")
        or r["selected_sha256"] != digest(root / "selected.json")
        or any(r[k] for k in ("shorts", "missing", "opens"))
    ):
        raise ValueError("Blocked or stale Gerber data")
    return r


def ground_check(a, ac, b, bc, dest, cache=None):
    from portable import ground_paths as ground

    issues = []
    for step in (0.05, 0.025, 0.015):
        try:
            key = (digest(a / "selected.json"), step)
            old = cache.get(key) if cache else None
            if not old:
                old = ground.measure(a, ac, step)
                if cache is not None:
                    cache[key] = old
            new = ground.measure(b, bc, step)
            result = ground.compare(old, new)
            write(dest / "before.json", old)
            write(dest / "after.json", new)
            write(dest / "comparison.json", dict(result, step=step, unresolved=issues))
            return None if result["eligible"] else "ground regression"
        except ValueError as exc:
            issues.append([step, str(exc)])
            if not any(
                word in str(exc).lower()
                for word in ("unresolved", "disconnected", "grid", "target reached")
            ):
                break
    write(dest / "blocked.json", issues)
    return "ground evidence incomplete"


def rebuild(base, out, proposal, guard, strategy="escape"):
    old = read(base / "selected.json")
    if (
        old["vias"] != proposal["vias"]
        or protected(old["lines"], guard) != protected(proposal["lines"], guard)
        or {(r[0], r[5], r[6]) for r in old["lines"]}
        != {(r[0], r[5], r[6]) for r in proposal["lines"]}
    ):
        raise ValueError("Protected routes, widths or layer inventory changed")
    route.stage(base, out)
    for name in ("policy.json", "input.json", "geometry/frame.json", "begin.json"):
        if (base / name).is_file():
            (out / name).parent.mkdir(exist_ok=True)
            shutil.copyfile(base / name, out / name)
    write(out / "selected.json", proposal)
    r = audit.verify(base, out)
    if not r["hard"]:
        return r.get("failure") or "native verification: " + str(
            [k for k, v in r["gates"].items() if not v]
        )
    if r["before"]["route_sha256"] != audit._selected(old):
        raise ValueError("Changed automatic baseline")
    saved = route.copper(out / "candidate", "saved")
    if saved["unconnected"] or saved["layout"] != r["after"]["layout"]:
        raise ValueError("Saved board changed")
    write(
        out / "result.json",
        {
            "hard": True,
            "layout": saved["layout"],
            "checks": r["after"]["checks"],
            "warnings": r["warnings"]["after"],
            "opens": 0,
            "selection": strategy,
            "origin": digest(base / "selected.json"),
        },
    )
    return None


def evaluate(base, base_cam, trial, compare_dir, cam_dir, ground_dir, cache=None):
    check_cam(base, base_cam)
    pair = compare_plan.compare(base, trial, compare_dir)
    if not pair["accepted"]:
        return pair.get("failure") or "comparison: " + str(
            [k for k, v in pair["gates"].items() if not v]
        )
    problems = layer_failures(pair)
    if problems:
        return "layer: " + str(problems)
    cam.check(trial, cam_dir)
    check_cam(trial, cam_dir)
    visual = appearance.compare(
        read(base_cam / "saved/native-route.json"),
        read(cam_dir / "saved/native-route.json"),
        read(base_cam / "input/input.json"),
        read(base / "geometry/frame.json"),
    )
    visual["material"] = appearance.meaningful(
        read(base / "geometry/frame.json"), pair["before"], pair["after"]
    )
    write(compare_dir / "appearance.json", visual)
    if not visual["passed"] or not visual["material"]:
        return "breakout, pitch or minimum visual gain gate"
    return ground_check(base, base_cam, trial, cam_dir, ground_dir, cache)


def module_plan(base, data, plan_file=None):
    """Bind an existing module plan to this blank, or infer one from its pins."""
    contract, _ = shared.identity(data)
    path = (base / (plan_file or "plan.json")).resolve()
    if base not in path.parents or (plan_file and not path.is_file()):
        raise ValueError("Plan must be part of this run")
    if path.is_file():
        plan = read(path)
        if plan.get("contract", contract) != contract:
            raise ValueError("Different module contract")
        return {**plan, "contract": contract}, path.relative_to(base).as_posix()
    nets = [
        {
            "name": name,
            "kind": net["kind"],
            "family": net["family"],
            "module": " + ".join(net["modules"]),
            "group": net["modules"],
        }
        for name, net in contract["nets"].items()
    ]
    return {"contract": contract, "nets": nets}, None


def joint_options(source, data, frame, plan):
    lines, vias = source["lines"], source["vias"]
    guard, _ = escape.protected_nets(lines, data, plan)
    enabled = {**plan, "nets": [r for r in plan["nets"] if r["name"] not in guard]}
    pool = joint_refine.pool(lines, vias, data, frame, enabled)
    options = [
        (
            detail["gain"],
            [detail],
            {"lines": joint_refine._apply(lines, edits), "vias": vias},
        )
        for detail, edits in pool
        if appearance.material(frame, 0, *detail["gain"])
    ][:18]
    return options, {
        "protected": sorted(guard),
        "offers": len(pool),
        "profiles": len(options),
    }


def run(
    base,
    base_cam,
    out,
    limit=5,
    joint=False,
    plan_file=None,
    straighten=False,
    register=False,
    banks=False,
):
    if sum((straighten, joint, register, banks)) > 1:
        raise ValueError("Select one refinement strategy")
    base, base_cam, out = [Path(p).resolve() for p in (base, base_cam, out)]
    if (
        any(out == p or p in out.parents for p in (base, base_cam))
        or not 1 <= limit <= 5
    ):
        raise ValueError("Use a separate new destination and one to five trials")
    out.mkdir(parents=True)
    before = compare_plan._load(base)
    if not (
        before["rules"]
        and before["result"]["hard"]
        and audit._clean(before["result"]["checks"])
    ):
        raise ValueError("Invalid automatic baseline")
    check_cam(base, base_cam)
    joint_refine._verify_no_locks(base / "candidate")
    data = read(base / "input.json")
    plan, name_in_run = module_plan(base, data, plan_file)
    if banks:
        from portable import bank_replay

        policy = read(base / "policy.json")
        proposal = out / "planned"
        route.candidate(
            base, proposal, policy["seed"], policy["price"], policy["via_cost"],
            planning="banks", module_contract=plan["contract"],
            multi_width=bool(policy.get("multi_width")),
        )
        return bank_replay.evaluate(base, base_cam, proposal, out / "review", limit=limit)
    strategy = "joint" if joint else "straighten" if straighten else "escape"
    if register:
        strategy = "register"
    if joint:
        limit = min(3, limit)
    write(out / "modules.json", plan)
    frozen = {
        name: digest(base / name)
        for name in (
            "input.json",
            "selected.json",
            "geometry/frame.json",
            "policy.json",
            "result.json",
            "candidate/board.kicad_pcb",
            "candidate/checks.json",
            name_in_run,
        )
        if name and (base / name).is_file()
    }
    write(
        out / "policy.json",
        {
            "files": frozen,
            "original": before["frozen"],
            "strategy": strategy,
            "plan": name_in_run,
            "module_plan": digest(out / "modules.json"),
            "limit": limit,
            "modules": {p.name: digest(p) for p in Path(__file__).parent.glob("*.py")},
            "gates": "exit offset + pitch discontinuity + verify_bundle + compare_plan + per-layer length, axis, short, right, bends, cohesion + CAM + ground paths",
        },
    )
    generate = joint_options if joint else escape.proposals
    if register:
        from portable.straighten import register as generate
    options, summary = generate(
        before["selected"],
        data,
        read(base / "geometry/frame.json"),
        plan,
        **({"internal": True} if straighten else {}),
    )
    write(
        out / "offers.json",
        {
            "summary": summary,
            "choices": [
                {"rank": rank, "moves": moves, "signature": audit._selected(proposal)}
                for rank, moves, proposal in options
            ],
        },
    )
    state = {
        "status": "RETAIN",
        "selected": None,
        "attempts": [],
        "origin": digest(base / "selected.json"),
    }
    print(base.name, len(options), "candidates", flush=True)
    cache = {}
    for i, (rank, moves, proposal) in enumerate(options[:limit]):
        item = out / f"trial{i}"
        trial = item / "run"
        if any(digest(base / name) != h for name, h in frozen.items()):
            raise ValueError("Changed inputs")
        try:
            issue = rebuild(base, trial, proposal, summary["protected"], strategy)
            if not issue:
                issue = evaluate(
                    base,
                    base_cam,
                    trial,
                    item / "check",
                    item / "cam",
                    item / "ground",
                    cache,
                )
        except (
            ValueError,
            RuntimeError,
            subprocess.SubprocessError,
            OSError,
            KeyError,
        ) as exc:
            issue = str(exc)
        write(
            item / "decision.json",
            {
                "rank": rank,
                "moves": moves,
                "failed": issue,
                "signature": audit._selected(proposal),
            },
        )
        state["attempts"].append({"trial": item.name, "failed": issue})
        print(item.name, rank, issue or "REVIEW", flush=True)
        if not issue:
            state.update(status="REVIEW", selected=item.name)
            break
    write(out / "decision.json", state)
    return state


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("base", "base_cam", "out"):
        cli.add_argument(name, type=Path)
    cli.add_argument("--limit", type=int, default=5)
    cli.add_argument("--banks", action="store_true", help="Plan paired escapes before fresh grid search")
    cli.add_argument(
        "--register",
        action="store_true",
        help="Balance parallel shoulders within the same interface",
    )
    cli.add_argument(
        "--straighten",
        action="store_true",
        help="Remove internal doglegs without moving either landing",
    )
    cli.add_argument(
        "--joint", action="store_true", help="Coupled bus shifts, up to three trials"
    )
    cli.add_argument(
        "--plan-file", type=Path, help="Existing plan relative to the baseline run"
    )
    result = run(**vars(cli.parse_args()))
    print(result["status"], result["selected"])
    raise SystemExit(int(result["status"] != "REVIEW"))
