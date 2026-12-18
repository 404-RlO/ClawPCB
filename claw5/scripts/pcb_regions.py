"""Global anchor search and local pad assignments for Claw5 placement models."""

import argparse
import json
import math
from collections import defaultdict
from pathlib import Path

import numpy as np
from scipy.optimize import linear_sum_assignment

if __package__:
    from . import pcb_autoplace as ap
    from . import pcb_floorplan as fp
else:
    import pcb_autoplace as ap
    import pcb_floorplan as fp

require = ap.require
MIL = 1 / 0.0254


def lands(m, ref, pose, net):
    points = [(x, y) for n, x, y in ap.padxy(m["parts"][ref], pose) if n == net]
    require(points, "missing terminal " + ref + "/" + net)
    return points


def owners(m, config):
    require(
        set(config)
        <= {
            "format",
            "units",
            "domains",
            "members",
            "interfaces",
            "banks",
            "critical",
            "secondary",
            "extra_links",
            "alignment",
            "beam",
            "orientations",
            "usb_centres",
        },
        "unknown region field",
    )
    require(
        config["format"] == "claw5.regions/v1" and config["units"] == "mm",
        "region format",
    )
    roots = set(config["domains"]) | m["fixed"].keys()
    require(
        roots <= m["parts"].keys() and m["fixed"].keys().isdisjoint(config["domains"]),
        "anchor inventory",
    )
    owner = {}
    for root, refs in config["members"].items():
        require(root in roots, "missing anchor " + root)
        for r in refs:
            require(
                r in m["parts"] and r not in owner and r not in roots,
                "invalid member " + r,
            )
            owner[r] = root
    require(set(owner) | roots == set(m["parts"]), "unassigned region member")
    require(
        owner
        and config["domains"]
        and set(config.get("orientations", {})) <= config["domains"].keys(),
        "invalid region inventory",
    )
    require(
        all(row[0] in m["fixed"] for row in config["banks"]),
        "supply bank requires a fixed anchor",
    )
    require(
        math.isfinite(config["alignment"]) and config["alignment"] >= 0,
        "alignment preference",
    )
    require(
        set(config["critical"]).isdisjoint(config["secondary"]), "ambiguous priority"
    )
    require(
        set(config["critical"] + config["secondary"]) <= owner.keys(),
        "unknown local priority",
    )
    return owner


def links(m, config, contract):
    """Join real anchor pads. A series path can explicitly name two distinct nets."""
    anchors = set(config["domains"])
    roots = anchors | m["fixed"].keys()
    edges = list(config["interfaces"])
    for n, spec in sorted(contract["nets"].items()):
        if spec["kind"] in ("ground", "power") or ap.supply(n):
            continue
        placed = sorted({r for r, _ in spec["pins"] if r in roots})
        if len(placed) < 2 or len(placed) > 4 or anchors.isdisjoint(placed):
            continue
        for a in sorted(anchors.intersection(placed)):
            for b in placed:
                if a == b or (b in anchors and b < a):
                    continue
                edges.append([a, n, b, n, m.get("weights", {}).get(n, 1)])
    terminals = defaultdict(set)
    weights = []
    for a, u, b, v, w in edges:
        require({a, b} <= roots and a != b, "invalid interface")
        terminals[a].add(u)
        terminals[b].add(v)
        weights.append((a + "/" + u, b + "/" + v, w))
    return terminals, weights


def floorplan(m, cfg, contract, weighted=True):
    """Stage one. Beam search on legal chip locations, using mil only at the search boundary."""
    ap.validate(m)
    owners(m, cfg)
    terminals, weights = links(m, cfg, contract)
    if not weighted:
        weights = [(a, b, 1) for a, b, _ in weights]
    gap = m["gap"]
    obstacles = (
        [ap.rect(m["parts"][r], p) for r, p in m["fixed"].items()]
        + m.get("reserved", [])
        + m.get("keepouts", [])
    )
    # Leave space outside each supply pin for its own bypass component.
    for root, rail, _, refs in cfg["banks"]:
        body = ap.rect(m["parts"][root], m["fixed"][root])
        for x, y in lands(m, root, m["fixed"][root], rail):
            side = min(range(4), key=lambda k: abs(body[k] - (x, y)[k % 2]))
            slot = [x - 2.2, y - 2.2, x + 2.2, y + 2.2]
            slot[side] = body[side] + (-2.8 if side < 2 else 2.8)
            obstacles.append(slot)

    def item(r, pose, box):
        pins = {}
        for n in sorted(terminals[r]):
            points = lands(m, r, pose, n)
            pins[r + "/" + n] = [MIL * sum(col) / len(points) for col in zip(*points)]
        return {
            "parts": {r: [pose[0] * MIL, pose[1] * MIL, pose[2]]},
            "pins": pins,
            "boxes": [[v * MIL for v in box]],
        }

    # Fixed reference pads are represented by one singleton domain each.
    fixed = []
    names = []
    for r, p in sorted(m["fixed"].items()):
        if terminals[r]:
            fixed.append([item(r, p, ap.rect(m["parts"][r], p))])
            names.append(r)
    domains = []
    for r, areas in cfg["domains"].items():
        pool = []
        for l, b, t, u, step in areas:
            require(
                0 <= l <= t <= m["size"][0]
                and 0 <= b <= u <= m["size"][1]
                and step >= m["step"],
                "invalid anchor window",
            )
            gx, gy = np.meshgrid(
                np.arange(l, t + 1e-8, step), np.arange(b, u + 1e-8, step)
            )
            for angle in cfg.get("orientations", {}).get(r, m["angles"]):
                require(angle in m["angles"], "invalid orientation")
                x1, y1, x2, y2 = ap.local_box(m["parts"][r]["box"], angle)
                ok = (
                    (gx + x1 >= m["edge"])
                    & (gy + y1 >= m["edge"])
                    & (gx + x2 <= m["size"][0] - m["edge"])
                    & (gy + y2 <= m["size"][1] - m["edge"])
                )
                for a, c, d, e in obstacles:
                    ok &= (
                        (gx + x2 <= a - gap)
                        | (gy + y2 <= c - gap)
                        | (gx + x1 >= d + gap)
                        | (gy + y1 >= e + gap)
                    )
                for x, y in zip(gx[ok].tolist(), gy[ok].tolist()):
                    pose = (x, y, angle)
                    box = ap.rect(m["parts"][r], pose)
                    pool.append(item(r, pose, box))
        require(pool, "no legal anchor " + r)
        names.append(r)
        domains.append(pool)
    w, h = m["size"]
    # Body overhang of an existing connector is checked by the board adapter.
    result = fp.search(
        fixed + domains,
        weights,
        [-w * MIL, -h * MIL, 2 * w * MIL, 2 * h * MIL],
        width=cfg["beam"],
        spacing=gap * MIL,
    )
    picks = result["candidates"][0]
    poses = {
        r: [round(x / MIL, 6), round(y / MIL, 6), a]
        for r, (x, y, a) in picks["parts"].items()
        if r in cfg["domains"]
    }
    return poses, {
        "stages": dict(zip(names, result["stages"])),
        "links": weights,
        "weighted": weighted,
        "cost": picks["cost"],
        "projected_crossings": picks["crossing_count"],
        "anchors": poses,
    }


def assignments(m, cfg):
    out = {}
    for root, rail, gnd, refs in cfg["banks"]:
        pins = lands(m, root, m["fixed"][root], rail)
        returns = lands(m, root, m["fixed"][root], gnd)
        require(
            len(pins) == len(refs) == len(set(refs))
            and set(refs) <= set(cfg["members"][root])
            and out.keys().isdisjoint(refs),
            "decoupling inventory",
        )
        for r, p in zip(refs, pins):
            for net in (rail, gnd):
                require(len(lands(m, r, (0, 0, 0), net)) == 1, "ambiguous capacitor")
            out[r] = {rail: [p], gnd: [min(returns, key=lambda q: math.dist(p, q))]}
    return out


class Local:
    """Stage two. Resolve local connections at their physical pad centres."""

    def __init__(self, m, cfg, weighted=True):
        self.m = m
        self.alignment = cfg["alignment"] if weighted else 1
        self.level = {r: 2 for r in cfg["secondary"]}
        self.level.update(dict.fromkeys(cfg["critical"], 3))
        self.banks = assignments(m, cfg)
        self.level.update(dict.fromkeys(self.banks, 4))
        self.targets = {}
        self.centres = {}
        self.bridges = {}
        by_net = defaultdict(list)
        for ref, pose in m["fixed"].items():
            for n, x, y in ap.padxy(m["parts"][ref], pose):
                if not ap.supply(n):
                    by_net[n].append((ref, x, y))
        self.extra = defaultdict(list)
        for r, n, other, net in cfg["extra_links"]:
            for ref, name in [(r, n), (other, net)]:
                lands(m, ref, (0, 0, 0), name)
            self.extra[r].append((n, other, net))
        self.weighted = weighted
        for root, refs in cfg["members"].items():
            pose = m["fixed"][root]
            nets = {
                n for n, _, _ in ap.padxy(m["parts"][root], pose) if not ap.ground(n)
            }
            for r in refs:
                self.centres[r] = pose[:2]
                common = nets & {n for n, _, _ in m["parts"][r]["pads"]}
                if any(not ap.supply(n) for n in common):
                    common = {n for n in common if not ap.supply(n)}
                self.targets[r] = {n: lands(m, root, pose, n) for n in sorted(common)}
                if m["parts"][r]["kind"] == "resistor":
                    endpoints = [
                        (ref, x, y)
                        for n, _, _ in m["parts"][r]["pads"]
                        for ref, x, y in by_net[n]
                    ]
                    if len({t[0] for t in endpoints}) >= 2:
                        self.bridges[r] = tuple(
                            sum(col) / len(col) for col in list(zip(*endpoints))[1:]
                        )
                        self.targets[r] = {}
        self.targets.update(self.banks)

    def priority(self, items):
        return max(self.level.get(r, 1) for r in items)

    def penalty(self, r, v, x, y, loc):
        cx, cy = self.centres[r]
        if r in self.bridges:
            cx, cy = self.bridges[r]
        level = self.level.get(r, 1)
        d = np.hypot(x + v[0] - cx, y + v[1] - cy)
        score = 0.32 * d + 0.09 * np.maximum(0, d - 8) ** 2
        for n, dx, dy in ap.padxy(self.m["parts"][r], v):
            for name, other, net in self.extra.get(r, []):
                if n == name and other in loc:
                    points = lands(self.m, other, loc[other], net)
                    score += 1.8 * np.minimum.reduce(
                        [np.hypot(x + dx - a, y + dy - b) for a, b in points]
                    )
            pts = self.targets[r].get(n, [])
            if pts:
                distance = np.minimum.reduce(
                    [np.hypot(x + dx - a, y + dy - b) for a, b in pts]
                )
                weight = (
                    (3 if ap.ground(n) else 6 if r in self.banks else 0.78 * level)
                    if self.weighted
                    else 1
                )
                score += weight * distance
        return score


def measure(m, poses, cfg):
    """One-to-one matching is independent of search order and reference designator."""
    distances = {}
    for root, rail, gnd, refs in cfg["banks"]:
        pins = lands(m, root, poses[root], rail)
        grounds = lands(m, root, poses[root], gnd)
        require(len(refs) == len(pins) == len(set(refs)), "incomplete bank")
        matrix = np.array(
            [[math.dist(p, lands(m, r, poses[r], rail)[0]) for r in refs] for p in pins]
        )
        rows, cols = linear_sum_assignment(matrix)
        for i, j in zip(rows.tolist(), cols.tolist()):
            r = refs[j]
            g = min(grounds, key=lambda q: math.dist(q, pins[i]))
            distances[r] = {
                "terminal": pins[i],
                "power": round(matrix[i, j].item(), 4),
                "ground": round(math.dist(g, lands(m, r, poses[r], gnd)[0]), 4),
            }
    delta = {}
    for root, refs in cfg["members"].items():
        delta[root] = [round(math.dist(poses[r][:2], poses[root][:2]), 4) for r in refs]
    followers = [v for vs in delta.values() for v in vs]
    power = [v["power"] for v in distances.values()]
    return {
        **ap.metrics(m, poses),
        "banks": distances,
        "power_mean": round(sum(power) / len(power), 4) if power else None,
        "power_max": max(power, default=None),
        "members": len(followers),
        "group_mm": delta,
        "mean_radius": round(sum(followers) / len(followers), 4),
        "max_radius": max(followers),
    }


def polish(m, result, policy):
    """Recheck movable single R/C parts against global wire spans and their local owner."""
    loc = result["parts"]
    parts = m["parts"]
    gap = m["gap"]
    result["before_refinement"] = ap.metrics(m, loc)
    step = m["step"]
    radius = math.ceil(7 / step)
    offsets = np.arange(-radius, radius + 1) * step
    dx, dy = np.meshgrid(offsets, offsets)
    side = m["edge"]
    w, h = m["size"]
    for block in result["order"]:
        r = block[0]
        f = parts[r]
        if (
            len(block) > 1
            or r in policy.banks
            or f["kind"] not in ("resistor", "capacitor")
        ):
            continue
        terminals = [n for n, _, _ in f["pads"] if n and not ap.ground(n)]
        if not terminals or len(set(terminals)) != len(terminals):
            continue
        boxes = m.get("reserved", []) + m.get("keepouts", [])
        same = []
        peers = []
        nets = defaultdict(list)
        for ref, p in sorted(loc.items()):
            if ref == r:
                continue
            boxes.append(ap.rect(parts[ref], p))
            if (
                parts[ref]["kind"] == f["kind"]
                and parts[ref]["footprint"] == f["footprint"]
            ):
                same.append(p)
                peers.append(ref)
            for n, u, v in ap.padxy(parts[ref], p):
                if n in terminals:
                    nets[n].append((u, v))
        x0, y0, _ = loc[r]
        neighbors = []
        if result["style"] and len(same) >= 3:
            for ref, p in zip(peers, same):
                q = min(
                    (o for o in peers if o != ref),
                    key=lambda o: math.dist(loc[o][:2], p[:2]),
                )
                nx, ny, na = loc[q]
                a, b, theta = p
                baseline = 4 * (min(abs(nx - a), abs(ny - b)) <= 0.100001) + 3 * (
                    (na - theta) % 180 == 0
                )
                neighbors.append(
                    (a, b, theta, (nx - a) ** 2 + (ny - b) ** 2, r < q, baseline)
                )
        xx = x0 + dx.ravel()
        yy = y0 + dy.ravel()
        best = None
        for angle in m["angles"]:
            l, b, t, u = ap.local_box(f["box"], angle)
            ok = (
                (xx + l >= side)
                & (yy + b >= side)
                & (xx + t <= w - side)
                & (yy + u <= h - side)
            )
            for x1, y1, x2, y2 in boxes:
                ok &= (
                    (xx + t <= x1 - gap + 1e-7)
                    | (yy + u <= y1 - gap + 1e-7)
                    | (xx + l >= x2 + gap - 1e-7)
                    | (yy + b >= y2 + gap - 1e-7)
                )
            if not ok.any():
                continue
            x, y = xx[ok], yy[ok]
            local = policy.penalty(r, (0, 0, angle), x, y, loc)
            score = local * 0.8 + 0.035 * np.hypot(x - x0, y - y0)
            for n, px, py in ap.padxy(f, (0, 0, angle)):
                if not nets[n]:
                    continue
                weight = m.get("weights", {}).get(n, 0.45 if ap.supply(n) else 1)
                for coords, points in zip((x + px, y + py), zip(*nets[n])):
                    score += weight * (
                        np.maximum(0, coords - max(points))
                        + np.maximum(0, min(points) - coords)
                    )
            if result["style"] and len(same) >= 3:
                sx, sy, sa = np.asarray(same).T
                ix, iy = abs(x[:, None] - sx), abs(y[:, None] - sy)
                nearest = np.argmin(ix**2 + iy**2, axis=1)
                coaxis = (
                    np.minimum(abs(x - sx[nearest]), abs(y - sy[nearest])) <= 0.100001
                )
                parallel = (angle - sa[nearest]) % 180 == 0
                score -= 4 * coaxis + 3 * parallel
                # Moving one part can also break the ordering of the row it leaves.
                for a, b, theta, d2, earlier, baseline in neighbors:
                    ds = (x - a) ** 2 + (y - b) ** 2
                    update = ds <= d2 if earlier else ds < d2
                    if update.any():
                        new = 4 * (
                            np.minimum(abs(x - a), abs(y - b)) <= 0.100001
                        ) + 3 * ((theta - angle) % 180 == 0)
                        score += update * (baseline - new)
            k = int(score.argmin())
            if best is None or score[k] < best[0]:
                best = (float(score[k]), (float(x[k]), float(y[k]), angle))
        require(best is not None, "lost legal location")
        loc[r] = best[1]
    ap.audit(m, loc)


def cost(result, style):
    v = result["metrics"]
    return round(
        ap.cost(v, style)
        + 5 * v["mean_radius"]
        + 10 * v["power_max"]
        - (1.5 * v["aligned"] + v["parallel"] if style else 0),
        4,
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("geometry", type=Path)
    cli.add_argument("placement", type=Path)
    cli.add_argument("regions", type=Path)
    args = cli.parse_args()
    report = json.loads(args.placement.read_bytes())
    print(
        json.dumps(
            measure(
                json.loads(args.geometry.read_bytes()),
                report["candidates"][report["selected"]]["parts"],
                json.loads(args.regions.read_bytes()),
            ),
            indent=2,
        )
    )
