"""Check two-layer KiCad Gerber copper at named pads, tracks and plated drills."""

import argparse
import os
import re
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import bench
import score
from portable import route, verify_bundle as audit
from portable.compare_plan import _load


def copper_files(export):
    """Map logical layers using the job, independent of localized layer names."""
    job = bench.read(export / "board-job.gbrjob")
    if job["GeneralSpecs"]["LayerNumber"] != 2:
        raise ValueError("Unexpected stackup")
    layers = {}
    for row in job["FilesAttributes"]:
        name = row["Path"]
        kind = row["FileFunction"]
        if (Path(name).name != name or row["FilePolarity"] != "Positive"
                or kind in layers or Path(name).suffix.lower() != ".gbr"):
            raise ValueError("Unexpected Gerber mapping")
        file = export / name
        with file.open("rb") as source:
            header = source.read(4096)
        if f"%TF.FileFunction,{kind}*%".encode() not in header:
            raise ValueError("Gerber function does not match job")
        layers[kind] = file
    if set(layers) != {"Copper,L1,Top", "Copper,L2,Bot"}:
        raise ValueError("Incomplete Gerber layer map")
    return layers["Copper,L1,Top"], layers["Copper,L2,Bot"]


def holes(text):
    """Only accept the absolute decimal metric Excellon dialect exported here."""
    rows = [s.strip() for s in text.splitlines() if s.strip() and not s.startswith(";")]
    if not {"M48", "METRIC", "G90", "M30"} <= set(rows) or rows[-1] != "M30":
        raise ValueError("Expected absolute metric drill program")
    result = []
    xy = r"X(-?\d+(?:\.\d+)?)Y(-?\d+(?:\.\d+)?)"
    tools = {}
    tool = None
    for row in rows:
        if row in ("M48", "FMAT,2", "METRIC", "%", "G90", "G05", "M30"):
            continue
        if match := re.fullmatch(r"(T\d+)C(\d+(?:\.\d+)?)", row):
            tools[match[1]] = float(match[2])
            continue
        if row in tools:
            tool = tools[row]
            continue
        match = re.fullmatch(xy + "(?:G85" + xy + ")?", row)
        if not match or tool is None:
            raise ValueError("Unsupported drill command")
        x, y = map(float, match.groups()[:2])
        if match[3] is not None:
            a, b = map(float, match.groups()[2:])
            x, y = (x + a) / 2, (y + b) / 2
        result.append((x, y, tool))
    return result


def check_drills(actual, pads, vias):
    expected = [
        (p["xy"][0], -p["xy"][1], min(p["drill"]))
        for p in pads if p["plated"]
    ] + [(x, -y, d) for _, x, y, _, d in vias]
    pending = list(actual)
    for x, y, d in expected:
        found = [i for i, (a, b, r) in enumerate(pending)
                 if max(abs(a - x), abs(b - y), abs(r - d)) <= 0.001]
        if len(found) != 1:
            raise ValueError("Missing or ambiguous PTH drill")
        pending.pop(found[0])
    if pending:
        raise ValueError("Unexpected PTH drill")


def connectivity(layers, drills, probes):
    """Link copper islands only through exported plated holes on both sides."""
    import shapely as sh

    if len(layers) != 2:
        raise ValueError("Two copper layers required")
    trees = [sh.STRtree(polys) for polys in layers]
    parent = {}
    missing = []
    nets = defaultdict(set)
    components = defaultdict(set)

    def root(node):
        while node in parent:
            node = parent[node]
        return node

    def hit(side, xy):
        ids = trees[side].query(sh.Point(xy), predicate="covered_by")
        return (side, int(ids[0])) if len(ids) == 1 else None

    for i, (x, y, _) in enumerate(drills):
        a, b = (hit(side, (x, y)) for side in (0, 1))
        if a is None or b is None:
            missing.append("PTH " + str(i))
        elif root(a) != root(b):
            parent[root(b)] = root(a)
    for label, side, net, point in probes:
        node = hit(side, point)
        if node is None:
            missing.append(label)
        else:
            key = root(node)
            nets[net].add(key)
            components[key].add(net)
    return dict(
        probes=len(probes), nets=len(nets), missing=missing,
        opens=sorted(n for n, nodes in nets.items() if len(nodes) > 1),
        shorts=sorted(sorted(ids) for ids in components.values() if len(ids) > 1),
    )


def input_overlaps(pads):
    """Diagnose shared physical pins with different net labels. Never waive them."""
    from itertools import combinations
    import shapely as sh

    by_pin = defaultdict(list)
    for p in pads:
        if p["ref"] and p["pin"] and p["net"]:
            by_pin[p["ref"], p["pin"]].append(p)
    result = []
    for (ref, pin), group in sorted(by_pin.items()):
        for a, b in combinations(group, 2):
            common = sorted(set(a["layers"]) & set(b["layers"]))
            if a["net"] == b["net"] or not common:
                continue
            x, y = (sh.union_all([sh.Polygon(r, holes).buffer(0)
                                  for r, *holes in p["shapes"]]) for p in (a, b))
            area = x.intersection(y).area
            if area > 0:
                result.append(dict(ref=ref, pin=pin, layers=common, area_mm2=area,
                                   nets=sorted([a["net"], b["net"]])))
    return result


def check(root, dest):
    """Separate read-only CAM gate. Re-extract all terminals from the frozen input."""
    root, dest = Path(root).resolve(), Path(dest).resolve()
    run = _load(root)
    result = run["result"]
    if not result["hard"] or not audit._clean(result["checks"]) or not run["rules"]:
        raise ValueError("Native checks or rule identity failed")
    dest.mkdir(parents=True)
    route.stage(root, dest / "input")
    route.copper(dest / "input", "begin")
    data = bench.read(dest / "input/input.json")
    board = dest / "saved"
    route.stage(root / "candidate", board)
    actual = route.copper(board, "cam")
    if actual["unconnected"] or actual["layout"] != data["layout"]:
        raise ValueError("Connectivity or layout changed")
    selected = bench.read(board / "native-route.json")
    if audit._selected(selected) != audit._selected(run["selected"]):
        raise ValueError("Selected copper disagrees with the reopened board")
    source = result["checks"]["artifacts"]["board.kicad_pcb"]
    if bench.digest(board / "board.kicad_pcb") != source:
        raise ValueError("CAM source mismatch")
    export = dest / "export"
    export.mkdir()
    for command, options in (
        ("gerbers", ["--no-protel-ext", "--layers", "F.Cu,B.Cu"]),
        ("drill", ["--excellon-separate-th"]),
    ):
        subprocess.run(
            [bench.CLI, "pcb", "export", command, *options, "-o", str(export) + os.sep,
             board / "board.kicad_pcb"],
            check=True, timeout=90, capture_output=True,
        )
    layers = [score.copper(file) for file in copper_files(export)]
    drills = holes((export / "board-PTH.drl").read_text(encoding="utf8"))
    check_drills(drills, data["pads"], selected["vias"])
    probes = []
    for p in data["pads"]:
        if not p["net"]:
            continue
        for side in p["layers"]:
            probes.append((p["id"], side, p["net"], (p["xy"][0], -p["xy"][1])))
    for i, (name, x, y, u, v, side, _) in enumerate(selected["lines"]):
        probes.append((f"line {i}", side, name, ((x + u) / 2, -(y + v) / 2)))
    for i, (name, x, y, _, _) in enumerate(selected["vias"]):
        probes.append((f"via {i}", 0, name, (x, -y)))
    report = connectivity(layers, drills, probes)
    passed = bool(probes) and not any(report[k] for k in ("missing", "opens", "shorts"))
    report.update(
        status="REVIEW" if passed else "BLOCK", source=source,
        layout=actual["layout"], unconnected=actual["unconnected"],
        named_pads=sum(bool(p["net"]) for p in data["pads"]),
        overlapping_input_pins=input_overlaps(data["pads"]),
        plated_drills=len(drills), artifacts=bench.hashes(export),
        inputs=run["frozen"], selected_sha256=bench.digest(root / "selected.json"),
        limitations=["Named pad centres, via centres and segment midpoints only.",
                     "PTH positions and tool sizes checked. No drill subtraction, "
                     "annular ring, mask, silk, impedance or return verification."],
    )
    bench.write(dest / "cam.json", report)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("dest", type=Path)
    report = check(**vars(parser.parse_args()))
    print(report["status"], report["probes"], "probes")
    sys.exit(0 if report["status"] == "REVIEW" else 1)
