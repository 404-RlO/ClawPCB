"""End-to-end experiments with the same schematic and different physical layouts."""

import argparse
import subprocess
import sys
import time
from pathlib import Path

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from portable import appearance, auto_place, compare_plan, refine, route, shared
from portable import verify_bundle as audit
import pcb_intent

read, write = route.read, route.write
KEYS = (
    "bends",
    "short",
    "right",
    "vias",
    "mm",
    "hv_pct",
    "paired_mm",
    "uniform_mm",
    "corners",
    "opens",
    "probes",
)


def ground_delta(old, new):
    """Compare the same physical pads at their respective new positions."""
    if (
        old["method"] != new["method"]
        or old["script"] != new["script"]
        or old["additional"].keys() != new["additional"].keys()
    ):
        raise ValueError("Ground evidence mismatch")
    longer, shorter, more, moved = [], [], [], []
    same_target = True
    for a, b in [
        (old, new),
        *((v, new["additional"][k]) for k, v in old["additional"].items()),
    ]:
        if a["pins"].keys() != b["pins"].keys() or any(
            a[k] != b[k] for k in ("net", "step", "erosion")
        ):
            raise ValueError("Ground pins or measurement method changed")
        if any(a[k] != b[k] for k in ("mode", "side", "target_id")):
            same_target = False
        for uid, pin in a["pins"].items():
            q = b["pins"][uid]
            if any(pin[k] != q[k] for k in ("ref", "pin", "plated", "layers")):
                raise ValueError("Ground pad identity changed")
            if q["xy"] != pin["xy"]:
                moved.append(uid)
            if q["mm"] > pin["mm"]:
                longer.append(uid)
            if q["mm"] < pin["mm"]:
                shorter.append(uid)
            if q["transitions"] > pin["transitions"]:
                more.append(uid)
    return {
        "same_target": same_target,
        "plane": old["plane_verified"] and new["plane_verified"],
        "longer": longer,
        "shorter": shorter,
        "extra_transitions": more,
        "moved": moved,
        "regressed": sorted(set(longer + more)),
        "p90": [old["p90_mm"], new["p90_mm"]],
        "worst": [old["worst_mm"], new["worst_mm"]],
    }


def terminal_metrics(cam, frame):
    data = read(cam / "input/input.json")
    board = read(cam / "saved/native-route.json")
    ports = appearance.Terminals(data, board["vias"])

    def indexed(table):
        return {
            (net, side, data["pads"][int(label.rsplit("#", 1)[1])]["id"]): v
            for (net, side, label), v in table.items()
            if not label.startswith("via@")
        }

    return (
        indexed(ports.measure(board["lines"])),
        indexed(ports.endpoints(board["lines"])),
        appearance.matched_exits(board["lines"], data, board["vias"], frame),
        appearance.pitch_steps(board["lines"], frame),
    )


def summary(shape):
    return {
        **{k: shape[k] for k in KEYS},
        "warnings": shape["checks"]["reopen"]["warnings"],
        "errors": shape["checks"]["reopen"]["errors"],
        "layers": shape["layers"],
    }


def grade(folder, base, base_cam, trial, trial_cam, metrics, *, control=None):
    baseline = folder / "baseline"
    reference = base
    if control is not None:
        # Independent auto placements have different blank coordinates. Require the
        # exact same original inputs and check BOTH placements against their own locks.
        selected = read(control / "decision.json")["design"]
        if not selected or control / selected["run"] != base:
            raise ValueError("Wrong control run")
        baseline = control / selected["metrics"]
        reference = control / "source"
        control_dest = control / "opt/direct"
        if (
            unreferenced(control, reference, control_dest, control_dest / "banks")[
                "design"
            ]
            != selected
            or selected["metrics"]
            != (base_cam.parent / "metrics").relative_to(control).as_posix()
            or read(control / "policy.json") != read(folder / "policy.json")
        ):
            raise ValueError("Mismatched control evidence or budget")
    a, b = [read(p / "shape.json") for p in (baseline, metrics)]
    source = folder / "source"
    original = read(source / "footprints.json")
    blank = (
        metrics.parent
        if metrics.name == "metrics" and metrics.parent.parent.name == "opt"
        else metrics.parent.parent
    )
    placed = read(blank / "blank/footprints.json")
    proposed = read(blank / "blank/placement.json")
    for root, cam, board in ((base, base_cam, a), (trial, trial_cam, b)):
        evidence = refine.check_cam(root, cam)
        if (
            board["route_sha256"]
            != audit._selected(read(cam / "saved/native-route.json"))
            or evidence["layout"] != board["layout"]
            or not audit._clean(board["checks"])
            or read(root / "candidate/checks.json") != board["checks"]
        ):
            raise ValueError("Unverified saved board")
        audit._audit(root / "candidate", board["checks"])
    if (
        any(original[k] != placed[k] for k in ("identity", "parts", "fixed"))
        or placed["poses"] != proposed["target"]
        or any(original["poses"][r] != placed["poses"][r] for r in proposed["fixed"])
        or audit._files(source) != audit._files(reference)
        or audit._files(blank / "blank") != audit._files(trial)
        or shared.identity(read(trial / "input.json"))[0]
        != read(source / "modules.json")
        or read(trial / "input.json")["outline"]
        != read(source / "input.json")["outline"]
    ):
        raise ValueError("Changed locks, input, module contract or physical geometry")
    if any(
        audit._files(base).get(k) != audit._files(trial).get(k) for k in audit.FILES[1:]
    ):
        raise ValueError("Changed design rules")
    comparison = (
        original
        if control is None
        else read(control / "opt/direct/blank/footprints.json")
    )
    shifts = [r for r, p in placed["poses"].items() if p != comparison["poses"][r]]
    g = compare_plan._ground(a.copy(), b.copy(), [])
    w = audit._warnings(a["warnings"], b["warnings"])
    gates = compare_plan._gates(a, b, g, w)
    failures = [k for k, v in gates.items() if not v]
    failures += refine.layer_failures({"before": a, "after": b})
    if any(any(step.values()) for step in w["possible_limits"].values()):
        failures.append("truncated")
    if not shifts and control is None:
        failures.append("same layout")
    if control is not None and not shifts and a["route_sha256"] == b["route_sha256"]:
        failures.append("unchanged")
    frame = read(base / "geometry/frame.json")
    old, new = [terminal_metrics(c, frame) for c in (base_cam, trial_cam)]
    exits = {}
    for i, label in enumerate(("exits", "landings", "fanout", "pitch")):
        if i == 2:
            count = sum((old[i] - new[i]).values())
        else:
            diff = appearance.differences(old[i], new[i])
            count = (
                sum(x["worse"] for x in diff)
                if i != 3
                else sum(
                    len(x["after"]) < len(x["before"])
                    or any(
                        v > u + appearance.EPS for u, v in zip(x["before"], x["after"])
                    )
                    for x in diff
                )
            )
        exits[label] = count
        if count:
            failures.append(label)
    ground = {}
    for step in ("0.05", "0.025"):
        files = [x / ("ground-" + step + ".json") for x in (baseline, metrics)]
        if not all(x.is_file() for x in files):
            failures.append("missing ground " + step)
            continue
        pair = [read(x) for x in files]
        for val, cam in zip(pair, (base_cam, trial_cam)):
            proof = read(cam / "cam.json")
            if not all(proof[k] == v for k, v in val["evidence"].items()):
                raise ValueError("Stale return evidence")
        delta = ground_delta(*pair)
        ground[step] = delta
        if not delta["plane"] or not delta["same_target"]:
            failures.append("no common plane")
        if delta["regressed"]:
            failures.append("ground pins " + step)
    return {
        "status": "RETAIN" if failures else "REVIEW",
        "failed": sorted(set(failures)),
        "ground": ground,
        "area": g,
        "ports": exits,
        "warnings": w["added"],
        "moved": shifts,
        "fixed": proposed["fixed"],
        "before": summary(a),
        "after": summary(b),
        "run": trial.relative_to(folder).as_posix(),
        "cam": trial_cam.relative_to(folder).as_posix(),
        "metrics": metrics.relative_to(folder).as_posix(),
    }


def rank(row):
    # Diagnostic order within failed candidates. No score can grant acceptance.
    s = row["after"]
    ground = row["ground"]
    return (
        bool(row["failed"]),
        len(ground) != 2,
        any(not item["same_target"] for item in ground.values()),
        max((len(g["regressed"]) for g in ground.values()), default=10000),
        s["right"],
        sum(s[k] > row["before"][k] for k in ("short", "bends", "vias", "mm")),
        s["short"],
        s["bends"],
        s["vias"],
        s["mm"],
        s["warnings"],
    )


def decide(folder, base, base_cam, filename="decision.json"):
    results = {}
    for key in sorted(read(folder / "opt/placements.json")):
        dest = folder / "opt" / key
        candidates = []
        if (dest / "attempts.json").exists():
            method = read(dest / "attempts.json")[-1]["search"]
            for step in (dest, dest / "annotation", dest / "labels2"):
                if not (step / "metrics/shape.json").exists():
                    continue
                root = step / (method if step == dest else "run")
                candidates.append(
                    grade(folder, base, base_cam, root, step / "cam", step / "metrics")
                )
        if candidates:
            results[key] = min(candidates, key=rank)
    best = min(results, key=lambda k: rank(results[k])) if results else None
    final = {
        "best": best,
        "candidates": results,
        "production": False,
        "status": results[best]["status"] if best else "BLOCK",
    }
    if (folder / filename).exists():
        raise FileExistsError("Do not overwrite a decision")
    write(folder / filename, final)
    return final


def unreferenced(folder, source, dest, trial):
    """Inspect a standalone output without implying baseline or production acceptance."""
    approved = []
    for step, root in [(dest, trial), (dest / "annotation", dest / "annotation/run")]:
        metrics = step / "metrics"
        if not (metrics / "shape.json").exists():
            continue
        shape = read(metrics / "shape.json")
        evidence = refine.check_cam(root, step / "cam")
        checks = read(root / "candidate/checks.json")
        audit._audit(root / "candidate", checks)
        if (
            shape["route_sha256"]
            != audit._selected(read(step / "cam/saved/native-route.json"))
            or evidence["layout"] != shape["layout"]
            or not audit._clean(checks)
            or checks != shape["checks"]
        ):
            raise ValueError("Unverified saved board")
        blank = dest / "blank"
        proposed = read(blank / "placement.json")
        old, new = (read(p / "footprints.json") for p in (source, blank))
        data = read(root / "input.json")
        if (
            any(old[k] != new[k] for k in ("identity", "parts", "fixed"))
            or proposed["target"] != new["poses"]
            or any(new["poses"][ref] != old["poses"][ref] for ref in proposed["fixed"])
            or audit._files(blank) != audit._files(root)
            or shared.identity(data)[0] != read(source / "modules.json")
            or data["outline"] != read(source / "input.json")["outline"]
        ):
            raise ValueError("Unexpected standalone geometry")
        ground = {}
        for step_mm in ("0.05", "0.025"):
            proof = metrics / ("ground-" + step_mm + ".json")
            ground[step_mm] = proof.exists() and read(proof)["plane_verified"]
        if approved:
            # Repositioning reference text may not change copper or add warnings.
            previous = read(folder / approved[0]["metrics"] / "shape.json")
            if previous["route_sha256"] != shape["route_sha256"]:
                raise ValueError("Reference edit changed routing")
            added = audit._warnings(previous["warnings"], shape["warnings"])["added"]
            if any(any(row.values()) for row in added.values()):
                continue
        approved.append(
            {
                "run": root.relative_to(folder).as_posix(),
                "metrics": metrics.relative_to(folder).as_posix(),
                "ground_plane": ground,
                "summary": summary(shape),
                "sha256": checks["artifacts"]["board.kicad_pcb"],
            }
        )
    chosen = min(
        approved,
        key=lambda v: (not all(v["ground_plane"].values()), v["summary"]["warnings"]),
        default=None,
    )
    return {
        "best": "direct" if chosen else None,
        "production": False,
        "comparison": False,
        "status": "UNCOMPARED" if chosen else "BLOCK",
        "design": chosen,
    }


def intent_evidence(folder, dest, result, intent):
    """Show what was fed to the optimizer, independently of the reviewer."""
    import math

    placed = read(folder / "opt/placements.json")["direct"]
    status = result["status"]
    trace = dict(
        status=status,
        placement=placed.get("projection"),
        error=placed.get("error"),
        dispatch=[],
        production=False,
    )
    banks = dest / "banks"
    scope = banks / "scope.json"
    if scope.exists():
        trace["scope"] = read(scope)
    for path in sorted(banks.glob("[0-9]*/execution.json")):
        rec = read(path)
        schedule = read(path.parent / "plan.json")
        if (
            not rec["matched"]
            or rec["plan_sha256"] != route.digest(path.parent / "plan.json")
            or schedule["intent_sha256"] != intent["plan_sha256"]
        ):
            raise ValueError("Mismatched design execution")
        trace["dispatch"].append(
            {
                r["name"]: r["rank"]
                for r in schedule["nets"]
                if r["name"] in intent["links"]
            }
        )
    if status == "BLOCK":
        raw = banks / "candidate/reopen.json"
        if raw.exists():
            trace["native_errors"] = sorted(
                {v["type"] for v in read(raw)["violations"] if v["severity"] == "error"}
            )
        return trace
    chosen = result.get("design")
    if chosen:
        trace["metrics"] = chosen["summary"]
        trace["ground_plane"] = chosen["ground_plane"]
        cam = (folder / chosen["metrics"]).parent / "cam"
        saved = read(cam / "saved/native-route.json")
        length = dict.fromkeys(intent["links"], 0.0)
        for n, x, y, u, v, *_ in saved["lines"]:
            if n in length:
                length[n] += math.hypot(x - u, y - v)
        trace["trace_length_mm"] = length
    return trace


def experiment(
    base,
    base_cam,
    folder,
    *,
    sweep=False,
    plan=None,
    ai=False,
    brief_only=False,
    forecast=False,
    capacity=False,
):
    """A single end-to-end design by default, or the explicit multi-layout study."""
    if (ai or plan is not None or brief_only or forecast or capacity) and sweep:
        raise ValueError("Design planning requires single pass")
    started = time.perf_counter()
    stamps = {}

    def stamp(key):
        stamps[key] = round(time.perf_counter() - started, 3)

    base, folder = Path(base).resolve(), Path(folder).resolve()
    if base_cam is not None:
        base_cam = Path(base_cam).resolve()
    if any(folder == p or p in folder.parents for p in (base, base_cam) if p):
        raise ValueError("Select an independent output directory")
    if base_cam:
        original = compare_plan._load(base)
        if not original["rules"] or not original["result"]["hard"]:
            raise ValueError("An accepted automatic comparison is required")
        refine.check_cam(base, base_cam)
        policy = read(base / "policy.json")
    else:
        if sweep:
            raise ValueError("A sweep needs a comparison baseline")
        pro = read(base / "board.kicad_pro")
        widths = {c.get("track_width") for c in pro["net_settings"]["classes"]}
        policy = {
            "inputs": audit._files(base),
            "seed": 202,
            "price": 5,
            "via_cost": 1350,
            "multi_width": len(widths) > 1,
        }
    folder.mkdir(parents=True)
    write(
        folder / "policy.json",
        {
            "inputs": policy["inputs"],
            "budget": 3 if sweep else 1,
            **({"capacity": True} if capacity else {}),
            "placements": ["uniform", "modules"] if sweep else ["direct"],
            "single_pass": not sweep,
            "steps_mm": [0.05, 0.025],
            "price": policy["price"],
            "seed": policy["seed"],
            "via_cost": policy["via_cost"],
            "baseline": route.digest(base / "selected.json") if base_cam else None,
            "multi_width": bool(policy.get("multi_width")),
            "production": False,
        },
    )
    source = folder / "source"
    route.stage(base, source)
    if policy.get("multi_width") and not (source / "width-source.json").exists():
        write(
            source / "width-source.json",
            {"source": route.digest(source / "board.kicad_pcb")},
        )
    native, contract = auto_place.prepare(source, bool(policy.get("multi_width")))
    intent = None
    if plan is not None or ai or brief_only:
        facts = auto_place.design_brief(source, native, contract)
        if facts["inputs"] != policy["inputs"]:
            raise ValueError("Input changed while planning")
        intent = pcb_intent.decide(
            facts, folder, plan=plan, ai=ai, brief_only=brief_only
        )
        if brief_only:
            return {"status": "BRIEF", "best": None}
        stamp("planned")
    if intent or forecast:
        write(
            folder / "planning.json",
            {
                "forecast": forecast,
                "plan_sha256": intent["plan_sha256"] if intent else None,
            },
        )
    opt = folder / "opt"
    stamp("prepared")
    if sweep:
        placements = dict(auto_place.variants(source))
    else:
        try:
            placements = {
                "direct": auto_place.direct(
                    source, intent=intent, forecast=forecast, capacity=capacity
                )
            }
        except ValueError as exc:
            placements = {"direct": {"error": str(exc)}}
    stamp("placed")
    write(opt / "placements.json", placements)
    if base_cam:
        auto_place.measure(base, base_cam, folder / "baseline")
    stamp("baseline")
    for name, proposed in placements.items():
        if "target" not in proposed:
            continue
        dest = opt / name
        try:
            attempts = auto_place.attempt(
                source, dest, proposed, policy, single_pass=not sweep, intent=intent
            )
            stamp("routed_cam")
            last = attempts[-1]
            valid = last.get("status") == "CAM_OK"
            trial = dest / (last["search"] if valid else "banks")
            if valid:
                auto_place.measure(trial, dest / "cam", dest / "metrics")
            if (trial / "candidate/reopen.json").exists() and any(
                issue["type"].startswith("silk_")
                for issue in read(trial / "candidate/reopen.json")["violations"]
            ):
                auto_place.repair_labels(trial, dest / "annotation")
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
            write(dest / "blocked.json", {"kind": type(exc).__name__})
    if base_cam:
        result = decide(folder, base, base_cam)
    else:
        dest = opt / "direct"
        result = unreferenced(folder, source, dest, dest / "banks")
        write(folder / "decision.json", result)
    if intent:
        dest = opt / "direct"
        trace = intent_evidence(folder, dest, result, intent)
        write(folder / "design-audit.json", trace)
        stamp("evidence")
        if ai:
            pcb_intent.review(folder, trace)
    stamp("total")
    write(folder / "elapsed.json", {"cumulative_seconds": stamps})
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "base", type=Path, help="blank project directory, or verified comparison run"
    )
    cli.add_argument(
        "base_cam", type=Path, nargs="?", help="optional comparison CAM directory"
    )
    cli.add_argument("folder", type=Path, help="new output directory")
    cli.add_argument(
        "--sweep",
        action="store_true",
        help="opt into the legacy two-policy, six-layout study",
    )
    pcb_intent.options(cli)
    cli.add_argument(
        "--capacity",
        action="store_true",
        help="measure actual fixed envelopes and allow all-fixed routing",
    )
    cli.add_argument(
        "--forecast",
        action="store_true",
        help="predict pin exits, crossings and occupied channels",
    )
    result = experiment(**vars(cli.parse_args()))
    print(result["status"], result["best"])
    raise SystemExit(int(result["status"] not in ("REVIEW", "UNCOMPARED", "BRIEF")))
