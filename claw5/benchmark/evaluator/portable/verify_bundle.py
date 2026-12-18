"""Rebuild and verify a fixed-layout two-layer routing proposal in isolation."""

import hashlib
import json
import math
import re
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parents[1]))
from portable import route

bench = route.bench
LAYERS = ("F.Cu", "B.Cu")
PHASES = ("refill", "reopen")
FILES = ("board.kicad_pcb", "board.kicad_pro", "board.kicad_dru")


def _hash(rows):
    return hashlib.sha256(json.dumps(sorted(rows)).encode()).hexdigest()


def _selected(data):
    """Canonical route signature in KiCad integer nanometres, independent of UUID."""
    rows = []

    def nm(value):
        if type(value) not in (int, float) or not math.isfinite(value):
            raise ValueError("Invalid millimetre value")
        return round(value * 1_000_000)

    for net, x, y, u, v, side, width in data["lines"]:
        a, b = sorted(((nm(x), nm(y)), (nm(u), nm(v))))
        if (
            type(side) is not int
            or side not in (0, 1)
            or a == b
            or not isinstance(net, str)
            or not net
            or nm(width) <= 0
        ):
            raise ValueError("Invalid track in selected.json")
        rows.append(("line", net, a, b, side, nm(width)))
    for net, x, y, diameter, drill in data["vias"]:
        if not isinstance(net, str) or not net or not 0 < nm(drill) < nm(diameter):
            raise ValueError("Invalid via in selected.json")
        rows.append(("via", net, nm(x), nm(y), nm(diameter), nm(drill)))
    return _hash(rows)


def _geometry(board, p):
    """Read saved copper. Match the benchmark's 0.4 mm straight segment cutoff."""
    layers = (p.F_Cu, p.B_Cu)
    joints, pads = defaultdict(list), defaultdict(list)
    length = hv = short = arcs = bends = right = 0
    holes, rows = [], []
    parts = []
    for fp in board.GetFootprints():
        pos = fp.GetPosition()
        pins = []
        for pad in fp.Pads():
            pads[pad.GetNetname()].append(pad)
            xy = pad.GetPosition()
            pins.append(
                (
                    pad.GetNumber(),
                    pad.GetNetname(),
                    xy.x,
                    xy.y,
                    pad.GetSizeX(),
                    pad.GetSizeY(),
                    pad.GetDrillSizeX(),
                    pad.GetDrillSizeY(),
                )
            )
        parts.append(
            (
                fp.GetReference(),
                fp.GetFPIDAsString(),
                pos.x,
                pos.y,
                fp.GetOrientationDegrees(),
                fp.GetLayer(),
                sorted(pins),
            )
        )
    for item in board.GetTracks():
        net = item.GetNetname()
        if isinstance(item, p.PCB_VIA):
            pads[net].append(item)
            pt = item.GetPosition()
            # The no-layer PCB_VIA.GetWidth() asserts on KiCad 10.
            front, back = (item.GetWidth(layer) for layer in layers)
            hole = item.GetDrillValue()
            holes.append(
                (
                    net,
                    pt.x,
                    pt.y,
                    front,
                    back,
                    hole,
                    item.TopLayer(),
                    item.BottomLayer(),
                    item.GetViaType(),
                )
            )
            rows.append(("via", net, pt.x, pt.y, front, hole))
            continue
        n = item.GetLength()
        length += n
        if isinstance(item, p.PCB_ARC):
            arcs += 1
            continue
        a, b = item.GetStart(), item.GetEnd()
        layer = item.GetLayer()
        start, end = sorted(((a.x, a.y), (b.x, b.y)))
        rows.append(("line", net, start, end, layers.index(layer), item.GetWidth()))
        if a.x == b.x or a.y == b.y:
            hv += n
        short += n < 399999
        for u, v in ((a, b), (b, a)):
            joints[net, layer, u.x, u.y].append((v.x - u.x, v.y - u.y))
    for (net, layer, x, y), directions in joints.items():
        if len(directions) != 2:
            continue
        (a, b), (u, v) = directions
        if a * v == b * u or any(
            t.IsOnLayer(layer) and t.HitTest(p.VECTOR2I(x, y)) for t in pads[net]
        ):
            continue
        bends += 1
        right += a * u + b * v == 0
    # Union per net and physical layer, keeping voids and distinct grounds.
    fills = {}
    for zone in board.Zones():
        net = zone.GetNetname()
        if zone.GetIsRuleArea() or not net:
            continue
        sides = fills.setdefault(net, {})
        for label, layer in zip(LAYERS, layers):
            if zone.IsOnLayer(layer) and zone.HasFilledPolysForLayer(layer):
                if label not in sides:
                    sides[label] = p.SHAPE_POLY_SET()
                sides[label].BooleanAdd(zone.GetFilledPolysList(layer))
    areas = {
        net: {k: round(poly.Area() / 1e12, 8) for k, poly in sides.items()}
        for net, sides in fills.items()
    }
    board.BuildConnectivity()
    return dict(
        layout=_hash(parts),
        opens=board.GetConnectivity().GetUnconnectedCount(False),
        holes_sha256=_hash(holes),
        route_sha256=_hash(rows),
        planes=areas,
        vias=len(holes),
        mm=round(length / 1e6, 3),
        tracks=len(rows) - len(holes) + arcs,
        bends=bends,
        short=short,
        right=right,
        arcs=arcs,
        hv_pct=round(100 * hv / max(1, length), 3),
    )


def _native(base, dest):
    """KiCad Python only. No SaveBoard and no writes to the baseline."""
    import atexit

    import pcbnew as p
    import wx

    sink = wx.LogStderr()
    _previous = wx.Log.SetActiveTarget(sink)
    atexit.register(wx.Log.FlushActive)
    for label, root in (("before", base), ("after", dest)):
        board = p.LoadBoard(str(root / "candidate/board.kicad_pcb"))
        if board.GetCopperLayerCount() != 2:
            raise ValueError("Expected two copper layers")
        bench.write(dest / (label + ".json"), _geometry(board, p))


def _areas(before, after):
    nets = sorted(set(before) | set(after))

    def normalize(values):
        return {n: {k: values.get(n, {}).get(k, 0.0) for k in LAYERS} for n in nets}

    a, b = normalize(before), normalize(after)
    delta = {n: {k: round(b[n][k] - a[n][k], 8) for k in LAYERS} for n in nets}
    all_nets = dict(before=a, after=b, delta=delta)
    ground = {
        key: {
            n: sides
            for n, sides in table.items()
            if re.fullmatch(
                r"(?:[A-Z]*GND[A-Z0-9_-]*|VSS[A-Z0-9_-]*|GROUND|EARTH|0V)",
                n.rsplit("/", 1)[-1].upper(),
            )
        }
        for key, table in all_nets.items()
    }
    return ground, all_nets


def _warnings(before, after):
    added = {s: dict(Counter(after[s]) - Counter(before[s])) for s in PHASES}
    limits = {
        name: {s: sorted(k for k, v in table[s].items() if v >= 199) for s in PHASES}
        for name, table in (("before", before), ("after", after))
    }
    return dict(before=before, after=after, added=added, possible_limits=limits)


def _audit(folder, checks):
    warnings = {}
    for name in (*FILES, "refill.json", "reopen.json"):
        path = folder / name
        expected = checks["artifacts"].get(name)
        if name == FILES[2] and expected is None and not path.exists():
            continue
        if bench.digest(path) != expected:
            raise ValueError("Stale evidence: " + str(path))
    for phase in PHASES:
        evidence = bench.read(folder / (phase + ".json"))
        if bench.tally(evidence) != checks[phase]:
            raise ValueError("DRC tally mismatch")
        warnings[phase] = dict(
            Counter(
                row["type"]
                for row in evidence["violations"]
                if row["severity"] == "warning"
            )
        )
    return warnings


def _clean(checks):
    return (
        checks["status"] == "REVIEW"
        and not checks["project_exclusions"]
        and not any(
            checks[s][key]
            for s in PHASES
            for key in ("errors", "excluded", "opens", "parity")
        )
    )


def _files(folder):
    return {k: bench.digest(folder / k) for k in FILES if (folder / k).is_file()}


def verify(base, dest):
    """Use the signed baseline only for comparison. Route only the supplied proposal."""
    base, dest = Path(base).resolve(), Path(dest).resolve()
    work, candidate = dest / "rebuild", dest / "candidate"
    if base == dest or base in dest.parents or dest in base.parents:
        raise ValueError("Verification must use a separate destination")
    if any(
        (dest / f).exists()
        for f in (
            "rebuild",
            "candidate",
            "verification.json",
            "before.json",
            "after.json",
            "native.log",
        )
    ):
        raise FileExistsError("Use a fresh verification directory")
    report = dict(hard=False, before={}, after={}, warnings={}, ground={}, gates={})
    try:
        frozen = bench.read(base / "policy.json")["inputs"]
        if frozen != _files(base):
            raise ValueError("Frozen input does not match policy")
        prior = bench.read(base / "result.json")
        before_checks = prior["checks"]
        old = _audit(base / "candidate", before_checks)
        proposal = dest / "selected.json"
        proposed = bench.read(proposal)
        signature = _selected(proposed)
        report["inputs"] = dict(frozen=frozen, selected=bench.digest(proposal))
        route.stage(base, work)
        bench.write(work / "selected.json", proposed)
        added = route.copper(work, "add")
        route.stage(base, candidate)
        (work / "routed.kicad_pcb").replace(candidate / "board.kicad_pcb")
        after_checks = bench.inspect_board(candidate, timeout=330)
        new = _audit(candidate, after_checks)
        with (dest / "native.log").open("xb") as log:
            subprocess.run(
                [bench.KPY, "-B", "-W", "ignore", HERE, "--native", base, dest],
                stdout=log,
                stderr=log,
                timeout=330,
                check=True,
            )
        a, b = (bench.read(dest / (key + ".json")) for key in ("before", "after"))
        report["ground"], report["planes"] = _areas(a.pop("planes"), b.pop("planes"))
        a["checks"], b["checks"] = before_checks, after_checks
        report.update(before=a, after=b, warnings=_warnings(old, new))
        rules = {k: v for k, v in frozen.items() if k != FILES[0]}
        gates = dict(
            layout=a["layout"] == b["layout"] == added["layout"] == prior["layout"],
            rules=all(
                {k: v for k, v in _files(path).items() if k != FILES[0]} == rules
                for path in (base / "candidate", candidate)
            ),
            replay=(
                not b["arcs"]
                and signature == b["route_sha256"]
                and report["inputs"]["selected"] == bench.digest(proposal)
            ),
            native=_clean(after_checks),
            opens=not (added["unconnected"] or b["opens"]),
            warnings=not any(report["warnings"]["added"].values()),
            holes=a["holes_sha256"] == b["holes_sha256"],
            baseline=prior["hard"] and _clean(before_checks) and not a["opens"],
        )
        report.update(gates=gates, hard=all(gates.values()))
    except (
        OSError,
        KeyError,
        TypeError,
        ValueError,
        OverflowError,
        subprocess.SubprocessError,
    ) as exc:
        report["failure"] = f"{type(exc).__name__}: {exc}"
    bench.write(dest / "verification.json", report)
    return report


if __name__ == "__main__":
    if sys.argv[1:2] == ["--native"]:
        _native(Path(sys.argv[2]), Path(sys.argv[3]))
    else:
        import argparse

        parser = argparse.ArgumentParser(description=__doc__)
        parser.add_argument("base")
        parser.add_argument("dest")
        result = verify(**vars(parser.parse_args()))
        print(result.get("failure", result["gates"]))
        sys.exit(0 if result["hard"] else 1)
