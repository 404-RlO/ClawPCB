"""Blind KiCad placement with shared module priorities and actual board contours."""

import re
import subprocess
import sys
from pathlib import Path

import numpy as np
import shapely as sh

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts"))
import pcb_autoplace as ap
from portable import route, shared, simplify


def worker(folder, action):
    """Keep the native Python environment independent of the solver's packages."""
    with (folder / "native-placement.log").open("xb") as log:
        subprocess.run(
            [
                route.bench.KPY,
                "-B",
                "-W",
                "ignore",
                "-c",
                (
                    "from place_native import worker; from pathlib import Path; import sys; "
                    "worker(Path(sys.argv[1]),sys.argv[2])"
                ),
                folder.resolve(),
                action,
            ],
            cwd=Path(__file__).parent,
            stdout=log,
            stderr=log,
            timeout=100,
            check=True,
        )
    return route.read(folder / "footprints.json")


def classify(ref, part):
    """Default to fixed for unknown packages and user-facing components."""
    label = part["footprint"].split(":")[-1].upper()
    if re.search(
        "ANTENNA|RADIO|SENSOR|LDR|LED|SWITCH|MICROPHONE|TRIMMER|POTENTIO", label
    ):
        return "fixed"
    if re.match(r"^(SOIC|TSSOP|QFN|QFP|LQFP|DIP|SOT|TO-|DFN|MSOP)", label):
        return "ic"
    if re.match(r"^(R|C)(?:_|[0-9])", label) and ref.upper().startswith(("R", "C")):
        return "capacitor" if label[0] == "C" else "resistor"
    return "fixed"


def build(native, outline, contract, step, weighted, *, describe=False):
    boundary = simplify._polygons(outline)
    x0, top, right, y0 = boundary.bounds
    size = [right - x0, y0 - top]
    fixed = {}
    parts = {}
    for ref, spec in sorted(native["parts"].items()):
        kind = classify(ref, spec)
        if ref in native["fixed"] or kind == "fixed":
            x, y, a = native["poses"][ref]
            fixed[ref] = [round(x / 1e6 - x0, 6), round(y0 - y / 1e6, 6), a]
        parts[ref] = {k: spec[k] for k in ("footprint", "box", "pads")}
        parts[ref]["kind"] = kind
    if not describe and not fixed.keys() < parts.keys():
        raise ValueError("No movable components")
    weights = {}
    if weighted:
        for n, row in contract["nets"].items():
            if n and not ap.ground(n):
                weights[n] = {
                    "ground": 0.05,
                    "power": 0.42,
                    "differential": 3.5,
                    "clock": 3.5,
                    "analog": 2.5,
                }.get(row["kind"], row["priority"] / 45)
    model = {
        "format": ap.SCHEMA,
        "units": "mm",
        "size": size,
        "parts": parts,
        "fixed": fixed,
        "angles": [0, 90, 180, 270],
        "gap": 0.12,
        "edge": 0.35,
        "step": step,
        "weights": weights,
    }
    return model, [x0, y0], boundary


def prepare_space(model, origin, boundary, rear=()):
    """Compute necessary area and normalize only the coordinates of fixed abstractions."""
    from shapely.affinity import affine_transform

    origin_x, origin_y = origin
    free = affine_transform(
        boundary.buffer(-model["edge"]), [1, 0, 0, -1, -origin_x, origin_y]
    )
    required = 0
    boxes = {}
    for ref, part in model["parts"].items():
        if ref not in model["fixed"]:
            required += sh.box(*part["box"]).area
            continue
        x, y, a = pose = model["fixed"][ref]
        bb = ap.rect(part, pose)
        if ref not in rear:
            boxes[ref] = bb
        gap = model["gap"]
        if ref not in rear:
            free = free.difference(
                sh.box(bb[0] - gap, bb[1] - gap, bb[2] + gap, bb[3] + gap)
            )
        w, h = model["size"]
        if not (0 <= x <= w and 0 <= y <= h):
            # A connector's origin may be off board. Translate the math frame,
            # never the absolute pad geometry, physical envelope or native lock.
            if not boundary.intersects(
                sh.box(
                    origin_x + bb[0],
                    origin_y - bb[3],
                    origin_x + bb[2],
                    origin_y - bb[1],
                )
            ):
                raise ValueError("Entire mechanical envelope off board " + ref)
            u, v = min(w, max(0, x)), min(h, max(0, y))
            model["parts"][ref] = dict(
                part,
                box=[z - [u, v][i % 2] for i, z in enumerate(bb)],
                pads=[[n, px - u, py - v] for n, px, py in ap.padxy(part, pose)],
            )
            model["fixed"][ref] = [u, v, 0]
    if required > free.area + 1e-6:
        raise ValueError(
            f"Envelope area {required:.2f} exceeds available {free.area:.2f} mm2"
        )
    if free.area < 300:
        w, h = model["size"]
        model["step"] = next(
            s
            for s in (0.05, 0.1, 0.2, model["step"])
            if (w / s + 1) * (h / s + 1) <= 300000
        )
    return boxes, dict(
        needed_mm2=required,
        available_mm2=free.area,
        route_only=not required,
        rear_smd=sorted(rear),
    )


class RoutingCost:
    """Local projected routes at candidate poses. No detailed route, old pose or restart."""

    def __init__(self, model, locked, clusters, intent, forecast, lane):
        self.model = model
        self.locked = locked
        self.cluster = {
            r: leader for leader, members in clusters.items() for r in members
        }
        self.links = (intent or {}).get("links", {})
        self.forecast = forecast
        self.lane = lane
        self.stats = dict(
            evaluations=0,
            pair_terms=0,
            obstructed_terms=0,
            bank_terms=0,
            return_terms=0,
            used_nets=set(),
        )

    def penalty(self, ref, pose, x, y, loc):
        parts = self.model["parts"]
        here = list(ap.padxy(parts[ref], pose))
        other = {}
        # Expand combined mechanical boxes for scoring, keeping individual pad identities.
        for r in sorted((loc.keys() | self.locked.keys()) - {ref}):
            if r in self.cluster:
                continue
            for n, u, v in ap.padxy(parts[r], loc[r]):
                if n:
                    other.setdefault(n, {}).setdefault(r, []).append((u, v))
        for r in sorted(self.cluster.keys()):
            for n, u, v in self.locked[r]:
                if n:
                    other.setdefault(n, {}).setdefault(r, []).append((u, v))
        score = np.zeros_like(x)
        self.stats["evaluations"] += len(x)
        pairs = {}
        # Soft pin attraction is specific to the evidenced subgroup even on a shared rail.
        for net, dx, dy in here:
            link = self.links.get(net)
            peers = other.get(net, {})
            if link and ref in link["refs"]:
                anchors = sorted(peers.keys() & set(link["refs"]))
                targets = [p for r in anchors for p in peers[r]]
                if targets:
                    dist = np.minimum.reduce(
                        [np.hypot(x + dx - u, y + dy - v) for u, v in targets]
                    )
                    level = link["level"]
                    score += (
                        (
                            0.24
                            if link["role"] in ("supply", "sensor", "local")
                            else 0.09
                        )
                        * level
                        * dist
                    )
                    self.stats["pair_terms"] += 1
                    self.stats["used_nets"].add(net)
                    if link["role"] in ("supply", "sensor", "clock"):
                        grounds = [(px, py) for n, px, py in here if n and ap.ground(n)]
                        ends = [
                            p
                            for n, by_ref in other.items()
                            if ap.ground(n)
                            for r in anchors
                            for p in by_ref.get(r, ())
                        ]
                        if grounds and ends:
                            # Pad separation proxy only. Copper verification is still mandatory.
                            shortest = np.minimum.reduce(
                                [
                                    np.hypot(x + px - u, y + py - v)
                                    for px, py in grounds
                                    for u, v in ends
                                ]
                            )
                            score += 0.10 * np.minimum(shortest, 6)
                            self.stats["return_terms"] += 1
            if not self.forecast or not net or ap.ground(net) or ap.supply(net):
                continue
            if len(peers) == 1:
                r, terminals = next(iter(peers.items()))
                if len(terminals) == 1:
                    u, v = terminals[0]
                    pairs.setdefault(r, []).append((net, dx, dy, u, v))
                    # Count the likely dogleg before committing the orientation.
                    a, b = abs(x + dx - u), abs(y + dy - v)
                    score += 0.75 * np.minimum(
                        1, np.minimum(np.minimum(a, b), abs(a - b)) / self.lane
                    )
        if not self.forecast:
            return score
        from itertools import combinations

        for group in pairs.values():
            # Pin sequence inversion across a row implies a crossing or detour.
            for (n, dx, dy, u, v), (m, ex, ey, s, t) in combinations(group, 2):
                if m == n:
                    continue
                horizontal = abs(x + dx - u) >= abs(y + dy - v)
                score += (
                    np.where(
                        horizontal, (dy - ey) * (v - t) < 0, (dx - ex) * (u - s) < 0
                    )
                    * 2.0
                )
                self.stats["bank_terms"] += 1
        left, bottom, right, top = ap.rect(parts[ref], pose)
        cx, cy = (left + right) / 2, (bottom + top) / 2
        radius = self.lane + min(right - left, top - bottom) / 2
        # Only reserve projections between two already placed terminals, and only
        # against unrelated parts. The true masks and port banks are evaluated later.
        own = {n for n, _, _ in here}
        for n, by_ref in sorted(other.items()):
            if n in own or ap.ground(n) or ap.supply(n) or len(by_ref) != 2:
                continue
            a, b = by_ref.values()
            if len(a) != 1 or len(b) != 1:
                continue
            (u, v), (s, t) = a[0], b[0]
            length2 = (s - u) ** 2 + (t - v) ** 2
            if length2 < (3 * self.lane) ** 2:
                continue
            p = np.clip(
                ((x + cx - u) * (s - u) + (y + cy - v) * (t - v)) / length2, 0, 1
            )
            d = np.hypot(x + cx - u - p * (s - u), y + cy - v - p * (t - v))
            score += 1.6 * np.maximum(0, 1 - d / radius)
            self.stats["obstructed_terms"] += 1
        return score


class Placement:
    def __init__(self, model, origin, boundary, contract, weighted):
        self.parts = model["parts"]
        self.origin = origin
        self.weighted = weighted
        self.nets = contract["nets"]
        self.peers = {
            r: set(m["members"]) - {r}
            for m in contract["modules"].values()
            for r in m["members"]
        }
        self.alignment = 2.6
        self.inner = boundary.buffer(-model["edge"])
        sh.prepare(self.inner)
        self.regular = boundary.equals(boundary.envelope)

    single_pass = False
    routing_cost = None
    fixed_boxes = None
    tight = False

    def priority(self, items):
        if not self.weighted or self.single_pass:
            return 0
        return (
            max(
                (
                    self.nets[n]["priority"]
                    for ref in items
                    for n, _, _ in self.parts[ref]["pads"]
                    if n and self.nets[n]["kind"] not in ("power", "ground")
                ),
                default=0,
            )
            // 20
        )

    def penalty(self, r, pose, x, y, loc):
        f = self.parts[r]
        score = np.zeros(len(x))
        if not self.regular:
            l, b, u, t = ap.rect(f, pose)
            x0, y0 = self.origin
            # Corner prefilter only. Check complete envelopes after solving.
            for dx, dy in ((l, b), (u, t), (l, t), (u, b)):
                outside = ~sh.intersects_xy(self.inner, x0 + x + dx, y0 - y - dy)
                score[outside] = np.inf
        if self.fixed_boxes and not self.regular:
            # Reject a tab or cutout that crosses the box between its four corners.
            ix = np.flatnonzero(np.isfinite(score))
            score[
                ix[
                    ~sh.covers(
                        self.inner,
                        sh.box(
                            x0 + x[ix] + l,
                            y0 - y[ix] - t,
                            x0 + x[ix] + u,
                            y0 - y[ix] - b,
                        ),
                    )
                ]
            ] = np.inf
        if self.tight:
            l, b, u, t = ap.rect(f, pose)
            gaps = []
            for ref in sorted(loc.keys() - {r}):
                for a, c, d, e in self.fixed_boxes.get(
                    ref, [ap.rect(self.parts[ref], loc[ref])]
                ):
                    gaps.append(
                        np.maximum.reduce([a - x - u, x + l - d, c - y - t, y + b - e])
                    )
            if gaps:
                score += 3 * np.minimum.reduce(gaps)
        if not self.weighted:
            return score
        if self.routing_cost:
            score += self.routing_cost.penalty(r, pose, x, y, loc)
        peers = self.peers.get(r, set()) & loc.keys()
        attraction = 0.34
        if self.single_pass:
            # One module must not outweigh all of a part's actual connections.
            attraction = 0.25 / max(1, len(peers))
            l, b, u, t = ap.rect(f, pose)
            # Leave one routing lane between opposing component envelopes.
            for ref in sorted(loc.keys() - {r}):
                left, bottom, right, top = ap.rect(self.parts[ref], loc[ref])
                dx = np.maximum(left - (x + u), (x + l) - right)
                dy = np.maximum(bottom - (y + t), (y + b) - top)
                score += 1.5 * np.maximum(0, self.lane - np.maximum(dx, dy))
        for ref in sorted(peers):
            px, py, _ = loc[ref]
            score += attraction * np.hypot(x + pose[0] - px, y + pose[1] - py)
        for name, dx, dy in ap.padxy(f, pose):
            if not name:
                continue
            kind = self.nets[name]["kind"]
            bypass = f["kind"] == "capacitor" and kind == "power"
            if not bypass and kind not in (
                "differential",
                "clock",
                "control",
                "signal",
            ):
                continue
            pins = [
                (a, b)
                for other, p in sorted(loc.items())
                if other != r and (not bypass or self.parts[other]["kind"] == "ic")
                for net, a, b in ap.padxy(self.parts[other], p)
                if net == name
            ]
            if not pins:
                continue
            if bypass:
                score += 3 * np.minimum.reduce(
                    [np.hypot(x + dx - a, y + dy - b) for a, b in pins]
                )
            else:
                if self.single_pass and r in self.surface:
                    # Predict the second segment of a 45-degree breakout.
                    # Discount only a near-straight connection, not an entire module.
                    bends = []
                    for a, b in pins:
                        ux, uy = abs(x + dx - a), abs(y + dy - b)
                        axial = np.minimum(ux, uy)
                        diagonal = abs(ux - uy)
                        bends.append(np.minimum(axial, diagonal + 0.5 * self.lane))
                    score += np.minimum(np.minimum.reduce(bends) / self.lane, 1) * 1.15
                # Prefer a direct pad row or column, especially on bus families.
                cross = np.minimum.reduce(
                    [np.minimum(abs(x + dx - a), abs(y + dy - b)) for a, b in pins]
                )
                score += np.minimum(cross, 4) * (
                    0.85 if self.nets[name]["family"] else 0.32
                )
        return score


def cluster_fixed(model):
    """Combine touching fixed envelopes conservatively, never move their pads."""
    from itertools import combinations

    fixed, parts = model["fixed"], model["parts"]
    merged = {}
    while True:
        boxes = {r: ap.rect(parts[r], p) for r, p in fixed.items()}
        collision = next(
            (
                (i, j)
                for i, j in combinations(sorted(fixed), 2)
                if ap.touches(boxes[i], boxes[j], model["gap"])
            ),
            None,
        )
        if not collision:
            return merged
        i, j = collision
        a, b = boxes[i], boxes[j]
        x, y, _ = fixed[i]
        bounds = [
            min(a[0], b[0]) - x,
            min(a[1], b[1]) - y,
            max(a[2], b[2]) - x,
            max(a[3], b[3]) - y,
        ]
        pads = [
            [n, round(u - x, 6), round(v - y, 6)]
            for r in (i, j)
            for n, u, v in ap.padxy(parts[r], fixed[r])
        ]
        members = merged.pop(i, [i]) + merged.pop(j, [j])
        merged[i] = members
        parts[i] = {
            "kind": "fixed",
            "footprint": "stationary",
            "box": bounds,
            "pads": pads,
        }
        fixed[i] = [x, y, 0]
        del parts[j], fixed[j]


def solve(
    native,
    outline,
    contract,
    seed,
    weighted,
    *,
    lane=None,
    intent=None,
    forecast=False,
    capacity=False,
):
    model, origin, boundary = build(
        native,
        outline,
        contract,
        0.4 if lane is not None else [0.5, 0.4, 0.25][(seed - 1) % 3],
        weighted,
        describe=capacity,
    )
    locked = dict(model["fixed"])
    if capacity:
        boxes, space = prepare_space(
            model, origin, boundary, contract.get("rear_smd", ())
        )
    fixed_pads = {r: list(ap.padxy(model["parts"][r], p)) for r, p in locked.items()}
    merged = cluster_fixed(model)
    policy = Placement(model, origin, boundary, contract, weighted)
    if capacity:
        policy.fixed_boxes = {
            r: [boxes[k] for k in merged.get(r, [r]) if k in boxes]
            for r in model["fixed"]
        }
        policy.tight = space["needed_mm2"] > 0.60 * space["available_mm2"]
    if lane is not None:
        if not np.isfinite(lane) or lane <= 0:
            raise ValueError("Invalid trace lane")
        policy.single_pass = True
        policy.lane = lane
        policy.surface = set(contract.get("surface_refs", ()))
        policy.alignment = 1.1
        for net, row in contract["nets"].items():
            if row["kind"] in ("control", "signal") and net in model["weights"]:
                model["weights"][net] = 1
    if intent or forecast:
        import pcb_intent

        if lane is None:
            raise ValueError("Expected a single placement")
        if intent:
            pcb_intent.weights(model, intent)
        policy.routing_cost = RoutingCost(
            model, fixed_pads, merged, intent, forecast, lane
        )
    placement = ap.solve(model, seed, weighted, policy=policy)
    if capacity:
        placement["space"] = space
    if policy.routing_cost:
        stats = policy.routing_cost.stats
        stats["used_nets"] = sorted(stats["used_nets"])
        placement["projection"] = dict(
            stats,
            forecast=forecast,
            plan_sha256=intent["plan_sha256"] if intent else None,
        )
    if lane is not None:
        placement["lane_mm"] = lane
    x0, y0 = origin
    placement["parts"].update(locked)
    target = {}
    for r, (x, y, a) in placement["parts"].items():
        if r not in locked:
            l, b, u, t = ap.rect(model["parts"][r], (x, y, a))
            if not policy.inner.buffer(1e-6).covers(
                sh.box(x0 + l, y0 - t, x0 + u, y0 - b)
            ):
                raise ValueError("Outside physical outline: " + r)
        target[r] = [round((x0 + x) * 1e6), round((y0 - y) * 1e6), int(a)]
    placement.update(
        fixed=sorted(locked),
        clusters=merged,
        origin=origin,
        step=model["step"],
        target=target,
    )
    return placement


def prepare(source, multi_width=False):
    native = worker(source, "read")
    route.copper(source, "begin", multi_width=multi_width)
    data = route.read(source / "input.json")
    contract, _ = shared.identity(data)
    route.write(source / "modules.json", contract)
    return native, contract


def design_brief(source, native, contract):
    import pcb_intent

    data = route.read(source / "input.json")
    model = build(native, data["outline"], contract, 0.4, True, describe=True)[0]
    pins = {}
    for pad in data["pads"]:
        pins.setdefault(pad["ref"], []).append([str(pad["pin"]), pad["net"]])
    for ref, part in model["parts"].items():
        part["value"] = native["parts"][ref]["value"]
    inputs = {
        p.name: route.digest(p)
        for p in source.glob("board.kicad_*")
        if p.suffix in (".kicad_pcb", ".kicad_pro", ".kicad_dru")
    }
    return pcb_intent.brief(
        model, inputs, pins, {n: v["kind"] for n, v in contract["nets"].items()}
    )


def materialize(source, work, placement):
    route.stage(source, work)
    route.write(work / "target.json", placement["target"])
    route.write(work / "placement.json", placement)
    worker(work, "apply")
    for ext in (".kicad_pro", ".kicad_dru"):
        f = source / ("board" + ext)
        if f.exists() and route.digest(f) != route.digest(work / f.name):
            raise ValueError("Changed board rules")
    return work


def attempt(source, folder, placement, settings, *, single_pass=False, intent=None):
    from portable import cam, refine

    blank = materialize(source, folder / "blank", placement)
    contract = route.read(source / "modules.json")
    args = {k: settings[k] for k in ("seed", "price", "via_cost")}
    args["multi_width"] = bool(settings.get("multi_width"))
    attempts = []
    if single_pass:
        args.update(single_pass=True, bundle=False, intent=intent)
    for method in ("banks",) if single_pass else ("banks", "control"):
        out = folder / method
        rec = {"search": method}
        attempts.append(rec)
        try:
            result = route.candidate(
                blank,
                out,
                planning="banks" if method == "banks" else False,
                module_contract=contract if method == "banks" else None,
                **args,
            )
            rec.update(
                native=result["hard"],
                opens=result["opens"],
                reopen=result["checks"]["reopen"],
            )
        except (RuntimeError, ValueError, subprocess.SubprocessError, OSError) as exc:
            if isinstance(exc, shared.ContractMismatch):
                raise
            rec["blocked"] = type(exc).__name__
            continue
        if not result["hard"]:
            continue
        if shared.identity(route.read(out / "input.json"))[0] != contract:
            raise ValueError("Module identity changed during routing")
        cam.check(out, folder / "cam")
        evidence = refine.check_cam(out, folder / "cam")
        rec.update(probes=evidence["probes"], status="CAM_OK")
        break
    route.write(folder / "attempts.json", attempts)
    return attempts


def direct(source, *, intent=None, forecast=False, capacity=False):
    """Decide one placement from the unconnected board, before any routing."""
    data = route.read(source / "input.json")
    pro = route.read(source / "board.kicad_pro")
    inputs = pro, data["pads"], data.get("native_rules")
    if (source / "width-source.json").exists():
        from portable.widths import resolve

        dims, widths = resolve(*inputs)
        width, gap, *_ = dims
        width = max(widths.values(), default=width)
    else:
        width, gap, *_ = route.profile(*inputs)
    contract = route.read(source / "modules.json")
    # Only single-sided pads have no alternative breakout on the other layer.
    contract["surface_refs"] = sorted(
        {p["ref"] for p in data["pads"] if not p["plated"] and len(p["layers"]) == 1}
    )
    if capacity:
        # The placement engine moves only front-side parts. Keep through holes,
        # copper and all drill masks. Only rear SMD bodies can share XY.
        by_ref = {}
        for pad in data["pads"]:
            by_ref.setdefault(pad["ref"], []).append(pad)
        contract["rear_smd"] = [
            r
            for r, pads in by_ref.items()
            if all(
                p["layers"] == [1] and not p["plated"] and not any(p["drill"])
                for p in pads
            )
        ]
    return solve(
        route.read(source / "footprints.json"),
        data["outline"],
        contract,
        1,
        True,
        lane=width + 2 * gap,
        intent=intent,
        forecast=forecast,
        capacity=capacity,
    )


def variants(source):
    native = route.read(source / "footprints.json")
    outline = route.read(source / "input.json")["outline"]
    contract = route.read(source / "modules.json")
    seen = set()
    for weighted in (True, False):
        count = 0
        for seed in range(1, 7):
            if count == 3:
                break
            key = ("modules" if weighted else "uniform") + str(seed)
            try:
                item = solve(native, outline, contract, seed, weighted)
            except ValueError as exc:
                yield key, {"error": str(exc)}
                continue
            signature = tuple((k, tuple(v)) for k, v in sorted(item["target"].items()))
            if signature in seen:
                yield key, {"duplicate": True}
                continue
            seen.add(signature)
            count += 1
            yield key, item


def measure(root, cam, output):
    """Bind each independent placement to its own saved native and CAM evidence."""
    from portable import compare_plan, ground_paths, refine
    from portable import verify_bundle as audit

    root, cam, output = (Path(p).resolve() for p in (root, cam, output))
    output.mkdir(parents=True)
    run = compare_plan._load(root)
    proof = refine.check_cam(root, cam)
    route.write(output / "profile.json", run["profile"])
    with (output / "native.log").open("xb") as log:
        subprocess.run(
            [
                route.bench.KPY,
                "-B",
                "-W",
                "ignore",
                compare_plan.HERE,
                "--native",
                root,
                root,
                output,
            ],
            stdout=log,
            stderr=log,
            timeout=180,
            check=True,
        )
    board = route.read(output / "after.json")
    gates = compare_plan._enrich(board, run)
    if not all(gates.values()) or not audit._clean(run["result"]["checks"]):
        raise ValueError("Saved copper or layout mismatch")
    board.update(probes=proof["probes"], warnings=run["warnings"])
    route.write(output / "shape.json", board)
    for step in (0.05, 0.025):
        try:
            ground = ground_paths.measure(root, cam, step)
            route.write(output / f"ground-{step}.json", ground)
        except ValueError as exc:
            route.write(output / f"ground-{step}-blocked.json", {"error": str(exc)})
    return board


def repair_labels(root, out):
    """Re-audit an unchanged routed layout after reference-only native failures."""
    import shutil

    from portable import cam, refine
    from portable import verify_bundle as audit

    root = Path(root).resolve()
    out = Path(out).resolve()
    report = route.read(root / "result.json")
    audit._audit(root / "candidate", report["checks"])
    issues = {
        v["type"]
        for phase in audit.PHASES
        for v in route.read(root / "candidate" / (phase + ".json"))["violations"]
        if v["severity"] == "error"
    }
    if not issues:
        issues = {
            v["type"]
            for phase in audit.PHASES
            for v in route.read(root / "candidate" / (phase + ".json"))["violations"]
            if v["severity"] == "warning" and v["type"].startswith("silk_")
        }
    if (
        not issues
        or issues - {"silk_over_copper", "silk_overlap", "silk_edge_clearance"}
        or report["opens"]
    ):
        raise ValueError("Not an annotation-only failure")
    dst = out / "run"
    route.stage(root, dst)
    cand = dst / "candidate"
    route.stage(root / "candidate", cand)
    for name in ("policy.json", "input.json", "begin.json", "selected.json"):
        shutil.copyfile(root / name, dst / name)
    shutil.copyfile(root.parent / "blank/placement.json", dst / "placement.json")
    frames = list((root / "unbundled").glob("*/frame.json"))
    if not frames:
        frames = list(root.glob("[0-9]*/frame.json"))
    original_frame = root / "geometry/frame.json"
    if not frames:
        raise ValueError("No source frame")
    (dst / "geometry").mkdir()
    shutil.copyfile(
        original_frame
        if original_frame.is_file()
        else max(frames, key=lambda f: int(f.parent.name)),
        dst / "geometry/frame.json",
    )
    if route.read(root / "policy.json").get("single_pass"):
        targets = sorted(
            {
                item["uuid"]
                for phase in audit.PHASES
                for issue in route.read(root / "candidate" / (phase + ".json"))[
                    "violations"
                ]
                if issue["type"].startswith("silk_")
                for item in issue["items"]
                if item.get("uuid")
            }
        )
        route.write(dst / "label-targets.json", targets)
    with (dst / "relabel.log").open("xb") as log:
        subprocess.run(
            [
                route.bench.KPY,
                "-B",
                "-W",
                "ignore",
                "-c",
                "from place_native import relabel;from pathlib import Path;import sys;relabel(Path(sys.argv[1]))",
                dst,
            ],
            cwd=Path(__file__).parent,
            stdout=log,
            stderr=log,
            check=True,
            timeout=90,
        )
    checks = route.bench.inspect_board(cand, timeout=300)
    saved = route.copper(cand, "saved")
    hard = (
        audit._clean(checks)
        and not saved["unconnected"]
        and report["layout"] == saved["layout"]
    )
    route.write(
        dst / "result.json",
        {
            "hard": hard,
            "checks": checks,
            "layout": saved["layout"],
            "opens": saved["unconnected"],
            "warnings": audit._audit(cand, checks),
            "selection": "labels",
        },
    )
    if hard:
        cam.check(dst, out / "cam")
        refine.check_cam(dst, out / "cam")
        return measure(dst, out / "cam", out / "metrics")
    return None
