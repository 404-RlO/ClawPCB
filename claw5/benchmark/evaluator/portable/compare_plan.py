"""Compare two completed fixed-layout routing runs without changing either project."""

import argparse
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve()
if __package__ in (None, ""):
    sys.path.insert(0, str(HERE.parents[1]))
from portable import cohesion, verify_bundle as audit

bench = audit.bench
BENEFITS = ("paired_mm", "uniform_mm", "corners")
SHAPE = ("mm", "hv_pct", "short", "bends", "right", "tracks")


def _contacts(board, p, extra):
    """Look for positive-area overlap between a pad and its own layer's zone fill."""
    names = {z.GetNetname(): {} for z in board.Zones() if not z.GetIsRuleArea()}
    known, _ = audit._areas(names, {})
    grounds = set(known["before"]) | set(extra)
    direct = {}
    for label, layer in zip(audit.LAYERS, (p.F_Cu, p.B_Cu)):
        fills = {}
        for zone in board.Zones():
            net = zone.GetNetname()
            if (net not in grounds or zone.GetIsRuleArea() or not zone.IsOnLayer(layer)
                    or not zone.HasFilledPolysForLayer(layer)):
                continue
            if net not in fills:
                fills[net] = p.SHAPE_POLY_SET()
            fills[net].BooleanAdd(zone.GetFilledPolysList(layer))
        for pad in board.GetPads():
            name = pad.GetNetname()
            if (name not in fills or not pad.IsOnLayer(layer)
                    or pad.GetAttribute() == p.PAD_ATTRIB_NPTH):
                continue
            overlap = p.SHAPE_POLY_SET()
            overlap.BooleanIntersection(fills[name], pad.GetEffectivePolygon(layer))
            if overlap.Area() > 0:
                key = label + "/" + pad.m_Uuid.AsString()
                direct[key] = dict(layer=label, net=name, pad=pad.GetNumber(),
                                   ref=pad.GetParentFootprint().GetReference())
    return direct


def _native(base, trial, dest):
    import atexit
    import pcbnew as p
    import wx

    sink = wx.LogStderr()
    _previous = wx.Log.SetActiveTarget(sink)
    atexit.register(wx.Log.FlushActive)
    source = p.LoadBoard(str(base / "board.kicad_pcb"))
    if source.GetCopperLayerCount() != 2 or list(source.GetTracks()):
        raise ValueError("Expected an unrouted two-layer input")
    frozen = audit._geometry(source, p)["layout"]
    extra = bench.read(dest / "profile.json")["ground_nets"]
    for label, root in (("before", base), ("after", trial)):
        board = p.LoadBoard(str(root / "candidate/board.kicad_pcb"))
        if board.GetCopperLayerCount() != 2:
            raise ValueError("Candidate stackup changed")
        metrics = audit._geometry(board, p)
        # Use original nanometres at the pass/fail boundary, not rounded display values.
        tracks = [t for t in board.GetTracks() if not isinstance(t, p.PCB_VIA)]
        total = sum(t.GetLength() for t in tracks)
        axial = sum(t.GetLength() for t in tracks if not isinstance(t, p.PCB_ARC)
                    and (t.GetStart().x == t.GetEnd().x or t.GetStart().y == t.GetEnd().y))
        metrics.update(mm=total / 1e6, hv_pct=100 * axial / max(total, 1))
        metrics.update(source_layout=frozen, direct=_contacts(board, p, extra), layers={})
        for key, layer in zip(audit.LAYERS, (p.F_Cu, p.B_Cu)):
            # Keep through vias as terminals for the same bend definition on each side.
            items = [t for t in board.GetTracks()
                     if isinstance(t, p.PCB_VIA) or t.GetLayer() == layer]
            view = SimpleNamespace(GetTracks=lambda rows=items: rows, GetFootprints=board.GetFootprints,
                                   Zones=tuple, BuildConnectivity=lambda: None,
                                   GetConnectivity=board.GetConnectivity)
            values = audit._geometry(view, p)
            metrics["layers"][key] = {k: values[k] for k in SHAPE}
        bench.write(dest / (label + ".json"), metrics)


def _load(root):
    policy = bench.read(root / "policy.json")
    frozen = policy["inputs"]
    if audit._files(root) != frozen:
        raise ValueError("Frozen project hash mismatch: " + str(root))
    candidate = root / "candidate"
    result = bench.read(root / "result.json")
    checks = result["checks"]
    warnings = audit._audit(candidate, checks)
    if checks != bench.read(candidate / "checks.json"):
        raise ValueError("Candidate evidence mismatch: " + str(root))
    data = bench.read(root / "input.json")
    frame = root / "geometry/frame.json"
    if not frame.exists():
        # Earlier raw routes keep frames in numbered passes. Some early
        # plane-only passes have no search frame, so use the last real one.
        options = [p for p in root.glob("*/frame.json") if p.parent.name.isdecimal()]
        if not options:
            raise ValueError("Missing routing frame: " + str(root))
        frame = max(options, key=lambda p: int(p.parent.name))
    frame = bench.read(frame)
    params = (bench.read(root / "board.kicad_pro"), data["pads"], data.get("native_rules"))
    selected = bench.read(root / "selected.json")
    if policy.get("multi_width"):
        from portable.widths import resolve, verify

        dims, widths = resolve(*params)
        verify(dims, widths, frame, selected)
        width, gap, *_ = dims
    else:
        width, gap, *_ = audit.route.profile(*params)
    if width != frame["width"] or gap != frame["clearance"]:
        raise ValueError("Routing frame disagrees with project rules")
    profile = dict(width=width, clearance=gap, ground_nets=sorted(frame.get("ground_nets", [])))
    if policy.get("multi_width"):
        profile["net_widths"] = widths
    # Compare the exact project sidecar set, including any added custom rule file.
    expected = {k: v for k, v in frozen.items() if k != audit.FILES[0]}
    actual = {k: v for k, v in audit._files(candidate).items() if k != audit.FILES[0]}
    return dict(frozen=frozen, data_layout=data["layout"], profile=profile, result=result,
                warnings=warnings, selected=selected,
                rules=expected == actual)


def _enrich(metrics, run):
    source = run["selected"]
    rows, vias = source["lines"], source["vias"]
    result = run["result"]
    checks = result["checks"]
    metrics.update(cohesion.measure(rows, vias, run["profile"]), checks=checks)
    for i, name in enumerate(audit.LAYERS):
        layer = [r for r in rows if r[5] == i]
        metrics["layers"][name].update(cohesion.measure(layer, vias, run["profile"]))
    return dict(
        layout=(run["data_layout"] == result["layout"] == metrics["source_layout"]
                == metrics["layout"]),
        native=bool(result["hard"] and audit._clean(checks)
                    and not metrics["opens"] and not result["opens"]),
        replay=(not metrics["arcs"] and audit._selected(source) == metrics["route_sha256"]),
        rules=run["rules"],
    )


def _ground(a, b, extra):
    ground, planes = audit._areas(a["planes"], b["planes"])
    for category in ground:
        for net in extra:
            if net in planes[category]:
                ground[category][net] = planes[category][net]
    old, new = a["direct"], b["direct"]
    ground.update(lost_pads=[v for k, v in old.items() if new.get(k) != v],
                  direct_before=len(old), direct_after=len(new))
    return ground


def _gates(a, b, ground, warnings):
    gates = dict(
        warnings=not any(warnings["added"].values()),
        vias=b["vias"] <= a["vias"],
        ground_area=all(delta >= -0.01 for layers in ground["delta"].values()
                        for delta in layers.values()),
        ground_contacts=not ground["lost_pads"],
        length=b["mm"] <= a["mm"] * 1.005 + 1e-9,
        axial=b["hv_pct"] >= a["hv_pct"] - 0.5,
        gain=(any(b[k] > a[k] for k in BENEFITS)
              or b["vias"] < a["vias"] or b["bends"] < a["bends"]),
    )
    for k in ("bends", "short", "right"):
        gates[k] = b[k] <= a[k]
    for k in BENEFITS:
        gates[k] = b[k] >= a[k]
        for layer in audit.LAYERS:
            gates[layer + "." + k] = b["layers"][layer][k] >= a["layers"][layer][k]
    return gates


def compare(base, trial, dest):
    """Read the original native DRC receipts and re-open both saved copper layouts."""
    base, trial, dest = (Path(p).resolve() for p in (base, trial, dest))
    if any(dest == root or root in dest.parents for root in (base, trial)):
        raise ValueError("Write comparison evidence outside both projects")
    dest.mkdir(parents=True)
    report = dict(accepted=False, gates={}, before={}, after={}, ground={},
                  limitations=[
                      "Ground contacts measure same-layer filled-zone overlap only.",
                      "Return impedance, current capacity, layer transitions, timing and CAM not verified.",
                      "Counts use reported warning categories. See warnings.possible_limits.",
                  ])
    try:
        left, right = _load(base), _load(trial)
        gates = report["gates"]
        gates["same_inputs"] = left["frozen"] == right["frozen"]
        gates["same_profile"] = left["profile"] == right["profile"]
        if not all(gates.values()):
            raise ValueError("Inputs or measurement constraints differ")
        bench.write(dest / "profile.json", left["profile"])
        with (dest / "native.log").open("xb") as log:
            subprocess.run([bench.KPY, "-B", "-W", "ignore", HERE, "--native", base, trial, dest],
                           check=True, timeout=330, stdout=log, stderr=log)
        a, b = (bench.read(dest / (key + ".json")) for key in ("before", "after"))
        for label, side, run in (("before", a, left), ("after", b, right)):
            gates.update({label + "." + k: v for k, v in _enrich(side, run).items()})
        ground = _ground(a, b, left["profile"]["ground_nets"])
        warnings = audit._warnings(left["warnings"], right["warnings"])
        gates.update(_gates(a, b, ground, warnings))
        if not ground["before"]:
            report["limitations"].append("No recognized filled ground net; no plane return claim.")
        report.update(before=a, after=b, ground=ground, warnings=warnings,
                      inputs=left["frozen"], accepted=all(gates.values()))
    except (KeyError, ValueError, TypeError, IndexError, OSError, OverflowError,
            subprocess.SubprocessError) as exc:
        report["failure"] = f"{type(exc).__name__}: {exc}"
    bench.write(dest / "comparison.json", report)
    return report


if __name__ == "__main__":
    if sys.argv[1:2] == ["--native"]:
        _native(*map(Path, sys.argv[2:]))
    else:
        parser = argparse.ArgumentParser(description=__doc__)
        for arg in ("base", "trial", "dest"):
            parser.add_argument(arg)
        output = compare(**vars(parser.parse_args()))
        print(output.get("failure", [k for k, ok in output["gates"].items() if not ok]))
        sys.exit(0 if output["accepted"] else 1)
