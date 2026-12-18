"""Routing geometry audit. Coordinates in mm (+Y up), widths in mil, signed CCW arcs.

This does not replace native DRC, plane or connectivity checks. Profiles describe
a fixed-width experiment. New neck-downs require a separate reviewed design.
"""
from collections import Counter, defaultdict
from math import atan2, degrees, dist, isfinite, radians, sin

MM = 0.0254


def tangent(a, b, sweep):
    """Outgoing endpoint tangents and centerline length, including curved tracks."""
    theta = radians(sweep)
    if not all(map(isfinite, (*a, *b, theta))) or abs(sweep) >= 360 or a == b:
        raise ValueError("Invalid segment")
    heading = degrees(atan2(b[1] - a[1], b[0] - a[0]))
    length = dist(a, b)
    if theta:
        length *= theta / (2 * sin(theta / 2))
    return heading - sweep / 2, heading + sweep / 2 + 180, length


def turn(a, b):
    return abs((a - b) % 360 - 180)


def audit(tracks, vias, profile, on_pad=lambda net, layer, p: False):
    """Compare actual tangent directions, ignore T nodes and report pad/via joints separately."""
    if not tracks:
        raise ValueError("No routed copper")
    graph, lengths, widths = defaultdict(list), Counter(), defaultdict(set)
    bad, features, counts = [], [], Counter()
    via_nodes = {(v["net"], tuple(v["at"])) for v in vias}
    via_nets = Counter(v["net"] for v in vias)
    minimum = profile["short_mm"]
    limit = profile["max_turn_deg"]
    if not 0 < limit < 90 or not isfinite(minimum) or minimum <= 0:
        raise ValueError("Invalid turn or fragment rule")
    edges = []
    for i, t in enumerate(tracks):
        n, layer = t["net"], t["layer"]
        a, b = tuple(t["a"]), tuple(t["b"])
        arc = t.get("angle", 0)
        u, v, length = tangent(a, b, arc)
        w = t["width"]
        if not n or not isfinite(w) or w <= 0:
            raise ValueError("Invalid net or width")
        widths[n].add(w)
        lengths[n] += length
        graph[n, layer, a].append((u, w, i))
        graph[n, layer, b].append((v, w, i))
        edges.append((n, layer, a, b, length, arc))
        if not arc and abs((u + 22.5) % 45 - 22.5) > .05:
            bad.append(dict(kind="off_grid_angle", net=n, layer=layer, at=a))
        if arc:
            counts["arcs"] += 1
    for n, values in sorted(widths.items()):
        expected = profile["widths_mil"].get(n, profile["default_width_mil"])
        if values != {expected}:
            bad.append(dict(kind="width", net=n, actual=sorted(values), target=expected))
    turns = {}
    for (n, layer, p), joints in graph.items():
        if len(joints) != 2:
            continue
        (u, w, i), (v, z, j) = joints
        angle = turn(u, v)
        kind = "via" if (n, p) in via_nodes else "pad" if on_pad(n, layer, p) else "trace"
        info = dict(net=n, layer=layer, at=p, angle_deg=round(angle, 3), widths=[w, z])
        if kind != "trace":
            if angle > limit + .05 or w != z:
                features.append(dict(kind=kind, **info))
            continue
        if angle > .05:
            turns[n, layer, p] = angle
            counts["bends"] += 1
        if angle > limit + .05:
            key = "right" if abs(angle - 90) <= .05 else "acute" if angle > 90 else "over_turn"
            counts[key] += 1
            bad.append(dict(kind=key, **info))
        if w != z:
            counts["width_steps"] += 1
            bad.append(dict(kind="width_step", **info))
    for n, layer, a, b, length, arc in edges:
        if not arc and length < minimum - 1e-5:
            counts["short"] += 1
            if (n, layer, a) in turns and (n, layer, b) in turns:
                counts["short_between_bends"] += 1
                features.append(dict(kind="short_between_bends", net=n, layer=layer, a=a, b=b))
    groups = []
    for rule in profile["match_groups"]:
        nets, tol = rule["nets"], rule["max_skew_mil"]
        if (not rule["source"].strip() or len(set(nets)) != len(nets) or len(nets) < 2
                or not isfinite(tol) or tol < 0):
            raise ValueError("Invalid matching requirement")
        # This profile measures simple, single-layer two-terminal paths only.
        for n in nets:
            keys = [key for key in graph if key[0] == n]
            ends = [key for key in keys if len(graph[key]) == 1]
            if len(ends) != 2 or any(len(graph[k]) > 2 for k in keys) or via_nets[n]:
                raise ValueError(f"Unsupported match topology or missing path: {n}")
            seen, stack = set(), ends[:1]
            while stack:
                key = stack.pop()
                if key in seen:
                    continue
                seen.add(key)
                for _, _, idx in graph[key]:
                    _, layer, a, b, *_ = edges[idx]
                    stack.append((n, layer, b if key[2] == a else a))
            if len(seen) != len(keys):
                raise ValueError(f"Disconnected match path: {n}")
        mm = [lengths[n] for n in nets]
        skew = (max(mm) - min(mm)) / MM
        groups.append(dict(rule, lengths_mm=mm, skew_mil=round(skew, 6), within_limit=skew <= tol + 1e-8))
        if skew > tol + 1e-8:
            bad.append(dict(kind="skew", nets=nets, excess_mil=skew - tol))
    stats = {key: counts[key] for key in ("right", "acute", "over_turn", "width_steps",
             "bends", "short", "short_between_bends", "arcs")}
    stats.update(segments=len(tracks), vias=len(vias), total_mm=round(sum(lengths.values()), 4),
                 variable_nets=sum(len(w) > 1 for w in widths.values()))
    # Hard rules precede readability. Total length is only a final tie-breaker.
    rank = [stats[k] for k in ("short_between_bends", "bends", "short", "vias", "total_mm")]
    return dict(geometry="BLOCK" if bad else "PASS", counts=stats, rank=None if bad else rank,
                match_groups=groups, issues=bad, review=features,
                timing_review=profile.get("timing_review", []))

