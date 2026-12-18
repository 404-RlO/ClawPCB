"""Verify saved native evidence, check LQ16 Gerber connectivity and aggregate reviewed scores."""

import argparse
import collections
import itertools
import os
from pathlib import Path
import re
import subprocess

from bench import CLI, digest, hashes, read, tally, write

WEIGHTS = {
    "placement": 25,
    "routing": 20,
    "power": 20,
    "signal": 15,
    "manufacturing": 10,
    "silk": 10,
}


def verify(folder):
    checks = read(folder / "checks.json")
    required = {
        "board.kicad_pcb",
        "board.kicad_pro",
        "refill.json",
        "reopen.json",
        "metrics.json",
    }
    if not required <= set(checks["artifacts"]):
        raise ValueError("Missing artifact")
    for name, key in checks["artifacts"].items():
        if Path(name).name != name or digest(folder / name) != key:
            raise ValueError("Evidence changed: " + name)
    for phase in ("refill", "reopen"):
        report = read(folder / (phase + ".json"))
        if set(report["included_severities"]) != {"error", "warning", "exclusion"}:
            raise ValueError("Incomplete severity coverage")
        if tally(report) != checks[phase] or any(
            x["key"] == "unconnected_items" for x in report["ignored_checks"]
        ):
            raise ValueError("Incomplete or inconsistent checks")
        if any(checks[phase][key] for key in ("errors", "opens", "parity", "excluded")):
            return False
    return checks["status"] == "REVIEW" and not checks["project_exclusions"]


def copper(path):
    import shapely as sh
    from gerbonara import GerberFile
    from shapely.geometry import LineString, Polygon

    obj = GerberFile.open(path)
    result = Polygon()
    primitives = (p for o in obj.objects for p in o.to_primitives(unit="mm"))
    for dark, items in itertools.groupby(primitives, lambda x: x.polarity_dark):
        group = []
        for p in items:
            if type(p).__name__ == "Line":
                shape = LineString([(p.x1, p.y1), (p.x2, p.y2)]).buffer(
                    p.width / 2, quad_segs=32
                )
            else:
                pts = p.to_arc_poly().approximate_arcs(0.001).outline
                if len(pts) < 3:
                    raise ValueError("Degenerate Gerber primitive")
                shape = sh.make_valid(Polygon(pts))
            group.append(shape)
        geom = sh.union_all(group)
        result = result.union(geom) if dark else result.difference(geom)
    return list(sh.get_parts(result))


def connectivity(layers, holes, probes):
    from shapely.geometry import Point

    parent = {
        (i, j): (i, j) for i, polys in enumerate(layers) for j in range(len(polys))
    }

    def find(v):
        while parent[v] != v:
            parent[v] = parent[parent[v]]
            v = parent[v]
        return v

    def hits(i, xy):
        pt = Point(*xy)
        return [(i, j) for j, poly in enumerate(layers[i]) if poly.covers(pt)]

    for xy in holes:
        touched = [v for i in range(len(layers)) for v in hits(i, xy)]
        if touched:
            for v in touched[1:]:
                parent[find(v)] = find(touched[0])
    groups = collections.defaultdict(set)
    islands = collections.defaultdict(set)
    missing = []
    for pin, net, point in probes:
        found = hits(0, point)
        if len(found) != 1:
            missing.append(pin)
            continue
        node = find(found[0])
        groups[net].add(node)
        islands[node].add(net)
    return dict(
        missing=missing,
        opens=sorted(n for n, s in groups.items() if len(s) > 1),
        shorts=[sorted(s) for s in islands.values() if len(s) > 1],
    )


def cam(folder, task, poses, dest):
    from trial import validate

    mechanical = validate(task, poses)
    dest.mkdir(parents=True)
    layers = ["F.Cu"] + (["In1.Cu", "In2.Cu"] if task["layers"] == 4 else []) + ["B.Cu"]
    for cmd, opts in [
        (
            "gerbers",
            [
                "--no-protel-ext",
                "--layers",
                ",".join(layers + ["F.Silkscreen", "Edge.Cuts", "F.Mask", "B.Mask"]),
            ],
        ),
        ("drill", ["--excellon-separate-th"]),
    ]:
        subprocess.run(
            [
                CLI,
                "pcb",
                "export",
                cmd,
                *opts,
                "-o",
                str(dest) + os.sep,
                str(folder / "board.kicad_pcb"),
            ],
            check=True,
            capture_output=True,
            timeout=90,
        )
    shapes = [
        copper(dest / ("board-" + layer.replace(".", "_") + ".gbr")) for layer in layers
    ]
    drills = (dest / "board-PTH.drl").read_text(encoding="utf8")
    if "METRIC" not in drills or "G85" in drills:
        raise ValueError("Unsupported drill file")
    xy = re.findall(r"^X([-0-9.]+)Y([-0-9.]+)\s*$", drills, re.M)
    holes = [(float(a), float(b)) for a, b in xy]
    probes = []
    for ref, part in task["parts"].items():
        x, y, a = poses[ref]
        sign = 1 if a == 0 else -1
        for pin, net, u, v, _, hole, shape in part["pads"]:
            if not net and hole and hole == shape[1]:
                continue
            label = ref + "." + pin
            probes.append(
                (
                    label,
                    net or "NC:" + label,
                    (100 + 0.0254 * (x + sign * u), -50 - 0.0254 * (y + sign * v)),
                )
            )
    result = connectivity(shapes, holes, probes)
    result.update(
        source=digest(folder / "board.kicad_pcb"),
        mechanical=mechanical,
        probes=len(probes),
        plated_drills=len(holes),
        artifacts=hashes(dest),
    )
    result["status"] = (
        "BLOCK"
        if any(result[k] for k in ("opens", "shorts", "missing", "mechanical"))
        else "REVIEW"
    )
    write(dest / "cam.json", result)
    return result


def reviewed_score(sheet):
    if not all(
        sheet[x] is True
        for x in (
            "netlist_checked",
            "cam_checked",
            "mechanics_checked",
            "warnings_reviewed",
        )
    ):
        return None
    scores = sheet["points"]
    if set(scores) != set(WEIGHTS) or not all(
        type(scores[k]) in (int, float) and 0 <= scores[k] <= v
        for k, v in WEIGHTS.items()
    ):
        raise ValueError("Invalid rubric")
    return sum(scores.values())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "run",
        type=Path,
        help="One trial folder with candidate/, plan.json and task.json",
    )
    parser.add_argument("out", type=Path)
    parser.add_argument(
        "--review",
        type=Path,
        help="Optional rubric with a board SHA-256 and review evidence",
    )
    args = parser.parse_args()
    folder = args.run / "candidate"
    if args.out.exists():
        parser.error("Use a fresh output")
    ok = verify(folder)
    task = read(args.run / "task.json")
    from bench import catalog

    name = read(args.run / "trial.json")["case"]
    if catalog()[name]["inputs"]["task.json"] != digest(args.run / "task.json"):
        raise ValueError("Task hash mismatch")
    poses = read(args.run / "plan.json")["parts"]
    if (folder / "poses.json").is_file():
        actual = read(folder / "poses.json")
        if actual.keys() != poses.keys() or any(
            abs(u - v) > 0.001
            for ref in poses
            for u, v in zip(actual[ref], poses[ref], strict=True)
        ):
            raise ValueError("Placement changed")
    result = cam(folder, task, poses, args.out)
    if not ok:
        result["status"] = "BLOCK"
    result["score"] = None
    if args.review and result["status"] == "REVIEW":
        sheet = read(args.review)
        if sheet["board_sha256"] != result["source"]:
            raise ValueError("Wrong review version")
        result["score"] = reviewed_score(sheet)
        result["review_sha256"] = digest(args.review)
    write(args.out / "assessment.json", result)
    print(name, result["status"], result["score"])


if __name__ == "__main__":
    main()
