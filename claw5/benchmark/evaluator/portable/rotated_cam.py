"""Opt-in forensic comparison of rotated KiCad Gerber pad flashes.

Rebuild the same copper using the raw Gerber macro dimensions and, separately,
the native pad polygons from the reopened PCB. Keep the original CAM gate intact.
This diagnostic never promotes a blocked board or writes to the two input folders.
"""

import argparse
import math
import re
import subprocess
import sys
import tempfile
from importlib.metadata import version
from itertools import groupby
from pathlib import Path

import shapely as sh
from gerbonara import GerberFile

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from portable import cam, route
from portable import verify_bundle as audit
from portable.compare_plan import _load
from portable.ground_paths import _probes, require

bench = route.bench
# The two representations use 1 nm integer coordinates. Cover rounding of
# both x,y components in the native transform and the exported flash centre.
TOLERANCE_MM = 0.000002

# Executed only by the KiCad Python runtime, on a disposable workspace copy.
PAD_WORKER = """
import json,sys
import pcbnew as p
import wx
wx.DisableAsserts()
b=p.LoadBoard(sys.argv[1])
if b.GetCopperLayerCount()!=2:
    raise ValueError("Unexpected layer count")
b.BuildConnectivity()
if b.GetConnectivity().GetUnconnectedCount(False):
    raise ValueError("Unrouted board")
def xy(q):
    return [q.x/1e6,-q.y/1e6]
def ring(r):
    return [xy(r.CPoint(i)) for i in range(r.PointCount())]
rows=[]
for pad in b.GetPads():
    for side,layer in enumerate((p.F_Cu,p.B_Cu)):
        if not pad.IsOnLayer(layer):
            continue
        poly=pad.GetEffectivePolygon(layer)
        rows.append(dict(uid=pad.m_Uuid.AsString(),side=side,xy=xy(pad.GetPosition()),
                         ref=pad.GetParentFootprint().GetReference(),pin=pad.GetNumber(),
                         net=pad.GetNetname(),polygons=[[ring(poly.Outline(i))]+
                           [ring(poly.Hole(i,j)) for j in range(poly.HoleCount(i))]
                           for i in range(poly.OutlineCount())]))
with open(sys.argv[2],"x",encoding="utf8") as out:
    json.dump(rows,out,allow_nan=False)
"""


def declarations(text):
    """Parse only the centred KiCad 21,1,$1,$2,0,0,$3 macro in metric 4.6."""
    require(
        "%MOMM*%" in text and "%FSLAX46Y46*%" in text,
        "Expected absolute 4.6 metric Gerber",
    )
    require(
        not re.search(r"%(?:LM|LR|LS|SR|MI|OF|SF|IR|AS)", text),
        "Unsupported Gerber transform",
    )
    macros = set()
    for name, body in re.findall(r"%AM([^*]+)\*([^%]*)%", text):
        instructions = [
            s.strip()
            for s in body.split("*")
            if s.strip() and not s.strip().startswith("0 ")
        ]
        if instructions == ["21,1,$1,$2,0,0,$3"]:
            require(name not in macros, "Duplicate rotated aperture macro")
            macros.add(name)
    out = {}
    for number, name, args in re.findall(r"%ADD(\d+)([^,*]+),([^*]+)\*%", text):
        if name not in macros:
            continue
        values = tuple(map(float, args.split("X")))
        require(
            len(values) == 3
            and min(values[:2]) > 0
            and all(map(math.isfinite, values))
            and int(number) not in out,
            "Invalid macro values",
        )
        out[int(number)] = values
    return out


def flash_list(text, declared):
    """Read each untransformed D03 independently of the geometry library."""
    number = None
    flashes = []
    for row in text.splitlines():
        if aperture := re.fullmatch(r"D(\d+)\*", row.strip()):
            number = int(aperture[1])
        elif number in declared and "D03*" in row:
            xy = re.fullmatch(r"X(-?\d+)Y(-?\d+)D03\*", row.strip())
            require(xy is not None, "Expected explicit rotated pad flash coordinates")
            flashes.append((number, int(xy[1]) / 1e6, int(xy[2]) / 1e6))
    return flashes


def rectangle(x, y, width, height, angle):
    """Primitive 21 rotates counter-clockwise in Gerber's Y-up frame."""
    require(
        width > 0
        and height > 0
        and all(map(math.isfinite, (x, y, width, height, angle))),
        "Invalid rectangle geometry",
    )
    theta = math.radians(angle)
    c, s = math.cos(theta), math.sin(theta)
    return sh.Polygon(
        [
            (x + a * c - b * s, y + a * s + b * c)
            for a, b in [
                (-width / 2, -height / 2),
                (width / 2, -height / 2),
                (width / 2, height / 2),
                (-width / 2, height / 2),
            ]
        ]
    )


def native_match(pads, side, ref, pin, net, x, y, shape):
    options = [
        p
        for p in pads
        if p["side"] == side
        and p["ref"] == ref
        and p["pin"] == pin
        and p["net"] == net
        and math.dist((x, y), p["xy"]) <= TOLERANCE_MM
    ]
    require(len(options) == 1, "Missing or ambiguous KiCad pad")
    row = options[0]
    polys = [sh.Polygon(r, holes) for r, *holes in row["polygons"]]
    require(
        len(polys) == 1 and polys[0].is_valid and not polys[0].is_empty,
        "Expected a single valid KiCad polygon",
    )
    polygon = polys[0]
    distance = polygon.hausdorff_distance(shape)
    difference = polygon.symmetric_difference(shape).area
    require(
        distance <= TOLERANCE_MM and difference <= shape.length * TOLERANCE_MM,
        "Analytic flash disagrees with KiCad pad",
    )
    return polygon, row["uid"], distance, difference


def _polygon(p):
    if type(p).__name__ == "Line":
        return sh.LineString([(p.x1, p.y1), (p.x2, p.y2)]).buffer(
            p.width / 2, quad_segs=32
        )
    vertices = p.to_arc_poly().approximate_arcs(0.001).outline
    require(len(vertices) >= 3, "Degenerate Gerber primitive")
    return sh.make_valid(sh.Polygon(vertices))


def _checked_flash(obj, p, side, declared, raw, pads):
    number = obj.aperture.original_number
    require(
        type(obj).__name__ == "Flash"
        and type(p).__name__ == "Rectangle"
        and p.polarity_dark
        and number in declared,
        "Unsupported rotated primitive",
    )
    expected = next(raw, None)
    require(
        expected is not None
        and expected[0] == number
        and math.dist(expected[1:], (p.x, p.y)) < 1e-9,
        "Gerber flash inventory mismatch",
    )
    _, x, y = expected
    w, h, angle = declared[number]
    require(
        abs(w - p.w) < 1e-9
        and abs(h - p.h) < 1e-9
        and abs(math.remainder(math.radians(angle) - p.rotation, 2 * math.pi)) < 1e-9,
        "Gerber dimensions or angle mismatch",
    )
    port = obj.attrs.get(".P", ())
    nets = obj.attrs.get(".N", ())
    require(len(port) >= 2 and len(nets) == 1, "Missing X2 pin or net identity")
    ref, pin = port[:2]
    net = nets[0]
    exact = rectangle(x, y, w, h, angle)
    native, uid, distance, diff = native_match(pads, side, ref, pin, net, x, y, exact)
    legacy = _polygon(p)
    row = {
        "side": side,
        "uid": uid,
        "ref": ref,
        "pin": pin,
        "net": net,
        "d_code": number,
        "gerber_xy": [x, y],
        "width": w,
        "height": h,
        "angle_deg": angle,
        "native_hausdorff_mm": round(distance, 12),
        "native_symmetric_difference_mm2": round(diff, 12),
        "legacy_symmetric_difference_mm2": round(
            legacy.symmetric_difference(exact).area, 9
        ),
    }
    return exact, native, row


def layer(file, side, pads):
    text = file.read_text(encoding="utf8")
    declared = declarations(text)
    raw = iter(flash_list(text, declared))
    objects = GerberFile.open(file).objects
    primitives = ((obj, p) for obj in objects for p in obj.to_primitives(unit="mm"))
    output = [sh.Polygon(), sh.Polygon()]
    rows = []
    seen = set()
    for dark, items in groupby(primitives, key=lambda item: item[1].polarity_dark):
        batches = [[], []]
        for obj, p in items:
            number = getattr(getattr(obj, "aperture", None), "original_number", None)
            if number in declared:
                exact, native, row = _checked_flash(obj, p, side, declared, raw, pads)
                require(row["uid"] not in seen, "Duplicate flash on one face")
                seen.add(row["uid"])
                rows.append(row)
            else:
                # Orthogonal rectangles have exact axis-aligned envelopes.
                if type(p).__name__ == "Rectangle":
                    require(
                        abs(math.remainder(p.rotation, math.pi / 2)) < 1e-9,
                        "Unknown non-orthogonal rectangle",
                    )
                exact = native = _polygon(p)
            batches[0].append(exact)
            batches[1].append(native)
        for k, batch in enumerate(batches):
            union = sh.union_all(batch)
            output[k] = output[k].union(union) if dark else output[k].difference(union)
    require(next(raw, None) is None, "Missing Gerber flash")
    return list(sh.get_parts(output[0])), list(sh.get_parts(output[1])), rows


def _reopen(root):
    with tempfile.TemporaryDirectory() as tmp:
        board = Path(tmp) / "copy"
        route.stage(root / "candidate", board)
        run = route.copper(board, "cam")
        actual = bench.read(board / "native-route.json")
        dest = board / "native-pads.json"
        subprocess.run(
            [bench.KPY, "-B", "-c", PAD_WORKER, board / "board.kicad_pcb", dest],
            check=True,
            timeout=180,
            capture_output=True,
        )
        return run, actual, bench.read(dest)


def _clean(report):
    return bool(report["probes"]) and not any(
        report[k] for k in ("opens", "shorts", "missing")
    )


def verdict(baseline, analytic, native, rows):
    require(rows, "No supported rotated flashes")
    require(analytic == native, "Native and analytic probes disagree")
    require(
        (baseline["probes"], baseline["nets"])
        == (analytic["probes"], analytic["nets"]),
        "Changed probe inventory",
    )
    # Preserve the existing mass-test gate even when the diagnostic explains it.
    return {
        "status": "REVIEW" if _clean(baseline) and _clean(analytic) else "BLOCK",
        "independent_status": "REVIEW" if _clean(analytic) else "BLOCK",
        "production_approved": False,
    }


def check(root, folder):
    root, folder = Path(root).resolve(), Path(folder).resolve()
    run = _load(root)
    result = run["result"]
    checks = result["checks"]
    require(
        run["rules"]
        and result["hard"]
        and not result["opens"]
        and audit._clean(checks),
        "Failed or incomplete native validation",
    )
    report = bench.read(folder / "cam.json")
    export = folder / "export"
    require(
        report["artifacts"] == bench.hashes(export)
        and report["inputs"] == audit._files(folder / "input") == run["frozen"]
        and report["source"]
        == checks["artifacts"]["board.kicad_pcb"]
        == bench.digest(folder / "saved/board.kicad_pcb")
        and report["selected_sha256"] == bench.digest(root / "selected.json"),
        "Stale CAM, project or selection",
    )
    current, actual, pads = _reopen(root)
    require(
        current
        == bench.read(folder / "saved/cam.json")
        == bench.read(root / "candidate/saved.json")
        and not current["unconnected"]
        and not report["unconnected"]
        and current["layout"]
        == report["layout"]
        == run["data_layout"]
        == result["layout"],
        "Reopened layout or connectivity mismatch",
    )
    require(
        audit._selected(actual)
        == audit._selected(run["selected"])
        == audit._selected(bench.read(folder / "saved/native-route.json")),
        "Changed copper selection",
    )
    inputs = bench.read(folder / "input/input.json")["pads"]
    inventory = {(p["uid"], p["side"]): p for p in pads}
    require(
        len(inventory) == len(pads) == sum(len(p["layers"]) for p in inputs),
        "Pad count changed",
    )
    for p in inputs:
        for side in p["layers"]:
            q = inventory[(p["id"], side)]
            require(
                (p["ref"], p["pin"], p["net"]) == (q["ref"], q["pin"], q["net"])
                and math.dist(p["xy"], (q["xy"][0], -q["xy"][1])) < 1e-9,
                "Changed pad identity",
            )
    probes = list(_probes(inputs, actual))
    drills = cam.holes((export / "board-PTH.drl").read_text(encoding="utf8"))
    cam.check_drills(drills, inputs, actual["vias"])
    require(len(drills) == report["plated_drills"], "PTH count changed")
    files = cam.copper_files(export)
    baseline = cam.connectivity([cam.score.copper(f) for f in files], drills, probes)
    require(
        all(report[k] == v for k, v in baseline.items())
        and report["status"] == ("REVIEW" if _clean(baseline) else "BLOCK"),
        "Default CAM did not reproduce",
    )
    layers = [layer(file, side, pads) for side, file in enumerate(files)]
    analytic, native = (
        cam.connectivity([pair[k] for pair in layers], drills, probes) for k in range(2)
    )
    rows = [row for _, _, items in layers for row in items]
    return {
        **verdict(baseline, analytic, native, rows),
        "method": "rotated-cam/v1",
        "script": bench.digest(Path(__file__)),
        "gerbonara": version("gerbonara"),
        "cam_sha256": bench.digest(folder / "cam.json"),
        "source": report["source"],
        "inputs": run["frozen"],
        "artifacts": report["artifacts"],
        "default": baseline,
        "analytic": analytic,
        "native_pad_substitution": native,
        "tolerance_mm": TOLERANCE_MM,
        "plated_drills": len(drills),
        "count": len(rows),
        "max_native_hausdorff_mm": max(r["native_hausdorff_mm"] for r in rows),
        "pads": rows,
        "limitations": [
            "Only metric KiCad 4.6 centred positive primitive-21 pad flashes with X2 identity.",
            "Other copper uses the existing parser in both measurements.",
            "Probes only. No independent annulus, plane, silk or assembly verification.",
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("cam", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    dest = args.out / "rotated-cam.json"
    result = check(args.run, args.cam)
    if args.verify:
        require(bench.read(dest) == result, "Changed diagnostic")
    else:
        args.out.mkdir(parents=True)
        bench.write(dest, result)
    print(
        result["status"],
        "independent",
        result["independent_status"],
        "flashes",
        result["count"],
        "worst error mm",
        result["max_native_hausdorff_mm"],
    )
    return int(result["status"] == "BLOCK")


if __name__ == "__main__":
    raise SystemExit(main())
