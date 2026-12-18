"""Fixed-layout two-layer netclass widths in mm, with common clearance and via.

The coarse capacity estimate uses the widest conductor. Static copper masks,
negotiated clearance stencils and generated traces use each net's exact width.
"""
import argparse
from collections import Counter
import json
import math
from pathlib import Path
import sys


def resolve(project, pads, native_rules=None):
    """Require a unique effective class per net and shared non-width settings."""
    from portable.route import profile

    classes = project["net_settings"]["classes"]
    by_name = {c["name"]: c for c in classes}
    owners = {}
    for p in pads:
        name = p["net"]
        if name and owners.setdefault(name, p["cls"]) != p["cls"]:
            raise ValueError("Ambiguous class for connected net")
    if (not owners or len(by_name) != len(classes)
            or not set(owners.values()) <= by_name.keys()):
        raise ValueError("Unresolved effective net classes")
    declared = {}
    for cls in sorted(set(owners.values())):
        row = by_name[cls]
        if any(type(row.get(k)) not in (float, int) or not math.isfinite(row[k])
               or row[k] < 0 or (k != "clearance" and not row[k])
               for k in ("track_width", "via_drill", "via_diameter", "clearance")):
            raise ValueError("Invalid or incomplete class dimensions")
        declared[cls] = row["track_width"]
    # Reuse the existing profile guard for clearance, via, drill and special
    # geometry, comparing all used classes after removing *only* width.
    max_width = max(declared.values())
    settings = dict(project["net_settings"],
                    classes=[dict(c, track_width=max_width) for c in classes])
    standard = profile(dict(project, net_settings=settings), pads, native_rules)
    rules = {**(native_rules or {}), **project["board"]["design_settings"]["rules"]}
    lower = max(rules["min_track_width"], rules.get("min_connection", 0))
    widths = {name: max(declared[cls], lower) for name, cls in sorted(owners.items())}
    values = set(widths.values())
    if len(values) > 8 or any(not 1 <= round(w * 1e6) <= 3000000
                              or abs(round(w * 1e6) - w * 1e6) > 1e-5
                              for w in values):
        raise ValueError("Expected up to eight positive nanometre-grid widths")
    return standard, widths


def verify(standard, widths, frame, board):
    """Reject a changed mapping, neck-down, undeclared copper or via substitution."""
    names = ("width", "clearance", "edge", "hole", "drill", "via")
    if (frame.get("net_widths") != widths or
            tuple(frame.get(k) for k in names) != standard or
            frame.get("names") != ["", *sorted(widths)]):
        raise ValueError("Width frame differs from the project")
    for net, *_, width in board["lines"]:
        if net not in widths or round(1e6 * width) != round(1e6 * widths[net]):
            raise ValueError("Trace width differs from the project")
    for net, _, _, via, hole in board["vias"]:
        if (net not in widths or round(via * 1e6) != round(standard[5] * 1e6)
                or round(hole * 1e6) != round(standard[4] * 1e6)):
            raise ValueError("Via differs from the project")
    return dict(widths_mm=sorted(set(widths.values())), nets=len(widths),
                segments_by_nm=Counter(round(v[-1] * 1e6) for v in board["lines"]))


def spoke_guard(pad, gap):
    """Keep both short-edge exits of an elongated surface thermal available.

    Neighbouring pins across the narrow pitch can collapse the isotropic
    clearance. Reserve only the two directions along the long axis.
    """
    import shapely as sh

    x, y, u, v = pad.bounds
    w, h = u - x, v - y
    if gap <= 0 or min(w, h) <= 0 or max(w, h) < 1.5 * min(w, h):
        return None
    if pad.area < .75 * w * h:
        return None
    span = 1.65 * gap
    axis = (sh.LineString([(x-span, (y+v)/2), (u+span, (y+v)/2)]) if w > h
            else sh.LineString([((x+u)/2, y-span), ((x+u)/2, v+span)]))
    return axis.buffer(min(.45 * gap, min(w, h)/2))


def stencil(widths, frame, via_same):
    """Compile bounded per-width stencils. Grid unit 0.1 mm + 0.003 mm margin."""
    sizes = sorted(set(widths.values()))
    width = max(sizes)
    clearance, via = frame["clearance"], frame["via"]
    vt = max(via / 2 + clearance, frame["drill"] / 2 + frame["hole"])
    radius = math.ceil(10 * max(width + clearance, vt + width / 2, via_same) + .03)
    if not 1 <= radius <= 32:
        raise ValueError("Outside supported multi-width radius")
    return dict(NC=len(sizes), RADIUS=max(11, radius),
                CLASS_WIDTHS=",".join(str(round(w * 1e6)) for w in sizes),
                TT_GAP=clearance, VT_BASE=vt)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, help="fresh stage or routed result directory")
    root = parser.parse_args().root
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from portable.route import read

    data = read(root / "input.json")
    dims, widths = resolve(read(root / "board.kicad_pro"), data["pads"], data.get("native_rules"))
    report = dict(widths=widths, standard=dims)
    if (root / "selected.json").exists():
        frame = root / "geometry/frame.json"
        if not frame.exists():
            frame = next(root.glob("*/frame.json"))
        report["verification"] = verify(dims, widths, read(frame), read(root / "selected.json"))
    print(json.dumps(report, indent=2))
