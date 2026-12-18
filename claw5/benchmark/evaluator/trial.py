"""Three fixed-budget placement and auto-routing probes. No model is invoked."""

import json
import math
import os
import random
import subprocess
import sys
import time
import zipfile
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from bench import BASE, catalog, copy_input, digest, inspect_board, read, worker, write

sys.path.insert(0, str(BASE.parent / "scripts"))
from pcb_floorplan import search


def envelope(part):
    x = y = 0
    for n, net, u, v, angle, hole, shape in part["pads"]:
        if shape[0] == "POLY":
            x = max(x, max(abs(k) for k in shape[1] if k != "L"))
            y = max(y, x)
        else:
            a, b = shape[1:3]
            if angle % 180:
                a, b = b, a
            x = max(x, abs(u) + a / 2)
            y = max(y, abs(v) + b / 2)
    # Allow extra space for the body of radial capacitors and terminal blocks.
    code = part["footprint"]
    if code.startswith("cap-smd_bd12"):
        y = max(y, 275)
    if code.startswith("cap-smd_bd6"):
        y = max(y, 135)
    if code.startswith("conn-th"):
        y = max(y, 165)
        x += 50
    if code.startswith("ind-"):
        y = max(y, 210 if "11.5" in code else 135)
    return x + 10, y + 10


def placement(task, seed):
    parts = task["parts"]
    width, height, r = task["size_mil"]
    boxes = {ref: envelope(spec) for ref, spec in parts.items()}
    nets = defaultdict(list)
    rng = random.Random(seed)
    domains = []
    order = sorted(
        parts, key=lambda n: (not n.startswith("TP"), -math.prod(boxes[n]), n)
    )
    for ref in order:
        part = parts[ref]
        a, b = boxes[ref]
        pins = {}
        for n, net, u, v, *_ in part["pads"]:
            if net:
                pin = ref + "." + n
                pins[pin] = [u, v]
                nets[net].append(pin)
        if ref.startswith("TP"):
            corner = int(ref[2:]) - 1
            cells = [
                (
                    140 if corner < 2 else width - 140,
                    140 if corner % 2 else height - 140,
                    0,
                )
            ]
        else:
            cells = [(width / 2, height / 2, 0)]
            for _ in range(110):
                cells.append(
                    (
                        rng.uniform(a + 25, width - a - 25),
                        rng.uniform(b + 25, height - b - 25),
                        rng.choice([0, 180]),
                    )
                )
        choices = []
        for x, y, angle in cells:
            sign = -1 if angle else 1
            pts = {k: (x + sign * u, y + sign * v) for k, (u, v) in pins.items()}
            choices.append(
                dict(
                    parts={ref: [x, y, angle]},
                    boxes=[[x - a, y - b, x + a, y + b]],
                    pins=pts,
                )
            )
        domains.append(choices)
    links = [(pins[0], q, 1) for pins in nets.values() for q in pins[1:]]
    result = search(
        domains, links, [15, 15, width - 15, height - 15], width=4, spacing=10
    )
    return result["candidates"][0]


def validate(task, poses):
    """Mechanical checks supplement the board-level DRC for the simplified footprints."""
    if set(poses) != set(task["parts"]):
        return ["missing/extra parts"]
    errors = []
    seen = []
    w, h, _ = task["size_mil"]
    for ref, (x, y, angle) in poses.items():
        if not all(
            type(v) in (int, float) and math.isfinite(v) for v in [x, y, angle]
        ) or angle not in (0, 180):
            return ["unsupported pose"]
        a, b = envelope(task["parts"][ref])
        if x < a + 15 or x > w - a - 15 or y < b + 15 or y > h - b - 15:
            errors.append(f"edge {ref}")
        for other, u, v, c, d in seen:
            if abs(x - u) < a + c + 10 - 0.001 and abs(y - v) < b + d + 10 - 0.001:
                errors.append(f"body {ref}/{other}")
        seen.append((ref, x, y, a, b))
        if ref.startswith("TP"):
            k = int(ref[2:]) - 1
            if (
                abs(x - (140 if k < 2 else w - 140)) > 0.5
                or abs(y - (140 if k % 2 else h - 140)) > 0.5
                or angle != 0
            ):
                errors.append(f"hole {ref}")
    return errors


def model_input(dest):
    compact = {}
    for name, spec in catalog().items():
        if spec["mode"] != "B":
            continue
        task = read(BASE / "cases" / name / "task.json")
        compact[name] = dict(
            title=task["name"],
            size=task["size_mil"],
            parts={
                ref: [
                    p["footprint"],
                    p["value"],
                    *[round(v, 1) for v in envelope(p)],
                    [
                        [n, net, round(x, 2), round(y, 2)]
                        for n, net, x, y, *_ in p["pads"]
                        if net
                    ],
                ]
                for ref, p in task["parts"].items()
            },
        )
    with dest.open("x", encoding="utf8") as f:
        json.dump(compact, f, ensure_ascii=False, separators=(",", ":"))


def automatic(task, seed, style=True):
    """J adapter. Retain the existing two allowed rotations and mechanical envelopes."""
    from pcb_autoplace import SCHEMA, candidates

    w, h, _ = task["size_mil"]
    mm = 0.0254
    parts, fixed = {}, {}
    for r, f in task["parts"].items():
        a, b = envelope(f)
        kind = next(
            (
                v
                for k, v in [
                    ("LED", "led"),
                    ("TP", "hole"),
                    ("X", "crystal"),
                    ("C", "capacitor"),
                    ("R", "resistor"),
                    ("D", "diode"),
                    ("L", "inductor"),
                    ("H", "header"),
                    ("P", "connector"),
                ]
                if r.startswith(k)
            ),
            "ic",
        )
        if f["footprint"].startswith("conn-"):
            kind = "connector"
        if f["footprint"].startswith("ant-"):
            kind = "antenna"
        parts[r] = dict(
            kind=kind,
            footprint=f["footprint"],
            box=[-a * mm, -b * mm, a * mm, b * mm],
            pads=[[n, x * mm, y * mm] for _, n, x, y, *_ in f["pads"]],
        )
        if kind == "hole":
            k = int(r[2:]) - 1
            fixed[r] = [
                (140 if k < 2 else w - 140) * mm,
                (140 if k % 2 else h - 140) * mm,
                0,
            ]
    m = dict(
        format=SCHEMA,
        units="mm",
        size=[w * mm, h * mm],
        parts=parts,
        fixed=fixed,
        gap=10 * mm,
        edge=15 * mm,
        step=10 * mm,
        angles=[0, 180],
    )
    result = candidates(m, range(4 * seed - 3, 4 * seed + 1), style)
    poses = {
        r: [round(x / mm), round(y / mm), angle]
        for r, (x, y, angle) in result["selected"]["parts"].items()
    }
    errors = validate(task, poses)
    if errors:
        raise ValueError(str(errors))
    return dict(parts=poses, placement=result)


def run_one(target, name, seed, plans=None, autoplace=False, style=True):
    path = target / name / str(seed)
    start = time.monotonic()
    info = {
        "case": name,
        "seed": seed,
        "status": "INVALID",
        "score": None,
        "model": None,
    }
    try:
        copy_input(name, path)
        if name.startswith("J"):
            info["method"] = "pcb_floorplan + Freerouting"
            task = read(path / "task.json")
            if autoplace:
                info["method"]="claw5.placement/v1 + Freerouting"
                plan=automatic(task,seed,style)
            elif plans:
                file = plans / f"{seed}.json"
                info.update(
                    method="model + Freerouting",
                    model=read(plans / "metadata.json")["model"],
                    plan_source=digest(file),
                )
                plan = {"parts": read(file)[name]}
            else:
                plan = placement(task, seed)
            info["mechanical"] = validate(task, plan["parts"])
            write(path / "plan.json", plan)
            worker("place", path, path / "plan.json")
        else:
            info["method"] = "Freerouting"
            worker("dsn", path, path / "route.dsn")
        tool = BASE.parent / ".local/freerouting-2.6.0"
        java = (
            os.getenv("BENCH_JAVA")
            or (tool / "java-path.txt").read_text(encoding="utf-8-sig").strip()
        )
        jar = Path(os.getenv("BENCH_JAR", tool / "freerouting.jar"))
        info["jar"] = digest(jar)
        cmd = [
            java,
            "-Xmx768m",
            "-jar",
            str(jar),
            "-de",
            str(path / "route.dsn"),
            "-do",
            str(path / "route.ses"),
            "-mp",
            "3",
            "-mt",
            "1",
            "--gui.enabled=false",
            "--api_server.enabled=false",
            "--usage_and_diagnostic_data.disable_analytics=true",
            "-da",
            "--logging.file.enabled=false",
            "--user_data_path=" + str(path / "settings"),
        ]
        with (path / "router.log").open("xb") as log:
            subprocess.run(
                cmd,
                cwd=path,
                stdout=log,
                stderr=subprocess.STDOUT,
                check=True,
                timeout=60,
            )
        worker("import", path, path / "route.ses")
        worker("accept", path, path / "routed.kicad_pcb", path / "candidate")
        from bench import font_notices

        info["font_notices"] = font_notices(path)
        info.update(inspect_board(path / "candidate"))
        if info.get("mechanical"):
            info["status"] = "BLOCK"
        info["geometry"] = read(path / "candidate/metrics.json")
        if autoplace:
            worker("measure", path / "candidate", path / "measure.json")
            info["geometry"] = read(path / "measure.json")
            if info["geometry"]["unconnected"]:
                info["status"] = "BLOCK"
    except Exception as exc:
        info["status"] = "INVALID"
        info["failure"] = type(exc).__name__
        if isinstance(exc, ValueError):
            info["reason"] = str(exc)
        print(name, seed, exc, flush=True)
    info["total_s"] = round(time.monotonic() - start, 2)
    write(path / "trial.json", info)
    print(name, seed, info["status"], info.get("reopen"), flush=True)
    return info


def select_routed(rows):
    choices = defaultdict(list)
    for row in rows:
        if (
            row["status"] != "REVIEW"
            or row.get("mechanical") != []
            or row.get("project_exclusions") != 0
            or row.get("geometry", {}).get("unconnected") != 0
        ):
            continue
        if any(
            row.get(phase, {}).get(key) != 0
            for phase in ("refill", "reopen")
            for key in ("errors", "opens", "excluded", "parity")
        ):
            continue
        choices[row["case"]].append(row)

    def cost(row):
        g = row["geometry"]
        return g["vias"], g["straight_bends"], g["length_mm"], row["seed"]

    return {name: min(options, key=cost) for name, options in choices.items()}


def package(target, rows):
    best = select_routed(rows)
    missing = sorted({r["case"] for r in rows} - best.keys())
    write(
        target / "selection.json",
        dict(selected=best, blocked=missing, production_approved=False),
    )
    if not best:
        return
    with zipfile.ZipFile(
        target / "selected.zip", "x", compression=zipfile.ZIP_DEFLATED
    ) as bundle:
        bundle.write(target / "selection.json", "selection.json")
        for name, row in best.items():
            run = target / name / str(row["seed"])
            bundle.write(run / "plan.json", name + "/plan.json")
            for filename in ("board.kicad_pcb", "board.kicad_pro", "board.kicad_dru"):
                src = run / "candidate" / filename
                if filename.endswith(".kicad_dru") and not src.exists():
                    continue
                if digest(src) != row["artifacts"][filename]:
                    raise ValueError("Changed artifact " + name + "/" + filename)
                bundle.write(src, name + "/" + filename)


def pilot(target, names, plans=None, rounds=(1, 2, 3), autoplace=False, style=True):
    if any(catalog()[name]["split"] != "dev" for name in names):
        raise ValueError("Reserve holdouts for the frozen evaluation")
    with ThreadPoolExecutor(2) as pool:
        rows = list(
            pool.map(
                lambda args: run_one(target, *args),
                [(n, s, plans, autoplace, style) for n in names for s in rounds],
            )
        )
    write(target / "pilot.json", rows)
    if any(row["status"] == "INVALID" for row in rows):
        raise RuntimeError("Incomplete trials. See trial.json.")
    if autoplace:
        package(target, rows)


if __name__ == "__main__":
    import argparse

    argparse.ArgumentParser(description=__doc__ + " Use bench.py pilot.").parse_args()
