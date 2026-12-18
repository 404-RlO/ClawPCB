"""Electrical rules v1: bind before placement, reserve from live pad geometry (mm)."""

import argparse
import json
import math
from pathlib import Path

import shapely as sh


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def parse(raw):
    def unique(items):
        require(len(items) == len(dict(items)), "duplicate JSON field")
        return dict(items)

    spec = json.loads(raw, object_pairs_hook=unique)
    require(
        isinstance(spec, dict)
        and set(spec) == {"format", "units", "ground", "source", "rules"},
        "profile fields",
    )
    require(
        spec["format"] == "claw5.electrical/v1" and spec["units"] == "mm",
        "format/units",
    )

    def name(v):
        return isinstance(v, str) and bool(v.strip()) and v == v.strip()

    require(name(spec["ground"]) and name(spec["source"]), "ground/source")
    require(isinstance(spec["rules"], list) and spec["rules"], "empty rules")
    seen = set()
    fields = "id type anchor pins nets crystal loads feedback layer max_signal_vias exclude_other_nets guard margin buffer"
    for r in spec["rules"]:
        require(isinstance(r, dict) and set(r) == set(fields.split()), "rule fields")
        for k in ("id", "anchor", "crystal"):
            require(name(r[k]), k)
        for k in ("pins", "nets", "loads"):
            v = r[k]
            require(
                isinstance(v, list)
                and len(v) == 2
                and all(map(name, v))
                and v[0] != v[1],
                k,
            )
        require(r["feedback"] is None or name(r["feedback"]), "feedback")
        require(
            r["type"] == "passive_crystal"
            and r["layer"] == "top"
            and type(r["max_signal_vias"]) is int
            and r["max_signal_vias"] == 0
            and r["exclude_other_nets"] == ["top", "bottom"]
            and r["guard"] in ("reserve", "ground_u"),
            "unsupported policy",
        )
        for k in ("margin", "buffer"):
            v = r[k]
            require(type(v) in (int, float) and math.isfinite(v) and 0 < v <= 100, k)
        require(spec["ground"] not in r["nets"], "ground is a signal")
        refs = members(r)
        require(r["anchor"] not in refs, "anchor is a member")
        keys = [
            ("id", r["id"]),
            *(("net", n) for n in r["nets"]),
            *(("part", n) for n in refs),
            *((r["anchor"], n, "pin") for n in r["pins"]),
        ]
        require(
            len(set(keys)) == len(keys) and seen.isdisjoint(keys),
            "duplicate ID, part, net or pin",
        )
        seen.update(keys)
    require(
        not any(("part", r["anchor"]) in seen for r in spec["rules"]),
        "overlapping anchor",
    )
    return spec


def members(r):
    return [r["crystal"], *r["loads"]] + ([r["feedback"]] if r["feedback"] else [])


def placement_domains(domains, electrical):
    """Compile each rigid MCU+peripherals option before pruning the placement beam.

    Floorplanner coordinates are mil. Only this adapter converts them. Local
    pads are keyed by pin number so rotating a group needs no rewritten nets.
    """
    require(
        set(electrical) == {"profile", "pinmap", "span_weight"}, "electrical fields"
    )
    spec = parse(json.dumps(electrical["profile"]))
    pins = electrical["pinmap"]
    bind(spec, pins)
    weight = electrical["span_weight"]
    require(
        type(weight) in (int, float) and math.isfinite(weight) and weight >= 0,
        "span weight",
    )
    required = {r["anchor"] for r in spec["rules"]}
    seen = set()
    result = []
    for domain in domains:
        require(domain, "empty placement domain")
        refs = set(domain[0]["parts"])
        anchors = required & refs
        if not anchors:
            result.append(domain)
            continue
        rules = [r for r in spec["rules"] if r["anchor"] in anchors]
        require(
            len(anchors) == 1
            and not seen.intersection(anchors)
            and refs == anchors.union(*(members(r) for r in rules)),
            "one rigid domain per MCU and all its oscillators",
        )
        seen.update(anchors)
        options = []
        for item in domain:
            require(set(item["parts"]) == refs, "inconsistent electrical domain")
            pads = []
            found = set()
            for ref, pin, x, y, w, h in item["pads_mil"]:
                require(
                    ref in refs and (ref, pin) not in found and pin in pins[ref],
                    "invalid terminal",
                )
                require(
                    any(l <= x <= r and b <= y <= t for l, b, r, t in item["boxes"]),
                    "unbound pad",
                )
                found.add((ref, pin))
                pads.append(
                    (
                        ref,
                        pins[ref][pin],
                        x * 0.0254,
                        y * 0.0254,
                        w * 0.0254,
                        h * 0.0254,
                    )
                )
            require(
                found == {(ref, num) for ref in refs for num in pins[ref]},
                "incomplete electrical domain",
            )
            try:
                zones = plan(dict(spec, rules=rules), pins, pads)
            except PlacementConflict:
                options.append(dict(item, blocked=True))
                continue
            reservations = [
                [x / 0.0254 for x in rect] for z in zones for rect in z["boxes"]
            ]
            span = sum(sum(z["span_mm"].values()) for z in zones)
            options.append(
                dict(
                    item,
                    zones=zones,
                    reservations=reservations,
                    penalty=item.get("penalty", 0) + weight * span / 0.0254,
                )
            )
        result.append(options)
    require(seen == required, "missing controller placement")
    return result


class PlacementConflict(ValueError):
    """Reject a single geometric option, not the complete profile."""


def bind(spec, pins):
    """No layout required. A two-terminal resistor and a crystal can be topologically identical.
    Roles come from the declared BOM mapping, never a guess based on the reference prefix.
    """
    for r in spec["rules"]:
        name = r["id"]
        nets = r["nets"]
        anchor = r["anchor"]
        require(
            [pins.get(anchor, {}).get(k) for k in r["pins"]] == nets,
            name + " anchor pin mismatch",
        )
        for ref in members(r):
            expected = sorted(
                [nets[r["loads"].index(ref)], spec["ground"]]
                if ref in r["loads"]
                else nets
            )
            require(
                sorted(pins.get(ref, {}).values()) == expected,
                name + " unexpected wiring " + ref,
            )
        for n in nets:
            actual = [ref for ref, v in pins.items() for val in v.values() if val == n]
            expected = [anchor, r["crystal"], r["loads"][nets.index(n)]]
            if r["feedback"]:
                expected.append(r["feedback"])
            require(
                sorted(actual) == sorted(expected), name + " unexpected pin on " + n
            )
    return [
        {"id": r["id"], "anchor": r["anchor"], "parts": members(r), "nets": r["nets"]}
        for r in spec["rules"]
    ]


def u_path(grounds, bounds, anchor, offset, far_cut=0.5):
    """Wrap the three outer edges, leaving the controller-facing throat open."""
    axis = int(abs(grounds[0][1] - grounds[1][1]) > abs(grounds[0][0] - grounds[1][0]))
    other = 1 - axis

    def local(xy):
        return xy[axis], xy[other]

    a, b = sorted(map(local, grounds))
    lo, hi = bounds[axis] - offset, bounds[axis + 2] + offset
    mid = (bounds[other] + bounds[other + 2]) / 2
    sign = 1 if anchor[other] < mid else -1
    far = bounds[other + (2 if sign > 0 else 0)] + sign * offset
    c = min(
        0.5,
        (a[0] - lo) * 0.5,
        (hi - b[0]) * 0.5,
        abs(far - a[1]) * 0.3,
        abs(far - b[1]) * 0.3,
    )
    require(c > 0.05, "no space for guard")
    d = min(far_cut, (hi - lo) * 0.4, abs(far - a[1]) * 0.6, abs(far - b[1]) * 0.6)
    points = [
        a,
        (lo + c, a[1]),
        (lo, a[1] + sign * c),
        (lo, far - sign * d),
        (lo + d, far),
        (hi - d, far),
        (hi, far - sign * d),
        (hi, b[1] + sign * c),
        (hi - c, b[1]),
        b,
    ]
    return [tuple(round(z, 6) for z in local(p)) for p in points]


def plan(spec, pins, pads):
    """Pad rows (ref,net,x,y,w,h), top projection. Do not inflate the full MCU body."""
    bind(spec, pins)
    result = []
    boxes = []
    for ref, n, x, y, w, h in pads:
        require(
            all(map(math.isfinite, (x, y, w, h))) and min(w, h) > 0, "pad dimensions"
        )
        boxes.append((ref, n, sh.box(x - w / 2, y - h / 2, x + w / 2, y + h / 2)))
    for r in spec["rules"]:
        name = r["id"]
        group = members(r)

        def land(ref, n, name=name):
            found = [box for a, b, box in boxes if (a, b) == (ref, n)]
            require(
                len(found) == 1, name + " missing or ambiguous pad " + ref + " " + n
            )
            return found[0]

        for ref in group:
            for n in pins[ref].values():
                land(ref, n)
        cluster = sh.union_all([box for ref, n, box in boxes if ref in group]).envelope
        ports = [land(r["anchor"], n) for n in r["nets"]]
        throat = sh.union_all(ports).envelope
        ground = [land(ref, spec["ground"]).centroid.coords[0] for ref in r["loads"]]
        body = cluster.buffer(r["margin"], join_style="bevel")
        # Use the narrow anchor pair as the opening. Connect to the nearest side
        # of the component group, without claiming adjacent MCU pins.
        foot = sh.shortest_line(cluster, throat.centroid).coords[0]
        # A diagonal approach also needs space to turn from the far capacitor.
        if all(
            not cluster.bounds[k]
            <= throat.centroid.coords[0][k]
            <= cluster.bounds[k + 2]
            for k in (0, 1)
        ):
            foot = list(foot)
            axis = int(
                abs(ground[0][1] - ground[1][1]) > abs(ground[0][0] - ground[1][0])
            )
            foot[axis] = cluster.bounds[
                axis if foot[axis] > cluster.centroid.coords[0][axis] else axis + 2
            ]
        # Stop the wider turning lane before the adjacent row of MCU lands.
        end = list(throat.bounds)
        axis = int(
            abs(ports[0].centroid.y - ports[1].centroid.y)
            < abs(ports[0].centroid.x - ports[1].centroid.x)
        )
        side = axis if foot[axis] < throat.centroid.coords[0][axis] else axis + 2
        end[axis] = end[axis + 2] = end[side] + (-0.5 if side < 2 else 0.5)
        lane = sh.union_all([sh.box(*end), sh.Point(foot)]).envelope.buffer(
            0.06, join_style="mitre"
        )
        opening = list(throat.bounds)
        opening[side] = end[axis]
        entry = sh.box(*opening).buffer(0.06, join_style="mitre")
        neck = entry.union(lane)
        region = body.union(neck)
        require(region.geom_type == "Polygon", name + " disconnected region")
        if any(region.intersects(sh.Polygon(peer["area"])) for peer in result):
            raise PlacementConflict(name + " overlapping crystal regions")
        guard = []
        if r["guard"] == "ground_u":
            # B10 9 mil ground track radius + 8 mil clearance including margin.
            for cut in (0.5, 1.0, 1.5, 2.0):
                guard = u_path(
                    ground,
                    cluster.bounds,
                    throat.centroid.coords[0],
                    r["margin"] * 0.70,
                    cut,
                )
                wire = sh.LineString(guard)
                if (
                    wire.is_simple
                    and region.covers(wire)
                    and all(
                        wire.distance(box) >= 0.32
                        for ref, n, box in boxes
                        if n != spec["ground"]
                    )
                ):
                    break
            else:
                raise PlacementConflict(name + " no safe ground guard")
        foreign = [
            ref
            for ref, n, box in boxes
            if ref not in group
            and not (ref == r["anchor"] and n in r["nets"])
            and box.intersects(region)
        ]
        if foreign:
            raise PlacementConflict(
                name + " placement conflict " + str(sorted(set(foreign)))
            )
        result.append(
            {
                "id": name,
                "anchor": r["anchor"],
                "parts": group,
                "nets": r["nets"],
                "ground": spec["ground"],
                "area": list(region.exterior.coords),
                "boxes": [body.bounds, lane.bounds, entry.bounds],
                "guard": guard,
                "buffer": r["buffer"],
                "span_mm": {
                    n: round(
                        ports[i].centroid.distance(land(r["crystal"], n).centroid), 4
                    )
                    for i, n in enumerate(r["nets"])
                },
            }
        )
    return result


def verify(zones, shapes):
    """shapes: (id,net,layer,kind,copper polygon). Layer 0 spans both copper layers."""
    issues = []
    metrics = {}
    for z in zones:
        area = sh.Polygon(z["area"])
        ground = z["ground"]
        nets = z["nets"]
        counters = {n: {"vias": 0, "tracks": 0} for n in nets}
        intruders = set()
        guard = []
        for uid, n, layer, kind, copper in shapes:
            if n == ground:
                if layer == 1 and kind in ("LINE", "ARC"):
                    guard.append(copper)
                continue
            if n in nets:
                if kind == "VIA":
                    counters[n]["vias"] += 1
                if kind in ("LINE", "ARC"):
                    counters[n]["tracks"] += 1
                reason = (
                    "clock_via"
                    if kind == "VIA"
                    else "clock_layer"
                    if layer != 1
                    else "clock_escape"
                    if not area.covers(copper)
                    else None
                )
            elif area.intersects(copper):
                intruders.add(n)
                reason = "foreign_copper"
            else:
                continue
            if reason:
                issues.append(
                    {
                        "rule": z["id"],
                        "kind": reason,
                        "net": n,
                        "layer": layer,
                        "object": uid,
                    }
                )
        for n, v in counters.items():
            if not v["tracks"]:
                issues.append({"rule": z["id"], "kind": "missing_route", "net": n})
        gap = None
        if z["guard"]:
            gap = sh.LineString(z["guard"]).difference(sh.union_all(guard)).length
            if gap > 1e-5:
                issues.append(
                    {"rule": z["id"], "kind": "guard_gap", "missing_mm": round(gap, 5)}
                )
        metrics[z["id"]] = {
            "signals": counters,
            "foreign_nets": sorted(intruders),
            "guard_gap_mm": gap,
        }
    return {
        "status": "BLOCK" if issues else "GEOMETRY_PASS",
        "metrics": metrics,
        "issues": issues,
        "production_approved": False,
    }


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("profile", type=Path)
    args = cli.parse_args()
    print("format OK", [r["id"] for r in parse(args.profile.read_bytes())["rules"]])
