"""Measure pad-to-main-ground paths on signed two-layer KiCad CAM outputs.

The target is the largest pad-connected *filled* polygon on the reachable
layer with the most blank-board ground zone area. Subtract round and slotted
drills. Allow zero-length layer changes only on matching plated walls. Results
are octile grid lengths, not current, impedance or loop-inductance estimates.
If there is no ground zone, only a separately labelled terminal proxy exists.
All output points use KiCad XY mm, with F.Cu = 0 and B.Cu = 1.
"""

import argparse
import heapq
import math
import re
import sys
import tempfile
from collections import Counter
from pathlib import Path

import numpy as np
import shapely as sh
from numba import njit

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from portable import cam, route, verify_bundle as audit
from portable.compare_plan import _load

bench = route.bench
MOVES = ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (-1, -1), (1, -1), (-1, 1))
SCALE = 1_000_000
MAX_COST = (1 << 62) - 1
EROSION = 0.04


def require(ok, message):
    if not ok:
        raise ValueError(message)


def ground_names(pads, extra=()):
    """Keep distinct reference nets distinct. A net alias is never a short."""
    counts = Counter(p["net"] for p in pads if p["net"])
    known, _ = audit._areas(dict.fromkeys(counts, {}), {})
    require(set(extra) <= counts.keys(), "Unknown ground net")
    names = set(known["before"]) | set(extra)
    names.update(n for n in counts if re.search(r"[_-]GND$", n, re.I))
    names = [n for n in names if counts[n] >= 2 or n in extra]
    require(names, "No ground identified; specify --net")
    return sorted(names, key=lambda n: (-counts[n], n))


def drills(text):
    """Parse G85 slot endpoints after enforcing the CAM dialect."""
    checks = cam.holes(text)
    commands = [s.strip() for s in text.splitlines() if s.strip().startswith("X")]
    out = []
    for (_, _, diameter), row in zip(checks, commands, strict=True):
        xy = [
            (float(x), -float(y))
            for x, y in re.findall(r"X(-?\d+(?:\.\d+)?)Y(-?\d+(?:\.\d+)?)", row)
        ]
        centerline = sh.Point(xy[0]) if len(xy) == 1 else sh.LineString(xy)
        require(diameter > 0, "Nonpositive drill")
        out.append((centerline, diameter))
    return out


def bind_drills(pth, pads, vias):
    """Match actual drill centre and both dimensions. Retain the exported slot axis."""
    pending = list(pth)
    owners = {}

    def take(key, x, y, minor, major, net):
        found = [
            i
            for i, (axis, d) in enumerate(pending)
            if max(
                abs(d - minor),
                abs(d + axis.length - major),
                abs(axis.centroid.x - x),
                abs(axis.centroid.y - y),
            )
            <= 0.00101
        ]
        require(
            len(found) == 1 and key not in owners, "Missing or ambiguous plated wall"
        )
        axis, d = pending.pop(found[0])
        owners[key] = (net, axis, d)

    for p in pads:
        if p["plated"]:
            take(p["id"], *p["xy"], *sorted(p["drill"]), p["net"])
    for i, (name, x, y, _, d) in enumerate(vias):
        take("via/" + str(i), x, y, d, d, name)
    require(not pending, "Unexpected plated drill")
    return owners


def _probes(pads, selected):
    for p in pads:
        if p["net"]:
            for side in p["layers"]:
                yield p["id"], side, p["net"], (p["xy"][0], -p["xy"][1])
    for i, (net, x, y, u, v, side, _) in enumerate(selected["lines"]):
        yield f"line {i}", side, net, ((x + u) / 2, -(y + v) / 2)
    for i, (net, x, y, _, _) in enumerate(selected["vias"]):
        yield f"via {i}", 0, net, (x, -y)


def _load_cam(root, folder):
    run = _load(root)
    result = run["result"]
    checks = result["checks"]
    require(
        run["rules"]
        and result["hard"]
        and not result["opens"]
        and audit._clean(checks),
        "Incomplete or failed native validation",
    )
    evidence = bench.read(folder / "cam.json")
    export = folder / "export"
    require(
        evidence["status"] == "REVIEW"
        and not evidence["unconnected"]
        and evidence["layout"] == run["data_layout"] == result["layout"]
        and evidence["inputs"] == run["frozen"] == audit._files(folder / "input")
        and evidence["artifacts"] == bench.hashes(export)
        and evidence["source"]
        == checks["artifacts"]["board.kicad_pcb"]
        == bench.digest(folder / "saved/board.kicad_pcb")
        and evidence["selected_sha256"] == bench.digest(root / "selected.json"),
        "Stale or failed CAM evidence",
    )
    selected = bench.read(folder / "saved/native-route.json")
    require(
        audit._selected(selected) == audit._selected(run["selected"]), "Route drift"
    )
    reopened = bench.read(folder / "saved/cam.json")
    require(
        reopened == bench.read(root / "candidate/saved.json")
        and not reopened["unconnected"]
        and reopened["layout"] == evidence["layout"],
        "Reopened layout or connectivity mismatch",
    )
    # Re-extract actual filled outlines in a scratch project, never touch the run.
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp) / "project"
        route.stage(root / "candidate", work)
        actual = route.copper(work, "actual")
    require(
        all(
            actual[k] == reopened[k]
            for k in ("layout", "groups", "zones", "unconnected")
        ),
        "Changed native ground fill",
    )
    data = bench.read(folder / "input/input.json")
    pads = data["pads"]

    def signature(rows):
        return sorted(
            (
                p["id"],
                p["net"],
                p["ref"],
                p["pin"],
                p["xy"],
                p["layers"],
                p["plated"],
                p["drill"],
            )
            for p in rows
        )

    require(
        data["layout"] == actual["layout"]
        and signature(pads) == signature(bench.read(root / "input.json")["pads"])
        and len({p["id"] for p in pads}) == len(pads),
        "Changed pad inventory",
    )
    blank = bench.read(folder / "input/begin.json")
    require(
        blank["layout"] == data["layout"]
        and blank["zones"] == bench.read(root / "begin.json")["zones"],
        "Blank reference changed",
    )
    plated = (export / "board-PTH.drl").read_text(encoding="utf8")
    npth = (export / "board-NPTH.drl").read_text(encoding="utf8")
    require(
        "TF.FileFunction,Plated," in plated and "TF.FileFunction,NonPlated," in npth,
        "Missing plated/non-plated mapping",
    )
    holes = cam.holes(plated)
    require(len(holes) == evidence["plated_drills"], "Drill count changed")
    cam.check_drills(holes, pads, selected["vias"])
    pth = drills(plated)
    owners = bind_drills(pth, pads, selected["vias"])
    # Recompute probe membership from the Gerbers rather than trusting only the status string.
    layers = [cam.score.copper(path) for path in cam.copper_files(export)]
    probes = list(_probes(pads, selected))
    check = cam.connectivity(layers, holes, probes)
    require(
        all(evidence[k] == v for k, v in check.items())
        and not any(check[k] for k in ("missing", "opens", "shorts")),
        "Copper probes changed",
    )
    return (
        evidence,
        pads,
        blank["zones"],
        actual["planes"],
        layers,
        probes,
        owners,
        [axis.buffer(d / 2 + 0.0005, quad_segs=48) for axis, d in pth + drills(npth)],
        run["profile"]["ground_nets"],
    )


def copper_for_net(net, layers, probes, owners, cuts):
    """Only use Gerber islands hit by this net, including both faces of its PTHs."""
    from shapely.affinity import scale

    points = [[], []]
    for _, side, name, xy in probes:
        if name == net:
            points[side].append(xy)
    for name, axis, _ in owners.values():
        if name == net:
            for face in points:
                face.append((axis.centroid.x, -axis.centroid.y))
    out = []
    tree = sh.STRtree(cuts)
    for copper, hits in zip(layers, points, strict=True):
        if not hits:
            out.append(sh.Polygon())
            continue
        i, j = sh.STRtree(copper).query(sh.points(hits), predicate="covered_by")
        require(len(set(i)) == len(i) == len(hits), "Unresolved ground probe")
        g = scale(
            sh.union_all([copper[k] for k in sorted(set(j))]),
            xfact=1,
            yfact=-1,
            origin=(0, 0),
        )
        subtract = [cuts[t] for t in sorted(tree.query(g, predicate="intersects"))]
        out.append(g.difference(sh.union_all(subtract)) if subtract else g)
    return out


def _target(net, pads, copper, blank, zones):
    """Prefer the same reference side even when routing changes the relative areas."""
    area = [0.0, 0.0]
    for z in blank:
        if z["net"] == net:
            area[z["side"]] += z["area"]
    if not any(area):
        require(not any(z["net"] == net for z in zones), "Zone unavailable on blank")
        # Absent a plane, use a fixed PTH medoid of the unrouted pad inventory.
        # This is only a point-to-point routing proxy, never a plane measurement.
        fixed = [p for p in pads if p["plated"]] or pads
        anchor = min(
            fixed,
            key=lambda p: (sum(math.dist(p["xy"], q["xy"]) for q in pads), p["id"]),
        )
        return None, None, anchor["id"], []
    candidates = []
    floating = []
    for side in range(2):
        if not area[side]:
            continue
        shapes = [
            sh.Polygon(r, holes).buffer(0)
            for z in zones
            if z["net"] == net and z["side"] == side
            for r, *holes in z["polys"]
            if len(r) >= 3
        ]
        fill = sh.union_all(shapes).intersection(copper[side])
        pieces = [g for g in sh.get_parts(fill) if g.area > 0]
        if pieces:
            largest = max(pieces, key=lambda p: p.area)
            candidates.append((area[side], side, largest))
        else:
            floating.append(side)
    require(candidates, "No reachable filled ground island")
    _, side, main = max(candidates, key=lambda row: row[:2])
    return side, main, None, floating


@njit(cache=True)
def _wave(mask, bridges, goals):
    """Multi-source shortest paths. Tie-break equal octile lengths by via count."""
    _, h, w = mask.shape
    costs = np.full(mask.shape, MAX_COST, np.int64)
    hops = np.full(mask.shape, 65535, np.uint16)
    trace = np.full(mask.shape, -1, np.int8)
    q = [(0, 0, 0, 0, 0)]
    q.pop()
    for l in range(2):
        for y in range(1, h - 1):
            for x in range(1, w - 1):
                if not goals[l, y, x]:
                    continue
                costs[l, y, x] = 0
                hops[l, y, x] = 0
                # A wide plane can contain millions of interior pixels.
                boundary = bridges[y, x]
                if not boundary:
                    for dx, dy in MOVES:
                        if mask[l, y + dy, x + dx] and not goals[l, y + dy, x + dx]:
                            boundary = True
                            break
                if boundary:
                    heapq.heappush(q, (0, 0, l, y, x))
    while q:
        d, n, l, y, x = heapq.heappop(q)
        if d != costs[l, y, x] or n != hops[l, y, x]:
            continue
        if bridges[y, x]:
            a = 1 - l
            if d < costs[a, y, x] or (d == costs[a, y, x] and n + 1 < hops[a, y, x]):
                costs[a, y, x] = d
                hops[a, y, x] = n + 1
                trace[a, y, x] = 8
                heapq.heappush(q, (d, n + 1, a, y, x))
        for k, (dx, dy) in enumerate(MOVES):
            u, v = x + dx, y + dy
            if not (0 <= u < w and 0 <= v < h and mask[l, v, u]):
                continue
            if dx * dy and not (mask[l, y, u] and mask[l, v, x]):
                continue
            nd = d + (1414214 if dx * dy else SCALE)
            if nd < costs[l, v, u] or (nd == costs[l, v, u] and n < hops[l, v, u]):
                costs[l, v, u] = nd
                hops[l, v, u] = n
                trace[l, v, u] = k ^ 1
                heapq.heappush(q, (nd, n, l, v, u))
    return costs, hops, trace


def distances(net, pads, copper, owners, blank, zones, step=0.05):
    """Measure all physical pads, with UUIDs to preserve duplicate pin numbers."""
    require(math.isfinite(step) and 0.01 <= step <= 0.05, "Use a 0.01–0.05 mm grid")
    pads = [p for p in pads if p["net"] == net]
    require(pads and len(copper) == 2, "Expected ground pads and two layers")
    side, main, anchor, floating = _target(net, pads, copper, blank, zones)
    bounds = sh.total_bounds(copper)
    require(np.isfinite(bounds).all(), "Ground copper missing")
    u, v = np.floor(bounds[:2] / step).astype(int) - 2
    w, h = (np.ceil(bounds[2:] / step).astype(int) + 3 - [u, v]).tolist()
    require(w * h <= 12_000_000, "Reference grid exceeds memory budget")
    xs = (np.arange(w) + u) * step
    ys = (np.arange(h) + v) * step

    def raster(g):
        safe = g.buffer(-EROSION)
        sh.prepare(safe)
        return sh.contains_xy(safe, xs[None, :], ys[:, None])

    mask = np.stack([raster(g) for g in copper])
    bridges = np.zeros((h, w), bool)
    walls = {}
    for key, (owner, axis, d) in owners.items():
        if owner != net:
            continue
        r = d / 2 + EROSION + 0.0005
        lo, bot, hi, top = axis.bounds
        reach = r + step
        x0, x1 = np.searchsorted(xs, [lo - reach, hi + reach])
        y0, y1 = np.searchsorted(ys, [bot - reach, top + reach])
        i, j = np.where(mask[0, y0:y1, x0:x1] & mask[1, y0:y1, x0:x1])
        i, j = i + y0, j + x0
        # A common wall neighbourhood must exist on both annuli. A nearby
        # trace never authorizes an inter-layer jump.
        length = sh.distance(sh.points(xs[j], ys[i]), axis)
        ok = (length >= r - 0.0005) & (length <= reach)
        i, j = i[ok], j[ok]
        require(len(i) and not bridges[i, j].any(), "Unresolved plated annulus")
        bridges[i, j] = True
        walls[key] = [(k, int(y), int(x)) for y, x in zip(i, j) for k in range(2)]
    ports = {}
    for pad in sorted(pads, key=lambda p: p["id"]):
        key = pad["id"]
        if pad["plated"]:
            require(key in walls, "Unverified ground pad hole")
            ports[key] = walls[key]
            continue
        require(len(pad["layers"]) == 1, "Unsupported non-plated multi-layer pad")
        x, y = pad["xy"]
        pos = pad["layers"][0], int(round(y / step) - v), int(round(x / step) - u)
        require(
            0 <= pos[1] < h and 0 <= pos[2] < w and mask[pos],
            "Unresolved ground pad " + key,
        )
        ports[key] = [pos]
    goals = np.zeros_like(mask)
    if main is not None:
        goals[side] = raster(main) & mask[side]
    else:
        for node in ports[anchor]:
            goals[node] = True
    require(goals.any(), "No target reached at this resolution")
    cost, hops, trace = _wave(mask, bridges, goals)
    pins = {}
    for pad in sorted(pads, key=lambda p: p["id"]):
        key = pad["id"]
        pos = min(ports[key], key=lambda row: (cost[row], hops[row], row))
        length = cost[pos]
        require(length < MAX_COST, "Disconnected ground path " + key)
        n = int(hops[pos])
        path = []
        prior = -2
        l, y, x = pos
        while True:
            k = int(trace[l, y, x])
            if k != prior or k < 0:
                path.append([l, round(float(xs[x]), 6), round(float(ys[y]), 6)])
            if k == -1:
                require(goals[l, y, x], "Invalid path termination")
                break
            if k == 8:
                l = 1 - l
            else:
                dx, dy = MOVES[k]
                x += dx
                y += dy
            prior = k
        pins[key] = {k: pad[k] for k in ("ref", "pin", "xy", "plated", "layers")}
        pins[key].update(
            mm=round(float(length) / SCALE * step, 5), transitions=n, path=path
        )
    lengths = [p["mm"] for p in pins.values()]
    return dict(
        net=net,
        mode="plane" if main is not None else "terminal_proxy",
        side=side,
        target_id=anchor,
        main_mm2=round(main.area, 5) if main is not None else None,
        uncontacted_sides=floating,
        step=step,
        erosion=EROSION,
        plated=len(walls),
        p90_mm=round(float(np.percentile(lengths, 90)), 5),
        worst_mm=max(lengths),
        pins=pins,
    )


def measure(run, cam_folder, step=0.05, extra=()):
    evidence, pads, blank, zones, layers, probes, owners, cuts, declared = _load_cam(
        Path(run).resolve(), Path(cam_folder).resolve()
    )
    names = ground_names(pads, set(extra) | set(declared))
    metrics = {}
    for net in names:
        copper = copper_for_net(net, layers, probes, owners, cuts)
        metrics[net] = distances(net, pads, copper, owners, blank, zones, step)
    main = metrics.pop(names[0])
    return dict(
        **main,
        additional=metrics,
        plane_verified=all(r["mode"] == "plane" for r in [main, *metrics.values()]),
        evidence={
            k: evidence[k]
            for k in ("inputs", "layout", "source", "selected_sha256", "artifacts")
        },
        method="ground-paths/v1",
        script=bench.digest(Path(__file__)),
        coordinates="KiCad XY mm, F.Cu=0 B.Cu=1",
        limitations=[
            "Planar grid distance only. No vertical barrel length or electrical simulation.",
            "SMD centres and projected plated walls. Target is the largest reachable filled polygon on the reference layer.",
            "Without a plane, the fixed pad medoid is only a terminal proxy.",
        ],
    )


def _delta(a, b):
    require(
        all(
            a[k] == b[k]
            for k in ("net", "mode", "side", "target_id", "step", "erosion")
        )
        and a["pins"].keys() == b["pins"].keys(),
        "Changed ground target or terminals",
    )
    changes = {}
    regressions = []
    for key, p in a["pins"].items():
        q = b["pins"][key]
        require(
            all(p[k] == q[k] for k in ("ref", "pin", "xy", "layers", "plated")),
            "Pad identity changed",
        )
        delta = round(q["mm"] - p["mm"], 5)
        hops = q["transitions"] - p["transitions"]
        if delta > 0 or hops > 0:
            regressions.append(key)
        changes[key] = dict(mm=delta, transitions=hops)
    return dict(
        net=a["net"],
        mode=a["mode"],
        side=a["side"],
        p90_mm=[a["p90_mm"], b["p90_mm"]],
        worst_mm=[a["worst_mm"], b["worst_mm"]],
        shorter=sum(c["mm"] < 0 for c in changes.values()),
        longer=sum(c["mm"] > 0 for c in changes.values()),
        same=sum(c["mm"] == 0 for c in changes.values()),
        delta=changes,
        regressions=regressions,
    )


def compare(before, after):
    """No average can hide a lengthened pad or an extra plated transition."""
    require(
        all(before[k] == after[k] for k in ("method", "script"))
        and all(
            before["evidence"][k] == after["evidence"][k] for k in ("inputs", "layout")
        )
        and before["additional"].keys() == after["additional"].keys(),
        "Different input or measurement model",
    )
    primary = _delta(before, after)
    additional = {
        k: _delta(v, after["additional"][k]) for k, v in before["additional"].items()
    }
    for row in additional.values():
        primary["regressions"].extend(row["regressions"])
    return dict(
        **primary,
        additional=additional,
        eligible=not primary["regressions"],
        plane_verified=before["plane_verified"] and after["plane_verified"],
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("cam", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--before", nargs=2, type=Path, metavar=("RUN", "CAM"))
    parser.add_argument(
        "--net", action="append", default=[], help="Add a declared ground alias"
    )
    parser.add_argument("--step", type=float, default=0.05, help="mm, default 0.05")
    args = parser.parse_args()
    args.out.mkdir(parents=True)
    current = measure(args.run, args.cam, args.step, args.net)
    bench.write(args.out / "ground.json", current)
    print(
        current["net"],
        current["mode"],
        len(current["pins"]),
        current["p90_mm"],
        current["worst_mm"],
    )
    if args.before:
        previous = measure(*args.before, args.step, args.net)
        bench.write(args.out / "before.json", previous)
        result = compare(previous, current)
        bench.write(args.out / "comparison.json", result)
        print(
            "shorter",
            result["shorter"],
            "longer",
            result["longer"],
            "eligible",
            result["eligible"],
        )
        return int(not result["eligible"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
