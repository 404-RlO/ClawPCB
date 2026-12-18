"""Claw5 deterministic top-side placement from local footprint geometry (mm, Y up)."""

import argparse
import json
import math
import re
from collections import defaultdict
from pathlib import Path

import numpy as np

SCHEMA = "claw5.placement/v1"


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def ground(n):
    return bool(re.fullmatch(r"(?:[ADP]?GND\d*|0|VSS)", n.upper()))


def supply(n):
    return ground(n) or bool(
        re.fullmatch(
            r"(?:V(?:CC|DD|IN|OUT|BUS|SYS)\d*|DC|LOAD|[-+]?\d+V\d*)", n.upper()
        )
    )


def rotate(x, y, a):
    require(a in (0, 90, 180, 270), "non-orthogonal rotation")
    return ((x, y), (-y, x), (-x, -y), (y, -x))[int(a) // 90]


def local_box(bounds, a):
    l, b, r, t = bounds
    x, y = rotate(l, b, a)
    u, v = rotate(r, t, a)
    return min(x, u), min(y, v), max(x, u), max(y, v)


def rect(f, pose):
    x, y, a = pose
    l, b, r, t = local_box(f["box"], a)
    return x + l, y + b, x + r, y + t


def touches(a, b, gap):
    return all(
        a[k] < b[k + 2] + gap - 1e-7 and b[k] < a[k + 2] + gap - 1e-7 for k in [0, 1]
    )


def padxy(f, pose):
    x, y, a = pose
    for n, u, v in f["pads"]:
        if n:
            dx, dy = rotate(u, v, a)
            yield n, x + dx, y + dy


def validate(model):
    require(
        model["format"] == SCHEMA and model["units"] == "mm", "profile version / units"
    )
    require(
        set(model)
        <= {
            "format",
            "units",
            "size",
            "parts",
            "fixed",
            "gap",
            "edge",
            "step",
            "angles",
            "keepouts",
            "patterns",
            "weights",
            "reserved",
        },
        "unknown profile field",
    )
    w, h = model["size"]
    require(
        all(
            type(t) in (float, int) and math.isfinite(t) and t > 0
            for t in [w, h, model["step"], model["gap"], model["edge"]]
        ),
        "dimensions",
    )
    require(
        (1 + w / model["step"]) * (1 + h / model["step"]) <= 300000, "grid capacity"
    )
    require(
        model["angles"] and all(a in [0, 90, 180, 270] for a in model["angles"]),
        "angles",
    )
    require(model["parts"], "empty board")
    for ref, f in model["parts"].items():
        require(
            set(f) == {"kind", "footprint", "box", "pads"}
            and ref
            and f["kind"]
            and f["footprint"],
            "part fields",
        )
        l, b, r, t = f["box"]
        require(
            all(math.isfinite(v) for v in (l, b, r, t)) and l < r and b < t,
            "envelope " + ref,
        )
        for n, x, y in f["pads"]:
            require(
                isinstance(n, str)
                and l - 1e-5 <= x <= r + 1e-5
                and b - 1e-5 <= y <= t + 1e-5,
                "pad " + ref,
            )
    for box in model.get("keepouts", []) + model.get("reserved", []):
        l, b, r, t = box
        require(0 <= l < r <= w and 0 <= b < t <= h, "keepout")
    require(set(model["fixed"]) <= model["parts"].keys(), "unknown lock")
    nets = {n for f in model["parts"].values() for n, _, _ in f["pads"] if n}
    for k, v in model.get("weights", {}).items():
        require(
            k in nets and not ground(k) and math.isfinite(v) and v > 0, "net weight"
        )


def topology(parts):
    """Ignore shared returns. Identify two-pin partners, repeat families and clock branches."""
    nets = defaultdict(set)
    byref = defaultdict(set)
    for r, f in parts.items():
        for n, _, _ in f["pads"]:
            if n:
                nets[n].add(r)
                byref[r].add(n)
    edges = defaultdict(list)
    for n, rs in sorted(nets.items()):
        if supply(n) or not 2 <= len(rs) <= 5:
            continue
        for r in rs:
            for other in sorted(rs - {r}):
                edges[r].append((n, other))

    def role(r):
        return parts[r]["kind"]

    pairs = []
    seen = set()
    for n, rs in sorted(nets.items()):
        if len(rs) != 2 or supply(n):
            continue
        a, b = sorted(rs, key=lambda ref: (role(ref) not in ("key", "led"), ref))
        if (
            role(a) in ("led", "key")
            and role(b) in ("resistor", "diode")
            and seen.isdisjoint(rs)
        ):
            pairs.append([a, b])
            seen.update(rs)
    families = defaultdict(list)
    clocks = []
    for r, f in sorted(parts.items()):
        if role(r) in ("ic", "connector", "relay", "key", "led"):
            signature = tuple(sorted(role(s) for _, s in edges[r]))
            families[role(r), f["footprint"].lower(), signature].append(r)
        if role(r) != "crystal":
            continue
        branches = []
        for n in sorted(byref[r]):
            if supply(n):
                continue
            near = nets[n] - {r}
            caps = sorted(
                s for s in near if role(s) == "capacitor" and any(map(ground, byref[s]))
            )
            chips = sorted(s for s in near if role(s) == "ic")
            series = []
            for resistor in sorted(s for s in near if role(s) == "resistor"):
                for end in sorted(byref[resistor] - byref[r]):
                    if supply(end):
                        continue
                    for u in sorted(nets[end]):
                        if role(u) == "ic":
                            series.append([resistor, end, u])
            branches.append({"net": n, "loads": caps, "ics": chips, "series": series})
        clocks.append({"ref": r, "branches": branches})
    return {
        "pairs": pairs,
        "repeat_families": [g for g in families.values() if len(g) > 1],
        "clocks": clocks,
    }


def audit(m, poses, *, fixed_boxes=None):
    p = m["parts"]
    require(set(poses) == set(p), "placement inventory")
    require(all(list(poses[r]) == list(x) for r, x in m["fixed"].items()), "moved lock")
    boxes = []
    for ref, v in poses.items():
        x, y, a = v
        require(
            all(math.isfinite(q) for q in v) and a in m["angles"], "invalid pose " + ref
        )
        require(
            0 <= x <= m["size"][0] and 0 <= y <= m["size"][1],
            "anchor outside board " + ref,
        )
        bb = rect(p[ref], v)
        margin = m["edge"]
        if ref not in m["fixed"]:
            require(
                all(
                    bb[k] >= margin - 1e-6 and bb[k + 2] <= m["size"][k] - margin + 1e-6
                    for k in [0, 1]
                ),
                "edge " + ref,
            )
            for box in m.get("reserved", []):
                require(not touches(bb, box, m["gap"]), "reserved area " + ref)
        # Use the actual union of immutable envelopes for a fixed cluster.
        shapes = fixed_boxes[ref] if fixed_boxes and ref in m["fixed"] else [bb]
        for shape in shapes:
            for r, box in boxes:
                require(not touches(shape, box, m["gap"]), "overlap " + ref + "/" + r)
            for box in m.get("keepouts", []):
                require(not touches(shape, box, m["gap"]), "keepout " + ref)
        boxes.extend((ref, shape) for shape in shapes)


def metrics(m, poses):
    nets = defaultdict(list)
    byclass = defaultdict(list)
    for r, v in sorted(poses.items()):
        f = m["parts"][r]
        for n, x, y in padxy(f, v):
            if not ground(n):
                nets[n].append((x, y))
        if f["kind"] in ("resistor", "capacitor"):
            byclass[f["kind"], f["footprint"]].append(v)
    # Half-perimeter wirelength is an estimate, not copper length.
    lengths = {
        n: sum(max(col) - min(col) for col in zip(*pts))
        for n, pts in nets.items()
        if len(pts) > 1
    }
    offsets = []
    parallel = []
    for group in byclass.values():
        if len(group) < 4:
            continue
        for f in group:
            g = min((g for g in group if g != f), key=lambda g: math.dist(g[:2], f[:2]))
            offsets.append(min(abs(f[k] - g[k]) for k in (0, 1)))
            parallel.append((f[2] - g[2]) % 180 == 0)
    weights = m.get("weights", {})
    return {
        "hpwl_mm": round(sum(lengths.values()), 4),
        "weighted_mm": round(
            sum(
                v * weights.get(n, 0.18 if supply(n) else 1) for n, v in lengths.items()
            ),
            4,
        ),
        "sampled": len(offsets),
        "aligned": sum(d <= 0.100001 for d in offsets),
        "parallel": sum(parallel),
    }


def units(m, info):
    """Compile rigid relative patterns. A repeated motif can be translated as one block."""
    occupied = set(m["fixed"])
    parts = m["parts"]
    groups = []
    for pattern in m.get("patterns", []):
        require(
            set(pattern) == {"id", "members", "angles"}
            and pattern["members"]
            and pattern["angles"],
            "pattern fields",
        )
        items = pattern["members"]
        require(
            occupied.isdisjoint(items) and items.keys() <= parts.keys(),
            "unknown, repeated or locked pattern member",
        )
        require(all(a in m["angles"] for a in pattern["angles"]), "pattern orientation")
        for x, y, a in items.values():
            require(
                a in m["angles"] and math.isfinite(x) and math.isfinite(y),
                "relative pose",
            )
        occupied.update(items)
        groups.append((items, pattern["angles"]))
    # Make LED/resistor pairs indivisible. Align their centres on the shorter axis.
    for a, b in info["pairs"]:
        if a in occupied or b in occupied or parts[a]["kind"] != "led":
            continue
        d = parts[a]["box"][3] - parts[b]["box"][1] + m["gap"] + 0.2
        groups.append(({a: (0, 0, 0), b: (0, d, 0)}, m["angles"]))
        occupied.update([a, b])
    groups.extend(
        ({r: (0, 0, 0)}, m["angles"]) for r in sorted(parts.keys() - occupied)
    )
    return groups


def transform(items, a):
    return {
        r: (*rotate(u, v, a), (theta + a) % 360) for r, (u, v, theta) in items.items()
    }


def solve(m, seed=1, style=True, *, policy=None):
    validate(m)
    parts = m["parts"]
    info = topology(parts)
    blocks = units(m, info)
    gap = m["gap"]
    w, h = m["size"]
    step = m["step"]
    margin = m["edge"]
    loc = {r: tuple(v) for r, v in m["fixed"].items()}
    fixed_boxes = getattr(policy, "fixed_boxes", None)
    audit(dict(m, parts={r: parts[r] for r in loc}), loc, fixed_boxes=fixed_boxes)
    rng = np.random.default_rng(seed)
    size = {
        r: (f["box"][2] - f["box"][0]) * (f["box"][3] - f["box"][1])
        for r, f in parts.items()
    }
    nets = defaultdict(set)
    for r in sorted(parts):
        for n, _, _ in parts[r]["pads"]:
            if n and not ground(n):
                nets[n].add(r)
    weights = m.get("weights", {})
    clocknets = {b["net"] for c in info["clocks"] for b in c["branches"]}

    def weight(n):
        return weights.get(n, 3 if n in clocknets else 0.22 if supply(n) else 1)

    def priority(block):
        items, _ = block
        active = {
            n for r in items for n, _, _ in parts[r]["pads"] if n and not ground(n)
        }
        hit = sum(weight(n) for n in sorted(active) if nets[n] & loc.keys())
        area = sum(size[r] for r in items)
        large = area > 0.021 * w * h
        anchor = any(parts[r]["kind"] in ("antenna", "connector") for r in items)
        return (
            policy.priority(items) if policy else 0,
            large,
            math.sqrt(area)
            + hit * 1.5
            + len(active) * 0.35
            + anchor * 2
            + noise[min(items)],
        )

    noise = {r: rng.uniform(-0.55, 0.55) for r in sorted(parts)}
    ordered = []

    def choose(block, refine):
        items, angles = block
        placed = sorted(loc.keys() - items.keys())
        obstacles = (
            [box for r in placed for box in (
                fixed_boxes[r] if fixed_boxes and r in m["fixed"] else [rect(parts[r],loc[r])]
            )]
            + m.get("keepouts", [])
            + m.get("reserved", [])
        )
        targets = defaultdict(list)
        for r in placed:
            for n, x, y in padxy(parts[r], loc[r]):
                if not ground(n):
                    targets[n].append((x, y))
        best = None
        for a in angles:
            poses = transform(items, a)
            if any(v[2] not in m["angles"] for v in poses.values()):
                continue
            boxes = [rect(parts[r], v) for r, v in poses.items()]
            require(
                not any(
                    touches(x, y, gap) for j, x in enumerate(boxes) for y in boxes[:j]
                ),
                "overlap in pattern",
            )
            l, b, rr, t = [
                op(x[j] for x in boxes) for j, op in enumerate([min, min, max, max])
            ]
            xs = (
                np.arange(
                    math.ceil((margin - l) / step),
                    math.floor((w - margin - rr) / step) + 1,
                )
                * step
            )
            ys = (
                np.arange(
                    math.ceil((margin - b) / step),
                    math.floor((h - margin - t) / step) + 1,
                )
                * step
            )
            if not len(xs) or not len(ys):
                continue
            allowed = np.ones((len(ys), len(xs)), dtype=bool)
            for x1, y1, x2, y2 in boxes:
                for left, bot, right, top in obstacles:
                    i, j = np.searchsorted(
                        xs, [left - gap - x2 + 1e-7, right + gap - x1 - 1e-7]
                    )
                    k, q = np.searchsorted(
                        ys, [bot - gap - y2 + 1e-7, top + gap - y1 - 1e-7]
                    )
                    allowed[k:q, i:j] = False
            yy, xx = np.nonzero(allowed)
            if not xx.size:
                continue
            x = xs[xx]
            y = ys[yy]
            score = 0.025 * (np.abs(x + (l + rr - w) / 2) + np.abs(y + (b + t - h) / 2))
            for r, v in poses.items():
                f = parts[r]
                if policy:
                    score += policy.penalty(r, v, x, y, loc)
                linked = False
                for n, dx, dy in padxy(f, v):
                    if not targets[n]:
                        continue
                    linked = True
                    # For repeated power pins only the nearest matching pad attracts this terminal.
                    distance = np.minimum.reduce(
                        [np.hypot(x + dx - u, y + dy - vv) for u, vv in targets[n]]
                    )
                    score += weight(n) * distance
                if f["kind"] in ("connector", "antenna"):
                    edge = np.minimum.reduce([x + l, w - x - rr, y + b, h - y - t])
                    score += edge * (6 if f["kind"] == "antenna" else 1.4)
                if not linked and f["kind"] == "ic":
                    score += 0.4 * (np.abs(x - w / 2) + np.abs(y - h / 2))
                if not style:
                    continue
                same = [
                    loc[o]
                    for o in placed
                    if parts[o]["kind"] == f["kind"]
                    and parts[o]["footprint"] == f["footprint"]
                ]
                if same:
                    # Reward nearby common axes only. No global penalty for exceptions.
                    near = np.zeros(len(x))
                    for u, vv, aa in same:
                        dx = np.abs(x + v[0] - u)
                        dy = np.abs(y + v[1] - vv)
                        align = np.minimum(dx, dy) < 0.100001
                        strength = 1.15 * align + 0.28 * ((aa - v[2]) % 180 == 0)
                        if policy:
                            strength = policy.alignment * (
                                align + 0.6 * ((aa - v[2]) % 180 == 0)
                            )
                        near = np.maximum(
                            near, strength * np.maximum(0, 1 - (dx + dy) / 14)
                        )
                    score -= near
            if not refine:
                score += rng.uniform(0, 0.16, len(x))
            k = int(score.argmin())
            if not np.isfinite(score[k]):
                continue
            if best is None or score[k] < best[0]:
                best = (
                    float(score[k]),
                    {
                        r: (
                            round(float(x[k] + u), 6),
                            round(float(y[k] + vv), 6),
                            theta,
                        )
                        for r, (u, vv, theta) in poses.items()
                    },
                )
        if best is None:
            raise ValueError("no legal position for " + str(sorted(items)))
        loc.update(best[1])

    while blocks:
        block = max(blocks, key=priority)
        choose(block, False)
        ordered.append(block)
        blocks.remove(block)
    for block in reversed(ordered):
        choose(block, True)
    audit(m, loc, fixed_boxes=fixed_boxes)
    stats = metrics(m, loc)
    return {
        "parts": loc,
        "groups": info,
        "metrics": stats,
        "order": [sorted(t) for t, _ in ordered],
        "seed": seed,
        "style": style,
    }


def cost(metrics, style):
    return metrics["weighted_mm"] - (
        0.55 * metrics["aligned"] + 0.1 * metrics["parallel"] if style else 0
    )


def candidates(m, seeds, style=True):
    results = []
    failures = []
    for seed in seeds:
        try:
            results.append(solve(m, seed, style))
        except ValueError as e:
            failures.append({"seed": seed, "error": str(e)})
    require(results, "no feasible candidate " + str(failures))

    results.sort(key=lambda r: cost(r["metrics"], style))
    return {
        "format": SCHEMA,
        "units": "mm",
        "status": "PLACED",
        "selected": results[0],
        "candidates": results,
        "failed": failures,
        "production_approved": False,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--seeds", nargs="+", type=int, default=[1, 2, 3])
    parser.add_argument("--no-style", action="store_true")
    args = parser.parse_args()
    result = candidates(
        json.loads(args.model.read_bytes()), args.seeds, not args.no_style
    )
    with args.out.open("x", encoding="utf8") as f:
        json.dump(result, f, indent=2, allow_nan=False)
