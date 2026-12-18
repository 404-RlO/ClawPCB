"""Compare two independently placed B10 native evidence sets. Read-only diagnostics."""

import argparse
import json
import math
import re
import shutil
import tempfile
from itertools import pairwise
from pathlib import Path

from crystal_isolation import verify_native

# crystal_isolation loads the native and PCB adapters.
# isort: split
from access import terminals
from electrical import gate
from experiment import MM, PCB, check, geometry, load, read, sha, table
from ground_cam import topology
from lq14_board import length, pinmap
from pcb_accept import (
    B10_PROFILE,
    checklist,
    metrics,
    summary,
    verify_clock_reservation,
    verify_placement,
)
from pcb_plane import visual
from pcb_transfer import receipts
from placement_view import evidence


def normalized(data):
    return json.loads(json.dumps(data, allow_nan=False))


def independent_cam(folder):
    # The CAM adapter may cache layers. Work from fresh Gerbers in a disposable directory.
    with tempfile.TemporaryDirectory() as tmp:
        dest = Path(tmp)
        for name in ("native.json", "gerber.zip", "project/" + PCB):
            (dest / name).parent.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(folder / name, dest / name)
        return topology(dest)


def mouth(z):
    gap = math.dist(z["guard"][0], z["guard"][-1])
    check(abs(gap - z["mouth_mm"]) < 1e-6, "mouth mismatch")
    return gap


def fence(folder, manifest, models, cam):
    root = folder.parent
    board = folder / "project" / PCB
    electrical = gate(root, board)
    electrical.update(gerber=cam["gerber"], status="CAM_PASS")
    check(
        normalized(electrical) == load(folder / "electrical.json"), "electrical drift"
    )
    copper = independent_cam(folder)
    check(normalized(copper[0]) == cam, "Gerber topology drift")
    native = verify_native(folder, copper, models)
    check(normalized(native) == load(folder / "isolation.json"), "isolation drift")
    tag = native["tag"]
    check(re.fullmatch("K[0-9]+L", tag), "invalid trial tag")
    check(
        tag
        == (
            folder.name[6:]
            if folder.name.startswith("probe-")
            else load(root / "ranking.json")["selected"]
        ),
        "unrelated trial",
    )
    plan = load(root / (tag + "-fence") / "plan.json")
    gaps = {z["id"]: mouth(z) for z in plan["zones"]}
    check(gaps.keys() == {"LXTAL", "HXTAL"}, "missing crystal")
    checks = {}
    for key, data in native["checks"].items():
        zones = {}
        for name, item in data["metrics"].items():
            zones[name] = {k: v for k, v in item.items() if k != "vias"}
            zones[name].update(
                mouth_mm=gaps[name], main_percent=100 * item["main_coverage"]
            )
        check(zones.keys() == gaps.keys(), "incomplete isolation")
        checks[key] = {
            "zones": zones,
            "status": data["status"],
            "issues": data["issues"],
        }
    return {
        "status": native["status"],
        "tag": tag,
        "profile": manifest["crystal_fence"],
        "plan": native["plan"],
        "limits": native["checks"]["normal"]["limits"],
        "checks": checks,
    }


def ground_sample(model, mode, profile, pads):
    result = summary(model, profile, mode)
    check(model["pins"].keys() == pads.keys(), "wrong ground pins")
    paths = {}
    for pin, p in model["pins"].items():
        nodes = p["path"]
        origin = [round(x / model["step"]) * model["step"] for x in pads[pin]]
        check(
            nodes[0][0] == 0 and math.dist(nodes[0][1:], origin) < 1e-5,
            "return path start mismatch " + pin,
        )
        distance = math.fsum(math.dist(a[1:], b[1:]) for a, b in pairwise(nodes))
        check(
            abs(distance - p["mm"]) < 0.00006 and p["via"],
            "return distance mismatch " + pin,
        )
        paths[pin] = {"mm": p["mm"], "transitions": len(p["via"]), "xy_mm": pads[pin]}
    result.update(
        pins=paths,
        step=model["step"],
        nonmain=len(model["nonmain"]),
        worst_pin=max(paths, key=lambda k: paths[k]["mm"]),
    )
    return result


def sample(folder):
    root = folder.parent
    board = folder / "project" / PCB
    check(
        re.fullmatch(r"strict|Initial|probe-K[0-9]+L", folder.name),
        "unsupported evidence folder",
    )
    manifest = load(root / "input.json")
    profile = load(B10_PROFILE)
    blank = verify_placement(root, manifest, board)
    (project,) = (folder / "project").glob("*.eprj3")
    (original,) = blank.parents[1].glob("*.eprj3")
    check(
        list(load(project)["profile"]["pcbs"])
        == list(load(original)["profile"]["pcbs"]),
        "project PCB mismatch",
    )
    binding = manifest["placement"]
    source = load(root.parent / binding["batch"] / "placement.json")
    poses = source["candidates"][source["selected"]]["parts"]
    verify_clock_reservation(
        root.parent / binding["batch"],
        source,
        manifest["crystal_fence"],
        load(root / "reference-lanes.json"),
    )
    check(
        source["electrical"]["profile"] == manifest["electrical"],
        "layout electrical drift",
    )
    native, _, diagnostic = evidence(folder)
    g, cam, ink, models = receipts(folder)
    check(
        not diagnostic
        and g["rules_sha256"] == profile["rules"]
        and cam["nets"] == native["stats"]["nets"] == profile["nets"],
        "incomplete native evidence",
    )
    check(normalized(geometry(board)) == g, "saved geometry mismatch")
    trial = folder / "trial.epcb2"
    t = load(folder / "trial.json")
    check(
        t["geometry"] == "PASS" and normalized(geometry(trial)) == t, "trial mismatch"
    )
    rows = read(board)
    pins = pinmap(rows)
    for phase in ("save", "reopen"):
        raw = load(folder / (phase + ".json"))
        parts = json.loads(raw["netlist"])["components"]
        check(
            len(parts) == raw["count"] == profile["parts"]
            and {
                v["props"]["Designator"]: {
                    p: i["net"] for p, i in v["pinInfoMap"].items()
                }
                for v in parts.values()
            }
            == pins,
            "native netlist mismatch",
        )
    zones = load(root / "rules.electrical.json")["rules"]
    loads = {ref for z in zones for ref in z["loads"]}
    smd = terminals(True, rows=rows)[0]
    local = sorted(k for k in smd if k.split(".")[0] in loads)
    check(len(local) == 4, "load coverage")
    paths = {k: ground_sample(m, k, profile, smd) for k, m in models.items()}
    isolation = fence(folder, manifest, models, cam)
    traces = [
        b
        for kind in ("LINE", "ARC")
        for _, b in table(rows, kind)
        if b["layerId"] in (1, 2)
    ]
    clocks = {
        n: round(sum(length(b) * MM for b in traces if b["netName"] == n), 6)
        for z in zones
        for n in z["nets"]
    }
    check(len(clocks) == 4 and min(clocks.values()) > 0, "missing clock traces")
    style = metrics(g)
    style["arc_mm"] = g["direction"]["arc_mm"]
    style["arc_sweep_deg"] = round(sum(abs(b.get("angle", 0)) for b in traces), 6)
    limits = checklist({**style, **paths["normal"]}, profile)
    stop = root / "stop.json"
    state = load(stop)["state"] if stop.exists() else "UNFINISHED"
    data = {
        "batch": root.name,
        "stage": folder.name,
        "batch_stop": state,
        "diagnostic_only": True,
        "project": sha(project),
        "trial": sha(trial),
        "rules": g["rules_sha256"],
        "quality_profile": sha(B10_PROFILE),
        "placement": binding["batch"],
        "layout_metrics": source["candidates"][source["selected"]]["metrics"],
        "preflight": source.get("crystal_preflight"),
        "predicted": source["candidates"][source["selected"]].get("isolation_plan"),
        "placement_sha256": binding["report"],
        "blank": sha(blank),
        "board": sha(board),
        "gerber": sha(folder / "gerber.zip"),
        "native": {k: native[k] for k in ("save", "reopen")},
        "cam": {k: v for k, v in cam.items() if k != "groups"},
        "isolation": isolation,
        "clock_mm": clocks,
        "ground": paths,
        "loads": {k: paths["normal"]["pins"][k] for k in local},
        "style": style,
        "usb": g["match_groups"],
        "ink": ink,
        "missed_metrics": [r["metric"] for r in limits if not r["passed"]],
    }
    return data, poses, g


def diff(a, b):
    check(a.keys() == b.keys(), "different metrics")
    return {k: round(b[k] - v, 7) for k, v in a.items()}


def pin_changes(a, b):
    check(a.keys() == b.keys() and a, "different pin coverage")
    delta = {k: round(b[k]["mm"] - a[k]["mm"], 4) for k in sorted(a)}
    return {
        "shorter": sum(v < 0 for v in delta.values()),
        "longer": sum(v > 0 for v in delta.values()),
        "unchanged": sum(v == 0 for v in delta.values()),
        "mm": delta,
        "transitions": {k: b[k]["transitions"] - a[k]["transitions"] for k in delta},
    }


def pair_metrics(groups):
    result = {}
    for group in groups:
        nets = group["nets"]
        check(len(nets) == 2 and group["within_limit"], "unverified USB length")
        result["/".join(sorted(nets)) + ".skew_mil"] = group["skew_mil"]
        result.update(
            {
                n + ".mm": length
                for n, length in zip(nets, group["lengths_mm"], strict=True)
            }
        )
    check(len(result) == 6, "USB pair coverage")
    return result


def compare(before, after):
    a, p, old = sample(before)
    b, q, new = sample(after)
    check(
        p.keys() == q.keys() and old["rules_sha256"] == new["rules_sha256"],
        "incompatible boards",
    )
    moved = {
        ref: {"before_mm_deg": p[ref], "after_mm_deg": q[ref]}
        for ref in sorted(p)
        if math.dist(p[ref][:2], q[ref][:2]) > 1e-5 or (p[ref][2] - q[ref][2]) % 360
    }
    ground = {}
    for key, m in a["ground"].items():
        n = b["ground"][key]
        ground[key] = pin_changes(m["pins"], n["pins"])
        ground[key].update(
            {k: round(n[k] - m[k], 7) for k in ("p90_mm", "worst_mm", "nonmain")}
        )
    base, trial = [x["isolation"]["checks"]["normal"]["zones"] for x in (a, b)]
    fields = (
        "mouth_mm",
        "area_mm2",
        "main_percent",
        "via_count",
        "direct_vias",
        "max_pitch_mm",
        "max_end_gap_mm",
        "max_return_mm",
        "guard_length_mm",
        "guard_width_mm",
    )
    changes = {
        k: diff({f: base[k][f] for f in fields}, {f: trial[k][f] for f in fields})
        for k in base
    }
    overlap = [
        {k: r["overlap_mm2"] for k, r in data["ink"]["layers"].items()}
        for data in (a, b)
    ]
    return {
        "format": "claw5.crystal-comparison/v1",
        "scope": "measurement only",
        "production_approved": False,
        "before": a,
        "after": b,
        "delta_after_minus_before": {
            "moved": moved,
            "ground": ground,
            "isolation": changes,
            "loads": pin_changes(a["loads"], b["loads"]),
            "clock_mm": diff(a["clock_mm"], b["clock_mm"]),
            "usb": diff(pair_metrics(a["usb"]), pair_metrics(b["usb"])),
            "ink_overlap_mm2": diff(*overlap),
            "style": diff(a["style"], b["style"]),
            "visual_flags": visual(old, new),
            "fence_profile_changed": a["isolation"]["profile"]
            != b["isolation"]["profile"],
        },
    }


def write(before, after, out):
    check(
        not out.exists()
        and not any(out.resolve().is_relative_to(p.resolve()) for p in (before, after)),
        "choose a new JSON path outside the native evidence",
    )
    report = json.dumps(
        compare(before, after), ensure_ascii=False, allow_nan=False, indent=2
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("x", encoding="utf8") as f:
        f.write(report + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "before", type=Path, help="reference native folder, e.g. xtalLane07/strict"
    )
    parser.add_argument(
        "after", type=Path, help="candidate strict, Initial or probe-K...L folder"
    )
    parser.add_argument("output", type=Path, help="new JSON path, never overwritten")
    args = parser.parse_args()
    write(args.before, args.after, args.output)
