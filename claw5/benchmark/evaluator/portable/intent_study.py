"""Audit a frozen 2 x 2 design study without restarting or selecting a run."""

import argparse
import json
import math
import statistics
import sys
from pathlib import Path

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from portable import auto_flow as flow
from portable import verify_bundle as audit
from bench import digest, read, write
import pcb_intent as design


def check(ok, msg):
    if not ok:
        raise ValueError(msg)


def measures(folder):
    result = read(folder / "decision.json")["design"]
    met = folder / result["metrics"]
    return folder / result["run"], met.parent / "cam", met


def traces(plan, cam):
    """Length is from the saved tracks, not an estimate of pair timing."""
    copper = read(cam / "saved/native-route.json")
    lengths = {}
    for n, x, y, u, v, _, _ in copper["lines"]:
        lengths[n] = lengths.get(n, 0) + math.hypot(x - u, y - v)
    return [
        dict(
            role=m["role"],
            why=m["why"],
            refs=m["refs"],
            nets=m["nets"],
            mm=sum(lengths.get(n, 0) for n in m["nets"]),
            vias=sum(v[0] in m["nets"] for v in copper["vias"]),
        )
        for m in plan["modules"]
    ]


def inspect(root, case, arm, settings, plan):
    folder = root / arm / case
    dest = folder / "opt/direct"
    banks = dest / "banks"
    src = folder / "source"
    frozen = settings["cases"][case]["inputs"]
    policy = read(folder / "policy.json")
    check(audit._files(src) == frozen == policy["inputs"], "input drift")
    check(
        policy["single_pass"]
        and policy["budget"] == 1
        and all(settings[k] == policy[k] for k in ("price", "seed", "via_cost")),
        "budget drift",
    )
    decision = read(folder / "decision.json")
    placed = read(folder / "opt/placements.json")["direct"]
    if arm in "BC":
        brief = read(folder / "brief.json")
        check(brief["inputs"] == frozen, "wrong planning input")
        compiled = design.compile_plan(plan, brief)
        check(read(folder / "design_plan.json") == plan, "unexpected plan")
        check(
            read(folder / "intent.json") == dict(compiled, source="supplied-plan"),
            "compiled drift",
        )
    else:
        check(not (folder / "intent.json").exists(), "contaminated control")
    timed = read(root / arm / (case + "-time.json"))
    row = dict(seconds=timed["elapsed"], verified=False, status=decision["status"])
    check((timed["rc"] == 0) == bool(decision["design"]), "exit status mismatch")
    if "error" in placed:
        check(not decision["design"], "placement failed")
        return dict(row, reason=placed["error"])
    projection = placed.get("projection", {})
    check(bool(projection.get("forecast")) == (arm in "CD"), "wrong forecast arm")
    key = design.fingerprint(plan) if arm in "BC" else None
    check(projection.get("plan_sha256") == key, "wrong placement plan")
    row["projection"] = projection
    if (banks / "scope.json").exists():
        scope = read(banks / "scope.json")
        check(scope["global"] <= 1 and scope["bridges"] <= 1, "restarted")
        row["scope"] = scope
    evidence = []
    for file in sorted(banks.glob("[0-9]*/execution.json")):
        path = file.parent
        stamp = read(file)
        schedule = read(path / "plan.json")
        check(schedule.get("intent_sha256") == key, "wrong routing plan")
        check(
            stamp["matched"]
            and stamp["first"] == [v["id"] for v in schedule["nets"]]
            and digest(path / "plan.json") == stamp["plan_sha256"]
            and digest(path / "dispatch.txt") == stamp["command_sha256"]
            and digest(path / "execution.tsv") == stamp["trace_sha256"],
            "stale dispatch evidence",
        )
        changes = {r["name"]: r["factors"].get("intent", 0) for r in schedule["nets"]}
        expected = compiled if key else None
        check(
            all(b == design.bonus(expected, n) for n, b in changes.items()),
            "priority drift",
        )
        evidence.append(
            dict(order=list(changes), boosted=[n for n, v in changes.items() if v])
        )
    row["dispatch"] = evidence
    if not decision["design"]:
        reasons = []
        report = banks / "candidate/reopen.json"
        if report.is_file():
            reasons = [
                v["type"]
                for v in read(report)["violations"]
                if v["severity"] == "error"
            ]
            if read(banks / "result.json")["opens"]:
                reasons.append("opens")
        return dict(
            row, reason=", ".join(sorted(set(reasons))) or "incomplete verification"
        )
    check("scope" in row, "missing search scope")
    check(len(evidence) == scope["global"] + scope["bridges"], "missing dispatch")
    result = flow.unreferenced(folder, src, dest, banks)
    check(result == decision, "saved result mismatch")
    run, cam, metrics = measures(folder)
    check(run.is_relative_to(folder) and cam.is_relative_to(folder), "wrong arm")
    summary = decision["design"]["summary"]
    check(not summary["opens"] and not summary["errors"], "dirty output")
    row.update(
        verified=True,
        summary=summary,
        modules=traces(plan, cam),
        ground=decision["design"]["ground_plane"],
        project=(run / "candidate/board.kicad_pcb").relative_to(root).as_posix(),
    )
    return row


def compare(root, case, left, right, rows):
    a, b = rows[left], rows[right]
    if not a["verified"] or not b["verified"]:
        return dict(status="BLOCK", control=a["verified"], candidate=b["verified"])
    old, new = root / left / case, root / right / case
    base, cam, _ = measures(old)
    row = flow.grade(new, base, cam, *measures(new), control=old)
    row["delta"] = {
        k: b["summary"][k] - a["summary"][k]
        for k in ("bends", "mm", "short", "vias", "warnings", "paired_mm", "uniform_mm")
    }
    row["target_delta_mm"] = sum(m["mm"] for m in b["modules"]) - sum(
        m["mm"] for m in a["modules"]
    )
    row["changed_first_order"] = a["dispatch"][0]["order"] != b["dispatch"][0]["order"]
    return row


def aggregate(rows):
    valid = [x for x in rows if "delta" in x]
    if not valid:
        return {"pairs": 0, "total": len(rows)}
    return dict(
        pairs=len(valid),
        total=len(rows),
        strict=sum(x["status"] == "REVIEW" for x in valid),
        improved_mm=sum(x["delta"]["mm"] < -1e-6 for x in valid),
        delta_mm_pct=100
        * sum(x["delta"]["mm"] for x in valid)
        / sum(x["before"]["mm"] for x in valid),
        median_mm_pct=statistics.median(
            100 * x["delta"]["mm"] / x["before"]["mm"] for x in valid
        ),
        totals={
            k: [sum(x[side][k] for x in valid) for side in ("before", "after")]
            for k in ("mm", "bends", "vias", "short", "warnings")
        },
        target_delta_mm=sum(x["target_delta_mm"] for x in valid),
        changed_order=sum(x["changed_first_order"] for x in valid),
    )


def report(root):
    settings = read(root / "policy.json")
    authors = read(root / "author.json")
    board = {}
    changes = ("AB", "DC", "AC", "AD", "BC")
    for case, meta in settings["cases"].items():
        f = root / "plans" / (case + ".json")
        check(digest(f) == authors["hashes"][case], "plan changed")
        plan = read(f)
        items = {a: inspect(root, case, a, settings, plan) for a in "ABCD"}
        compared = {k: compare(root, case, *k, items) for k in changes}
        board[case] = dict(
            title=meta["title"],
            prior=meta["prior"],
            risk=plan["risk"],
            runs=items,
            comparisons=compared,
        )
    totals = {
        key: aggregate([x["comparisons"][key] for x in board.values()])
        for key in changes
    }
    for arm in "ABCD":
        rows = [x["runs"][arm] for x in board.values() if x["runs"][arm]["verified"]]
        totals[arm] = dict(
            verified=len(rows),
            no_bridge=sum(not x["scope"]["bridges"] for x in rows),
            median_solver_seconds=statistics.median(x["seconds"] for x in rows)
            if rows
            else None,
        )
    return dict(
        production=False,
        policy_sha256=digest(root / "policy.json"),
        results=board,
        totals=totals,
    )


def replay(source, dest):
    """Reproduce each arm once from input files and frozen plans, never from prior output copper."""
    import re
    import shutil
    import subprocess
    import time

    source, dest = source.resolve(), dest.resolve()
    check(
        not dest.exists() and source not in dest.parents,
        "choose a new sibling directory",
    )
    policy = read(source / "policy.json")
    author = read(source / "author.json")
    check(set(policy["arms"]) == set("ABCD"), "expected four study arms")
    for case, row in policy["cases"].items():
        check(
            re.fullmatch(r"[A-Za-z0-9_-]+", case) and row["split"] == "dev",
            "invalid study ID or split",
        )
        check(audit._files(source / "inputs" / case) == row["inputs"], "input changed")
        check(
            digest(source / "plans" / (case + ".json")) == author["hashes"][case],
            "plan changed",
        )
    dest.mkdir(parents=True)
    for name in ("policy.json", "author.json"):
        shutil.copyfile(source / name, dest / name)
    (dest / "plans").mkdir()
    for case, row in policy["cases"].items():
        folder = dest / "inputs" / case
        folder.mkdir(parents=True)
        for name in row["inputs"]:
            shutil.copyfile(source / "inputs" / case / name, folder / name)
        name = case + ".json"
        shutil.copyfile(source / "plans" / name, dest / "plans" / name)
    order = ("ABCD", "BDAC", "CADB", "DCBA")
    for turn in range(4):
        for i, case in enumerate(policy["cases"]):
            arm = order[i % 4][turn]
            parent = dest / arm
            parent.mkdir(exist_ok=True)
            cmd = [
                sys.executable,
                "-B",
                Path(flow.__file__).resolve(),
                dest / "inputs" / case,
                parent / case,
            ]
            if policy.get("capacity"):
                cmd.append("--capacity")
            if arm in "BC":
                cmd.extend(["--plan", dest / "plans" / (case + ".json")])
            if arm in "CD":
                cmd.append("--forecast")
            start = time.perf_counter()
            with (parent / (case + ".log")).open("xb") as log:
                rc = subprocess.run(
                    cmd, stdout=log, stderr=subprocess.STDOUT
                ).returncode
            write(
                parent / (case + "-time.json"),
                dict(elapsed=round(time.perf_counter() - start, 3), rc=rc),
            )
            check(
                (parent / case / "decision.json").is_file(),
                "solver interrupted, see run log",
            )
    return dest


def render(root, output, dest):
    """Embed both verified native routes in one offline, synchronized viewer."""
    import copy

    payload = copy.deepcopy(output)
    for case, board in payload["results"].items():
        board["plan"] = read(root / "plans" / (case + ".json"))
        for arm, row in board["runs"].items():
            if not row["verified"]:
                continue
            _, cam, _ = measures(root / arm / case)
            data = read(cam / "input/input.json")
            row["view"] = dict(
                outline=data["outline"],
                pads=[[p["net"], p["layers"], p["shapes"]] for p in data["pads"]],
                **read(cam / "saved/native-route.json"),
            )
    source = Path(__file__).with_name("intent_view.html").read_text(encoding="utf8")
    encoded = json.dumps(
        payload, ensure_ascii=False, allow_nan=False, separators=(",", ":")
    ).replace("<", "\\u003c")
    with dest.open("x", encoding="utf8") as f:
        f.write(source.replace("__DATA__", encoded))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path)
    cli.add_argument("dest", type=Path)
    cli.add_argument("--view", type=Path, help="new HTML next to study summary")
    cli.add_argument(
        "--replay",
        type=Path,
        help="re-run the frozen inputs into a new sibling directory",
    )
    args = cli.parse_args()
    if args.replay:
        args.root = replay(args.root, args.replay)
    output = report(args.root.resolve())
    write(args.dest, output)
    if args.view:
        render(args.root.resolve(), output, args.view)
    print(json.dumps(output["totals"], ensure_ascii=False))
