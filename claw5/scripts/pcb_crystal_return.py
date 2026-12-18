"""Audit a crystal guard and its local return paths on resolved two-layer GND copper.

All coordinates and distances are in mm. Use the pre-drill Gerber copper shapes,
with plated GND via centres independently matched to the drill export. The defaults
are experiment settings, not electrical limits or a manufacturing approval.
"""

import argparse
from itertools import pairwise
import json
import math
from pathlib import Path

import shapely as sh
from shapely.ops import substring


DEFAULT_LIMITS = {
    "min_main_coverage": 0.95,
    "min_guard_width_mm": 0.20,
    "via_offset_mm": 0.05,
    "max_pitch_mm": 3.0,
    "max_end_gap_mm": 1.6,
    "max_return_mm": 3.0,
}
EPS = 1e-8


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _number(value):
    return type(value) in (int, float) and math.isfinite(value)


def _xy(point):
    _require(len(point) == 2 and all(map(_number, point)), "invalid coordinate")
    return tuple(point)


def _polygon(geometry):
    _require(
        isinstance(geometry, (sh.Polygon, sh.MultiPolygon)) and geometry.is_valid,
        "expected valid polygonal copper",
    )
    return geometry


def _limits(overrides):
    overrides = {} if overrides is None else overrides
    _require(isinstance(overrides, dict) and overrides.keys() <= DEFAULT_LIMITS.keys(),
             "unknown guard limit")
    limits = {**DEFAULT_LIMITS, **overrides}
    _require(all(_number(v) and (v >= 0 if k == "via_offset_mm" else v > 0)
                 for k, v in limits.items()) and limits["min_main_coverage"] <= 1,
             "invalid guard limit")
    return limits


def _fence(guard, top, main, vias, pads, limits, fail):
    # This is the narrowest centred copper strip, including any ground pour.
    # It is not a measurement of the original EDA primitive's nominal width.
    width = 2 * guard.distance(top.boundary) if top.covers(guard) else 0.0
    if width + EPS < limits["min_guard_width_mm"]:
        fail("guard_width")
    contacts = []
    for xy in vias:
        point = sh.Point(xy)
        offset = guard.distance(point)
        if offset > limits["via_offset_mm"] + EPS:
            continue
        station = guard.project(point)
        connected = top.contains(point) and (
            offset <= EPS or top.covers(sh.LineString([point, guard.interpolate(station)]))
        )
        direct = main.contains(point)
        if not connected or not direct:
            fail("via_contact", xy=list(xy), top=connected, main=direct)
        contacts.append(dict(xy=list(xy), station_mm=station, offset_mm=offset,
                             top=connected, main=direct))
    contacts.sort(key=lambda c: (c["station_mm"], c["xy"]))
    stops = [0.0, *(c["station_mm"] for c in contacts), guard.length]

    def span(a, b):
        # Subtract only the real load-pad copper along this interval. A pad on
        # another side of the U cannot shorten this gap. Keep raw spans too.
        if pads.is_empty or b <= a:
            return b - a
        return substring(guard, a, b).difference(pads).length

    gaps = [span(a, b) for a, b in pairwise(stops)]
    raw = [b - a for a, b in pairwise(stops)]
    pitch = max(gaps[1:-1], default=0.0)
    end = max(gaps[0], gaps[-1])
    if len(contacts) < 2:
        fail("missing_fence")
    if pitch > limits["max_pitch_mm"] + EPS:
        fail("via_pitch")
    if end > limits["max_end_gap_mm"] + EPS:
        fail("end_gap")
    return dict(
        guard_width_mm=width, guard_length_mm=guard.length,
        via_count=len(contacts), direct_vias=sum(c["main"] and c["top"] for c in contacts),
        vias=contacts, max_pitch_mm=pitch, max_end_gap_mm=end,
        raw_max_pitch_mm=max(raw[1:-1], default=0.0), raw_max_end_gap_mm=max(raw[0], raw[-1]),
    )


def _return(pin, record, area, pad, top, main, vias, limits, fail):
    """Use the full path to the primary plane, not the distance to the first hole."""
    mm = record["mm"]
    _require(_number(mm) and mm >= 0, "invalid return length")
    hops = [_xy(xy) for xy in record["via"]]
    if mm > limits["max_return_mm"] + EPS:
        fail("return_length", pin=pin)
    direct = (len(hops) == 1 and hops[0] in vias and main.contains(sh.Point(hops[0]))
              and top.contains(sh.Point(hops[0])))
    if not direct:
        fail("indirect_return", pin=pin)
    path = record.get("path", [])
    if not path:
        fail("missing_path", pin=pin)
    else:
        xy = [_xy(p[1:]) for p in path]
        start = sh.Point(xy[0])
        if not area.covers(start) or (pad is not None and not pad.covers(start)):
            fail("load_origin", pin=pin)
        # pcb_plane.distances rounds length to 4 places and reports snapped
        # grid coordinates. Each diagonal has one horizontal and one vertical step.
        lengths = [math.dist(a, b) for a, b in pairwise(xy)]
        if abs(sum(lengths) - mm) > 0.0001:
            fail("path_length", pin=pin)
        if direct:
            step = max((math.dist(a, b) for a, b in pairwise(xy)), default=0.0)
            line = sh.LineString(xy) if len(xy) > 1 else start
            if (any(p[0] != 0 for p in path) or not top.covers(line)
                    or math.dist(xy[-1], hops[0]) > step / math.sqrt(2) + 1e-5):
                fail("path_contact", pin=pin)
    return dict(mm=mm, transitions=len(hops), direct=direct, via=[list(p) for p in hops])


def audit(zones, top_ground, bottom_ground, ground_vias, pins, loads, *,
          main=None, limits=None, pads=None):
    """Check zones with id, area and one open guard polyline each.

    Pass all GND via centres, pcb_plane.distances()['pins'], and a mapping
    from zone ID to the load ground pin IDs. Optional pads maps these IDs to
    their true top-side land polygons. Only pitch and end gaps omit pad spans.
    The main plane must be a single largest bottom component as in distances().
    """
    limits = _limits(limits)
    top, bottom = _polygon(top_ground), _polygon(bottom_ground)
    primary = max(sh.get_parts(bottom), key=lambda g: g.area, default=sh.Polygon())
    if main is not None:
        _require(_polygon(main).equals(primary), "main must match the primary bottom component")
    main = primary
    vias = [_xy(p) for p in ground_vias]
    _require(len(vias) == len(set(vias)), "duplicate via")
    pads = {} if pads is None else pads
    zones = list(zones)
    _require(zones and len(zones) == len(loads) and {z["id"] for z in zones} == loads.keys(),
             "zone and load coverage")
    metrics, issues, seen = {}, [], set()
    for z in zones:
        name = z["id"]
        names = list(loads[name])
        _require(names and len(set(names)) == len(names) and not seen.intersection(names),
                 "missing or repeated load pin")
        seen.update(names)
        area = _polygon(sh.Polygon([_xy(p) for p in z["area"]]))
        guard = sh.LineString([_xy(p) for p in z["guard"]])
        _require(area.area > 0 and guard.length > 0 and guard.is_simple and not guard.is_closed,
                 "invalid guard or protection area")

        def fail(kind, **details):
            issues.append(dict(zone=name, kind=kind, **details))

        coverage = area.intersection(main).area / area.area
        all_ground = area.intersection(bottom).area / area.area
        if coverage + EPS < limits["min_main_coverage"]:
            fail("main_coverage")
        lands = sh.union_all([_polygon(pads[k]) for k in names if k in pads]).intersection(top)
        result = _fence(guard, top, main, vias, lands, limits, fail)
        returns = {}
        for pin in names:
            if pin not in pins:
                fail("missing_load", pin=pin)
                continue
            returns[pin] = _return(pin, pins[pin], area, pads.get(pin), top, main, vias, limits, fail)
        metrics[name] = dict(
            area_mm2=area.area, main_coverage=coverage, bottom_coverage=all_ground,
            loads=returns, max_return_mm=max((p["mm"] for p in returns.values()), default=None),
            **result,
        )
    return dict(status="BLOCK" if issues else "PASS", limits=limits, metrics=metrics,
                issues=issues, production_approved=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path,
                        help="JSON audit arguments. Use WKT for top_ground, bottom_ground, optional main and pads values.")
    args = parser.parse_args()
    try:
        data = json.loads(args.input.read_bytes())
        for key in ("top_ground", "bottom_ground", "main"):
            if key in data:
                data[key] = sh.from_wkt(data[key])
        if "pads" in data:
            data["pads"] = {k: sh.from_wkt(v) for k, v in data["pads"].items()}
        result = audit(**data)
    except (OSError, ValueError, TypeError, KeyError, IndexError, sh.errors.GEOSException) as error:
        parser.error(str(error))
    print(json.dumps(result, indent=2, allow_nan=False))
    return int(result["status"] != "PASS")


if __name__ == "__main__":
    raise SystemExit(main())
