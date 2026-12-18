"""Claw5 fixed-layout, copper-aware two-layer routing. Isolated, no reference IO."""

import argparse
import math
import os
import shutil
import subprocess
import sys
from collections import defaultdict
from itertools import pairwise
from pathlib import Path

HERE = Path(__file__).resolve().parent
E = HERE.parent
sys.path.insert(0, str(E))
import bench
from bench import digest, read, write

ZIG = E.parents[1] / ".local/b10-compiler/ziglang/zig.exe"


def copper(d, action, *, multi_width=False):
    args = []
    scope = d / "width-source.json"
    if scope.exists():
        if action in ("begin", "add") and read(scope)["source"] != digest(d / "board.kicad_pcb"):
            raise ValueError("Changed multi-width blank")
        multi_width = True
    if multi_width:
        args.append("--multi-width")
    with (d / "kicad.log").open("ab") as log:
        subprocess.run(
            [bench.KPY, "-B", "-W", "ignore", HERE / "copper.py", d, action, *args],
            stdout=log,
            stderr=log,
            timeout=240,
            check=True,
        )
    return read(d / (action + ".json"))


def stage(src, d):
    d.mkdir(parents=True)
    for suffix in (".kicad_pcb", ".kicad_pro", ".kicad_dru"):
        f = src / ("board" + suffix)
        if f.exists():
            shutil.copyfile(f, d / f.name)
    policy = src / "policy.json"
    if policy.is_file() and read(policy).get("multi_width"):
        source = read(policy)["inputs"]["board.kicad_pcb"]
        if source != digest(d / "board.kicad_pcb"):
            raise ValueError("Mismatched multi-width project")
        write(d / "width-source.json", dict(source=source))


def profile(pro, pads, native_rules=None):
    r = {**(native_rules or {}), **pro["board"]["design_settings"]["rules"]}
    classes = {c["name"]: c for c in pro["net_settings"]["classes"]}
    used = {p["cls"] for p in pads if p["net"]}
    rules = [classes[name] for name in sorted(used)]
    fields = (
        "clearance",
        "track_width",
        "via_diameter",
        "via_drill",
        "diff_pair_width",
        "diff_pair_gap",
        "diff_pair_via_gap",
        "microvia_diameter",
        "microvia_drill",
    )
    if not rules or len({tuple(c.get(k) for k in fields) for c in rules}) != 1:
        raise ValueError(
            "Different effective routing classes require separate width stencils"
        )
    cfg = rules[0]
    width = max(cfg["track_width"], r["min_track_width"], r.get("min_connection", 0))
    clearance = max(cfg["clearance"], r["min_clearance"])
    edge = max(0.1, r["min_copper_edge_clearance"])
    hole = r.get("min_hole_clearance", 0)
    drill = max(cfg["via_drill"], r["min_through_hole_diameter"])
    via = max(
        cfg["via_diameter"],
        r["min_via_diameter"],
        drill + 2 * r.get("min_via_annular_width", 0),
    )
    if not (width > 0 and 0 < drill < via):
        raise ValueError("Invalid via or track class")
    return width, clearance, edge, hole, drill, via


def preview(src, dest, *, shared=False, multi_width=False):
    """Generate a plan only. No search executable or routed input is needed."""
    src, dest = Path(src).resolve(), Path(dest).resolve()
    stage(src, dest)
    connect = copper(dest, "begin", multi_width=multi_width)
    data = read(dest / "input.json")
    if multi_width:
        data["multi_width"] = True
    dense = connect["unconnected"] / sh_area(data) > 0.02
    if dense:
        connect["groups"] = {p["id"]: p["physical"] for p in data["pads"] if p["net"]}
    def attempt(folder):
        return solve(
            folder, data, connect, dict(lines=[], vias=[]), 202, 5, 1350, False,
            dense, planning="preview-shared" if shared else "preview",
        )

    try:
        return attempt(dest)
    except ValueError:
        if not (dest / "retry-grid.json").exists():
            raise
        work = dest / "shifted"
        stage(src, work)
        plan = attempt(work)
        for name in ("plan.json", "plan.html", "dispatch.txt", "frame.json"):
            shutil.copyfile(work / name, dest / name)
        return plan


def _trace_order(folder):
    import csv

    plan = read(folder / "plan.json")
    with (folder / "execution.tsv").open() as f:
        trace = list(csv.DictReader(f, delimiter="\t"))
    expected = [r["id"] for r in plan["nets"]]
    first = [int(r["net"]) for r in trace if int(r["turn"]) == 1]
    if first != expected:
        raise RuntimeError(
            "Planned order differs from the first attempted routing pass"
        )
    write(
        folder / "execution.json",
        dict(
            first=first,
            matched=True,
            steps=len(trace),
            foreign_prices=sum(int(r["foreign_steps_priced"]) for r in trace),
            own_reservations_seen=sum(int(r["reserved_steps_seen"]) for r in trace),
            strip_visits=sum(int(r.get("strip_visits", 0)) for r in trace),
            **({"guide_hits": sum(int(r["guide_hits"]) for r in trace)} if "banks" in plan else {}),
            plan_sha256=digest(folder / "plan.json"),
            command_sha256=digest(folder / "dispatch.txt"),
            trace_sha256=digest(folder / "execution.tsv"),
        ),
    )


def grid_shift(pads, blocked, initial):
    """Find a common sub-grid phase for pads with no legal 0.1 mm access.

    The argument is a list of failed port indices. A weak circular mean is
    ambiguous, so preserve that axis. Actual pad coordinates never change.
    """
    import cmath

    shift = []
    for axis, origin in enumerate(initial):
        total = sum(
            cmath.exp(1j * math.tau * 10 * (pads[i]["xy"][axis] - origin))
            for i in sorted(set(blocked))
        )
        coherent = abs(total) > len(set(blocked)) / 2
        shift.append(round(cmath.phase(total) / (10 * math.tau), 6) if coherent else 0)
    return shift


def keep_direct_access(fields, pads, ports, names, widths, default):
    """Remember legal, straight pad escapes before optional thermal / pour buffers.

    A port can reserve only an already open line on its own layer. Existing
    traces, holes, artwork, spoke guards and width-specific DRC masks precede
    this step. No via mask is ever changed.
    """
    import numpy as np

    groups = defaultdict(list)
    for net, cell, plated, i in ports:
        size = widths.get(names[net], default)
        _, height, width = fields[size].shape
        layer, xy = divmod(cell, height * width)
        y, x = divmod(xy, width)
        for side in pads[i]["layers"] if plated else [layer]:
            for dx, dy in ((1,0),(0,1),(1,1),(1,-1)):
                groups[size, net, side, dx, dy, x*dy-y*dx].append((x,y,plated))
    lanes = []
    for (size,net,side,dx,dy,_),points in sorted(groups.items()):
        points.sort()
        grid=fields[size][side]
        for (x,y,a),(u,v,b) in pairwise(points):
            # Two plated ends already have an alternate face. Keep thermal relief.
            if a and b:
                continue
            length=max(abs(x-u),abs(y-v))
            if not length:
                continue
            offsets=np.arange(length+1)
            xx,yy=x+dx*offsets,y+dy*offsets
            values=grid[yy,xx]
            if np.all((values==0)|(values==net)):
                lanes.append((size,side,net,yy,xx,values))
    return lanes


def preserve_access(fields, lanes):
    """Restore only the mandatory cells along previously legal centrelines."""
    restored=[]
    for size,side,net,yy,xx,original in lanes:
        grid=fields[size][side]
        values=grid[yy,xx]
        cut=(values!=0)&(values!=net)
        if cut.any():
            grid[yy[cut],xx[cut]]=original[cut]
            restored.append(dict(net=net,side=side,cells=int(cut.sum())))
    return restored


def solve(
    d, data, connect, prior, seed, price, via_cost, raw, full=False, *, planning=False
):
    import numpy as np
    import shapely as sh
    from portable.mask import apply_masks
    use_contract = planning in ("shared", "preview-shared", "banks")
    previewing = planning in ("preview", "preview-shared")

    def shapes(raw):
        return sh.union_all(
            [sh.Polygon(r, holes).buffer(0) for r, *holes in raw if len(r) >= 3]
        )

    pro = read(d / "board.kicad_pro")
    rules = {**data.get("native_rules", {}), **pro["board"]["design_settings"]["rules"]}
    pads = data["pads"]
    net_widths = {}
    if data.get("multi_width"):
        from portable.widths import resolve

        dims, net_widths = resolve(pro, pads, data.get("native_rules"))
    else:
        dims = profile(pro, pads, data.get("native_rules"))
    width, clearance, edge, hole, drill, via = dims
    sizes = sorted(set(net_widths.values())) or [width]
    frame_widths = dict(net_widths=net_widths) if net_widths else {}
    groups = connect["groups"]
    components = defaultdict(set)
    for p in pads:
        if p["net"]:
            components[p["net"]].add(groups[p["id"]])
    active = {n for n, v in components.items() if len(v) > 1}
    if data.get("bridge") and len(active) > 3:
        raise ValueError("Too many active nets for local bridging")
    board = shapes(data["outline"])
    x0, y0, x1, y1 = board.bounds
    x0 -= 1.5
    y0 -= 1.5
    if "grid_shift" in data:
        dx, dy = data["grid_shift"]
        x0 += dx
        y0 += dy
    W, H = math.ceil((x1 + 1.5 - x0) * 10) + 1, math.ceil((y1 + 1.5 - y0) * 10) + 1
    if not 0 < W * H < 5000000:
        raise ValueError("Outside supported dimensions")
    xx = x0 + np.arange(W)[None, :] / 10
    yy = y0 + np.arange(H)[:, None] / 10

    def outside(radius):
        g = board.buffer(-radius - 0.01)
        sh.prepare(g)
        return ~sh.contains_xy(g, xx, yy)

    if W * H * len(sizes) > 14000000:
        raise ValueError("Width masks exceed the memory budget")
    fields = {}
    for size in sizes:
        fields[size] = np.zeros((2, H, W), np.int16)
        fields[size][:, outside(edge + size / 2)] = -1
    field = fields[width]  # conservative capacity for coarse planning only
    vias = outside(edge + via / 2)
    names = [""] + sorted({p["net"] for p in pads if p["net"]})

    def mask(g, net, layers, track_gap, via_gap):
        if g.is_empty:
            return
        x, y, u, v = g.bounds
        ext = max(track_gap, via_gap) + 0.06
        j = slice(
            max(0, math.floor((x - x0 - ext) * 10)),
            max(0, math.ceil((u - x0 + ext) * 10) + 1),
        )
        i = slice(
            max(0, math.floor((y - y0 - ext) * 10)),
            max(0, math.ceil((v - y0 + ext) * 10) + 1),
        )

        def hit(dist):
            return sh.intersects_xy(g.buffer(dist + 0.009), xx[:, j], yy[i, :])

        if via_gap >= 0:
            vias[i, j] |= hit(via_gap)
        if track_gap < 0:
            return
        # track_gap includes the widest incoming radius; copper of the
        # obstacle stays fixed while the incoming class changes.
        for size, grid in fields.items():
            inside = hit(track_gap + (size - width) / 2)
            for l in layers:
                dest = grid[l, i, j]
                dest[inside] = np.where(
                    (dest[inside] == 0) | (dest[inside] == net), net, -1
                )

    ports = []
    for k, p in enumerate(pads):
        a, b = p["xy"]
        z = names.index(p["net"]) or -1
        g = shapes(p["shapes"])
        sides = p["layers"]
        mask(
            g,
            z,
            sides,
            clearance + width / 2,
            max(clearance + via / 2, hole + drill / 2),
        )
        w, h = p["drill"]
        if w * h:
            mask(
                sh.Point(a, b).buffer(max(w, h) / 2),
                z,
                [0, 1],
                hole + width / 2,
                max(hole + via / 2, rules.get("min_hole_to_hole", 0) + drill / 2),
            )
        if p["net"] in active:
            for l in sides[:1] if p["plated"] else sides:
                x, y = round((a - x0) * 10), round((b - y0) * 10)
                if not 1 < x < W - 2 or not 1 < y < H - 2:
                    raise ValueError("Pad outside board envelope")
                ports.append((z, l * W * H + y * W + x, int(p["plated"]), k))
    for a in data["keepouts"]:
        extra = max(clearance, hole) if a.get("art") else 0
        region = shapes(a["polys"])
        local = []
        if a.get("art"):
            # Copper links in net-tie footprints can overlap terminals. Keep only
            # existing same-pad access corridors, never open a path across the tie.
            for pad in pads:
                if not pad["net"] or a["layers"][0] not in pad["layers"]:
                    continue
                poly = shapes(pad["shapes"])
                if not poly.intersects(region):
                    continue
                side = a["layers"][0]
                z = names.index(pad["net"])
                size = net_widths.get(pad["net"], width)
                yy1, xx1 = np.where(fields[size][side] == z)
                keep = sh.intersects_xy(
                    poly.buffer(extra + size / 2 + 0.08), x0 + xx1 / 10, y0 + yy1 / 10
                )
                local.append((size, side, yy1[keep], xx1[keep], z))
        mask(
            region,
            -1,
            a["layers"],
            width / 2 + extra if a["tracks"] else -1,
            via / 2 + extra if a["vias"] else -1,
        )
        for size, side, ys, xs, z in local:
            fields[size][side, ys, xs] = z
    for name, x, y, u, v, l, w in prior["lines"]:
        mask(
            sh.LineString([(x, y), (u, v)]),
            names.index(name),
            [l],
            clearance + (width + w) / 2,
            max(clearance + (via + w) / 2, hole + (drill + w) / 2),
        )
    for name, x, y, w, h in prior["vias"]:
        mask(
            sh.Point(x, y),
            names.index(name),
            [0, 1],
            max(clearance + (w + width) / 2, hole + (h + width) / 2),
            max(
                clearance + (via + w) / 2,
                hole + (drill + w) / 2,
                rules.get("min_hole_to_hole", 0) + (drill + h) / 2,
            ),
        )
    write(d / "masks.json", apply_masks(data, mask, width, via, clearance))
    buffers = []
    if not full or (
        connect["unconnected"] / sh_area(data) <= 0.02 and not data.get("relax")
    ):
        for p in pads:
            if not p["thermal"] or not p["net"]:
                continue
            z = names.index(p["net"])
            g = shapes(p["shapes"])
            for l, gap in p["thermal"].items():
                side = int(l)
                if net_widths and not p["plated"]:
                    from portable.widths import spoke_guard

                    guard = spoke_guard(g, gap)
                    if guard is not None:
                        mask(guard, z, [side], clearance + width / 2, clearance + via / 2)
                # Thermal keep-space is a routing margin, never a relaxation of DRC.
                margin = 1.65 * gap + clearance
                for u in pads:
                    if (
                        u["net"] not in active
                        or u["net"] == p["net"]
                        or side not in u["layers"]
                        or math.dist(u["xy"], p["xy"]) > 5
                    ):
                        continue
                    margin = min(
                        margin, g.distance(sh.Point(*u["xy"])) - width / 2 - 0.12
                    )
                if margin > clearance:
                    buffers.append((g, z, [side], margin + width / 2, margin + via / 2))
    lanes = keep_direct_access(fields, pads, ports, names, net_widths, width) if data.get("single_pass") else []
    for buffer in buffers:
        mask(*buffer)
    # For a disconnected surface pad over an existing opposite plane, first
    # try a short access via. This is a hypothesis until a native refill.
    if (
        not previewing
        and not full
        and (not prior["lines"] or not prior.get("added"))
    ):
        from collections import Counter

        if planning and not prior["lines"]:
            # Record the untouched geometry before trying optional plane access.
            from portable.dispatch import build, emit

            frame = dict(
                width=width,
                clearance=clearance,
                edge=edge,
                hole=hole,
                via=via,
                drill=drill,
                origin=[x0, y0],
                W=W,
                H=H,
                names=names,
                ports=len(ports),
                active=len(active),
                **frame_widths,
            )
            initial = build(
                data,
                frame,
                ports,
                groups,
                field,
                vias,
                connect.get("planes", ()),
                balanced=planning == "balanced",
                shared=use_contract,
            )
            emit(d / "overview", initial, data)
            rank = {r["name"]: r["rank"] for r in initial["nets"]}
        else:
            rank = {}
        anchors = Counter(groups.values())
        extra_lines = []
        extra_vias = []
        for n in sorted(active, key=lambda name: (rank.get(name, 0), name)):
            z = names.index(n)
            local_width = net_widths.get(n, width)
            local_field = fields[local_width]
            sets = components[n]
            candidates = [p for p in pads if p["net"] == n]
            for side in range(2):
                surfaces = [p for p in candidates if p["layers"] == [side]]
                if not surfaces:
                    continue
                planes = [
                    shapes(v["polys"])
                    for v in connect["planes"]
                    if v["net"] == n and v["side"] != side
                ]
                if not planes:
                    continue
                ref = sh.union_all(planes).buffer(-via * 0.25)
                if ref.area < board.area * 0.08:
                    continue
                sh.prepare(ref)
                top = max(anchors[t] for t in sets)
                for group in sorted(sets):
                    if anchors[group] == top and top > 1:
                        continue
                    options = []
                    for p in surfaces:
                        if groups[p["id"]] != group:
                            continue
                        a, b = p["xy"]
                        cx, cy = round((a - x0) * 10), round((b - y0) * 10)
                        for dx, dy in [
                            (1, 0),
                            (-1, 0),
                            (0, -1),
                            (0, 1),
                            (1, 1),
                            (1, -1),
                            (-1, 1),
                            (-1, -1),
                        ]:
                            for j in range(1, 25):
                                x, y = cx + j * dx, cy + j * dy
                                if not (1 < x < W - 2 and 1 < y < H - 2) or local_field[
                                    side, y, x
                                ] not in (0, z):
                                    break
                                if vias[y, x]:
                                    continue
                                u, v = x0 + x / 10, y0 + y / 10
                                if sh.contains_xy(ref, u, v):
                                    options.append(
                                        (j * math.hypot(dx, dy), cx, cy, u, v)
                                    )
                                    break
                    if not options:
                        continue
                    _, cx, cy, u, v = min(options)
                    a, b = x0 + cx / 10, y0 + cy / 10
                    shared = False
                    for existing, x, y, diameter, h in extra_vias:
                        if (
                            existing != n
                            or math.hypot(a - x, b - y)
                            > math.hypot(a - u, b - v) + 0.15
                        ):
                            continue
                        x1, y1 = round((x - x0) * 10), round((y - y0) * 10)
                        if x1 != cx and y1 != cy:
                            continue
                        if all(
                            local_field[side, j, i] in (0, z)
                            for j in range(min(cy, y1), max(cy, y1) + 1)
                            for i in range(min(cx, x1), max(cx, x1) + 1)
                        ):
                            u, v = x, y
                            shared = True
                            break
                    extra_lines.append((n, a, b, u, v, side, local_width))
                    if not shared:
                        extra_vias.append((n, u, v, via, drill))
                    mask(
                        sh.LineString([(a, b), (u, v)]),
                        z,
                        [side],
                        (width + local_width) / 2 + clearance,
                        max((local_width + via) / 2 + clearance, hole + (drill + local_width) / 2),
                    )
                    mask(
                        sh.Point(u, v),
                        z,
                        [0, 1],
                        max((width + via) / 2 + clearance, hole + (drill + width) / 2),
                        max(via + clearance, drill + rules.get("min_hole_to_hole", 0)),
                    )
        if extra_lines:
            write(d / "escapes.json", dict(lines=extra_lines, vias=extra_vias))
            return dict(
                lines=prior["lines"] + extra_lines,
                vias=prior["vias"] + extra_vias,
                added=True,
            )
    # Preserve local power polygons, avoiding narrow cuts between plated pins.
    if not full:
        for plane in connect["planes"]:
            if not plane["net"]:
                continue
            g = shapes(plane["polys"])
            if 2 < g.area < board.area * 0.035:
                data.setdefault("protected_planes", []).append(plane)
                mask(
                    g,
                    names.index(plane["net"]) if plane["net"] in names else -1,
                    [plane["side"]],
                    width / 2 + clearance,
                    via / 2 + clearance,
                )
    if data.get("single_pass"):
        write(d / "direct-access.json", dict(visible=len(lanes), preserved=preserve_access(fields, lanes)))
    changes = []
    for i, (z, pos, plated, k) in enumerate(ports):
        side, cell = divmod(pos, W * H)
        y, x = divmod(cell, W)
        local_field = fields[net_widths.get(names[z], width)]
        if local_field[side, y, x] == z and (
            not net_widths or not plated or local_field[1 - side, y, x] == z
        ):
            continue
        p = pads[k]
        poly = shapes(p["shapes"])
        a, b = p["xy"]
        ys, xs = np.where(local_field[side] == z)
        valid = sh.contains_xy(poly, x0 + xs * 0.1, y0 + ys * 0.1)
        if plated:
            valid &= local_field[1 - side, ys, xs] == z
        if not valid.any():
            changes.append([k, "no legal port"])
            continue
        js = np.flatnonzero(valid)
        j = js[np.argmin((x0 + xs[js] * 0.1 - a) ** 2 + (y0 + ys[js] * 0.1 - b) ** 2)]
        ports[i] = (z, int(side * W * H + ys[j] * W + xs[j]), plated, k)
        changes.append([k, [x, y], [int(xs[j]), int(ys[j])]])
    write(d / "port-changes.json", changes)
    blocked = [a[0] for a in changes if a[1] == "no legal port"]
    if blocked:
        if "grid_shift" not in data and not prior["lines"] and not prior["vias"]:
            delta = grid_shift(pads, blocked, (x0, y0))
            if any(delta):
                write(d / "retry-grid.json", dict(delta_mm=delta, blocked=blocked))
                data["grid_shift"] = delta
        raise ValueError("Inaccessible pad, inspect port-changes.json")
    with (d / "pads.bin").open("wb") as f:
        for size in sizes:
            fields[size].tofile(f)
    vias.astype("uint8").tofile(d / "ink-mask.bin")
    ids = {u: k for k, u in enumerate(sorted(set(groups.values())))}
    text = "".join(
        "%d %d %d %d %d\n" % (*p, ids[groups[pads[p[3]]["id"]]]) for p in ports
    )
    (d / "grid.txt").write_text(text)
    (d / "width.txt").write_text("".join(
        f"{i} {round(net_widths[name] * 1e6) if net_widths else 8}\n"
        for i, name in enumerate(names[1:], 1)
    ))
    via_clear = max((via + width) / 2 + clearance, drill / 2 + hole + width / 2)
    via_same = max(
        via + clearance,
        drill + rules.get("min_hole_to_hole", 0),
        drill / 2 + hole + via / 2,
    )
    if (not net_widths and max(via_same, via_clear, width + clearance) > 1.08) or len(names) >= 32767:
        raise ValueError("Outside supported stencil")
    frame = dict(
        width=width,
        clearance=clearance,
        via=via,
        drill=drill,
        edge=edge,
        hole=hole,
        origin=[x0, y0],
        W=W,
        H=H,
        names=names,
        ports=len(ports),
        active=len(active),
        **frame_widths,
    )
    write(d / "frame.json", frame)
    if planning:
        from portable.dispatch import build, emit

        plan = build(
            data,
            frame,
            ports,
            groups,
            field,
            vias,
            connect.get("planes", ()),
            balanced=planning == "balanced",
            shared=use_contract,
        )
        if planning == "banks":
            from portable.bank_plan import allocate

            plan["banks"] = allocate(plan, data, ports, fields)
        emit(d, plan, data)
        if previewing:
            return plan
    areas = [
        sum(z["area"] for z in connect["zones"] if z["side"] == l) for l in range(2)
    ]
    macros = dict(
        W=W,
        H=H,
        MAX=len(names) + 1,
        VIA_TRACK=10 * via_clear + 0.03,
        TRACK_TRACK=10 * (width + clearance) + 0.03,
        VIA_VIA=(10 * via_same + 0.03) ** 2,
        PREFER=int(areas[0] > areas[1]),
        BIAS=int(abs(areas[0] - areas[1]) > board.area * 0.3),
    )
    if data.get("single_pass"):
        macros["SINGLE_PASS"] = 1
    if net_widths:
        from portable.widths import stencil

        macros.update(stencil(net_widths, frame, via_same))
        write(d / "stencils.json", dict(macros=macros, grid_mm=.1, widths_mm=sizes,
              files={key: digest(d / key) for key in ("width.txt", "pads.bin", "ink-mask.bin", "grid.txt")}))
    args = [
        ZIG,
        "cc",
        "-O3",
        *(f"-D{k}={v}" for k, v in macros.items()),
        HERE / "search.c",
        "-o",
        "route.exe",
    ]
    subprocess.run(args, check=True, cwd=d, timeout=120)
    with (d / "search.log").open("x") as log:
        pr = subprocess.run(
            [
                d / "route.exe",
                "grid.txt",
                "paths.txt",
                str(seed),
                "width.txt",
                "G" if planning == "banks" else "S" if use_contract else "A" if planning == "balanced" else "B" if planning else "C",
            ],
            cwd=d,
            env=dict(os.environ, PRICE=str(price), CAP="4", VIA=str(via_cost)),
            timeout=180,
            stdout=log,
            stderr=subprocess.STDOUT,
        )
    if pr.returncode:
        raise RuntimeError(
            "Search failed "
            + str(pr.returncode)
            + " "
            + (d / "search.log").read_text()[-130:]
        )
    if planning:
        _trace_order(d)
    tracks = []
    holes = set()
    for row in (d / "paths.txt").read_text().splitlines():
        if not row:
            continue
        net, *pts = row.split()
        for start, end in pairwise(pts):
            x, y, l = map(int, start.split(","))
            u, v, k = map(int, end.split(","))
            if l != k:
                holes.add((names[int(net)], x0 + x / 10, y0 + y / 10, via, drill))
            else:
                tracks.append(
                    (
                        names[int(net)],
                        x0 + x / 10,
                        y0 + y / 10,
                        x0 + u / 10,
                        y0 + v / 10,
                        l - 1,
                        net_widths.get(names[int(net)], width),
                    )
                )
    out = dict(lines=prior["lines"] + tracks, vias=prior["vias"] + sorted(holes))
    write(d / "initial.json", out)
    if not raw and not prior["lines"]:
        from portable.simplify import simplify

        model = (
            data
            if not full
            else dict(
                data, protected_planes=[], pads=[dict(u, thermal={}) for u in pads]
            )
        )
        out["lines"] = simplify(out["lines"], out["vias"], model, frame)
    if net_widths:
        from portable.widths import verify

        write(d / "width-audit.json", verify(dims, net_widths, frame, out))
    return out


def sh_area(data):
    import shapely as sh

    return max(
        1,
        sum(sh.Polygon(r, holes).area for r, *holes in data["outline"] if len(r) >= 3),
    )


def candidate(
    src, d, seed=202, price=5, via_cost=1350, raw=False, *, bundle=True,
    planning=True, module_contract=None, multi_width=False, single_pass=False, intent=None,
):
    """Keep the original run intact and publish only a verified lane proposal."""
    if intent and not single_pass:
        raise ValueError("Intent requires single pass")
    if single_pass:
        if raw or bundle or planning != "banks" or module_contract is None:
            raise ValueError("Single-pass routing needs one module plan and no bundle sweep")
        return _run(src, d, seed, price, via_cost, raw, planning, module_contract, multi_width, single_pass=True, intent=intent)
    if raw or not bundle:
        return _run(src, d, seed, price, via_cost, raw, planning, module_contract, multi_width)
    from portable.bundle import improve

    d = Path(d).resolve()
    d.mkdir(parents=True)
    base = d / "unbundled"
    result = _run(src, base, seed, price, via_cost, raw, planning, module_contract, multi_width)
    winner = base
    if result["hard"]:
        winner = d / "bundled"
        result = improve(base, winner)
    for item in winner.iterdir():
        if item.is_file() and item.name != "result.json":
            shutil.copyfile(item, d / item.name)
    if result["hard"]:
        shutil.copytree(winner / "geometry", d / "geometry")
    shutil.copytree(winner / "candidate", d / "candidate")
    write(d / "result.json", result)
    return result


def _run(src, d, seed, price, via_cost, raw, planning, module_contract=None, multi_width=False, *, single_pass=False, intent=None):
    src = Path(src).resolve()
    d = Path(d).resolve()
    stage(src, d)
    if module_contract is not None:
        if planning not in ("shared", "banks"):
            raise ValueError("A saved contract needs shared planning")
        write(d / "modules.json", module_contract)
    write(
        d / "policy.json",
        dict(
            seed=seed,
            price=price,
            via_cost=via_cost,
            raw=raw,
            **({"single_pass": True} if single_pass else {}),
            planning=planning,
            multi_width=multi_width,
            contract_sha256=digest(d / "modules.json") if module_contract is not None else None,
            inputs={p.name: digest(p) for p in d.glob("board.kicad_*")},
            code={
                p.name: digest(p) for p in HERE.glob("*") if p.suffix in (".py", ".c")
            },
            shared_code={
                name: digest(E.parents[1] / "scripts" / name)
                for name in ("pcb_modules.py", "pcb_corridors.py", "pcb_electrical.py")
            } if planning in ("shared", "banks") else {},
        ),
    )
    connect = copper(d, "begin", multi_width=multi_width)
    data = read(d / "input.json")
    if multi_width:
        data["multi_width"] = True
    if module_contract is not None:
        from portable.shared import identity
        data["module_contract"] = module_contract
        identity(data)
    if single_pass:
        data["single_pass"] = True
        if intent:
            data["intent"] = intent
            write(d / "intent.json", intent)
    prior = dict(lines=[], vias=[])
    original = connect
    dense = original["unconnected"] / sh_area(data) > 0.02
    full = dense

    def independent():
        # Only overlapping pads, not copper zones, are certain to survive rerouting.
        return dict(
            original, groups={u["id"]: u["physical"] for u in data["pads"] if u["net"]}
        )

    if full:
        connect = independent()
    searches = 0
    for i in range(5):
        a = d / str(i)
        stage(d, a)
        before = connect["unconnected"]
        try:
            prior = solve(
                a,
                data,
                connect,
                prior,
                seed,
                price,
                via_cost,
                raw,
                full,
                planning=planning,
            )
        except (ValueError, RuntimeError) as exc:
            if single_pass:
                if (a / "retry-grid.json").exists() and not searches and not (a / "search.log").exists():
                    continue  # Only pad access masks were computed.
                raise
            print("Retry joint search", exc, flush=True)
            if (a / "retry-grid.json").exists():
                # Retry the same masks before considering the existing fallbacks.
                continue
            if full:
                if data.get("relax") or dense:
                    raise
                data["relax"] = True
            connect = independent()
            prior = dict(lines=[], vias=[])
            full = True
            continue
        if single_pass and (a / "search.log").exists():
            searches += 1
        write(a / "selected.json", prior)
        connect = copper(a, "add")
        print(
            d.name,
            i,
            "opens",
            before,
            "->",
            connect["unconnected"],
            "lines",
            len(prior["lines"]),
            "vias",
            len(prior["vias"]),
            flush=True,
        )
        if not connect["unconnected"]:
            break
        if single_pass and searches:
            if searches >= 2 or connect["unconnected"] > 3 or not prior["lines"]:
                break
            # One refill bridge, appending only to fixed existing copper.
            prior["added"] = True
            data["bridge"] = True
        full = False
        if i == 4:
            break
    if not (a / "routed.kicad_pcb").exists():
        raise RuntimeError("No final routing within budget")

    # A working dense solution is a fallback. Never substitute a shortcut
    # if its refill creates a broken connection or worsens native findings.
    def validate(base, work):
        out = base / "candidate"
        stage(d, out)
        shutil.copyfile(work / "routed.kicad_pcb", out / "board.kicad_pcb")
        shutil.copyfile(work / "selected.json", base / "selected.json")
        checks = bench.inspect_board(out, timeout=330)
        final = copper(out, "saved")
        hard = (
            checks["status"] == "REVIEW"
            and not final["unconnected"]
            and final["layout"] == data["layout"] == read(work / "add.json")["layout"]
            and all(
                digest(f) == digest(out / f.name)
                for f in d.glob("board.kicad_*")
                if f.suffix != ".kicad_pcb"
            )
        )
        warnings = {
            s: Counter(
                v["type"]
                for v in read(out / (s + ".json"))["violations"]
                if v["severity"] == "warning"
            )
            for s in ("refill", "reopen")
        }
        return dict(
            hard=hard,
            checks=checks,
            opens=final["unconnected"],
            layout=final["layout"],
            warnings=warnings,
        )

    from collections import Counter

    chosen = None
    if not raw and not connect["unconnected"]:
        from portable.planes import prune, trim_tips

        alt = trim_tips(prune(prior, data, connect) if full else prior, data)
        if len(alt["lines"]) != len(prior["lines"]) or len(alt["vias"]) != len(
            prior["vias"]
        ):
            work = d / "compact"
            stage(d, work)
            write(work / "selected.json", alt)
            trial = copper(work, "add")
            if not trial["unconnected"]:
                base = d / "before"
                base.mkdir()
                original_result = validate(base, a)
                write(base / "result.json", original_result)
                other = d / "after"
                other.mkdir()
                new = validate(other, work)
                write(other / "result.json", new)
                if new["hard"] and all(
                    not (new["warnings"][s] - original_result["warnings"][s])
                    for s in new["warnings"]
                ):
                    chosen = other
                else:
                    chosen = base
    if chosen:
        shutil.copytree(chosen / "candidate", d / "candidate")
        shutil.copyfile(chosen / "selected.json", d / "selected.json")
        result = read(chosen / "result.json")
        result["selection"] = chosen.name
    else:
        result = validate(d, a)
    write(d / "result.json", result)
    if single_pass:
        frames = sorted(d.glob("[0-9]*/frame.json"))
        if frames:
            write(d / "geometry/frame.json", read(frames[-1]))
        write(d / "scope.json", {"global": int(searches > 0), "bridges": max(0, searches-1),
                                  "passes": [read(p)["active"] for p in frames]})
    print(d.name, "native", result["checks"]["reopen"], result["hard"], flush=True)
    return result


def run(
    src,
    d,
    seed=202,
    price=5,
    via_cost=1350,
    raw=False,
    *,
    bundle=True,
    planning=True,
    explore=False,
    shared=False,
    replay_limit=1,
    module_contract=None,
    multi_width=False,
):
    """Run the planned and control paths independently with identical inputs."""
    if module_contract is not None:
        supplied = read(Path(module_contract))
        module_contract = supplied.get("module_contract", supplied)
        if not isinstance(module_contract, dict):
            raise ValueError("Missing saved module contract")
        shared = True
    if shared and (raw or not planning or not bundle or explore):
        raise ValueError("Shared routing requires a standalone planned comparison")
    if raw or not bundle or not planning:
        return candidate(
            src, d, seed, price, via_cost, raw, bundle=bundle, planning=False,
            multi_width=multi_width,
        )
    from portable.module_select import _publish, finish
    from portable.shared import ContractMismatch

    d = Path(d).resolve()
    d.mkdir(parents=True)
    trial = d / "planned"
    base = d / "control"
    reason = None
    try:
        proposal = candidate(src, trial, seed, price, via_cost, multi_width=multi_width,
                             planning="shared" if shared else True, module_contract=module_contract)
        if not proposal["hard"]:
            reason = "Planned route failed native checks"
    except ContractMismatch:
        raise
    except (ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        reason = type(exc).__name__ + " " + str(exc)
    original = candidate(src, base, seed, price, via_cost, planning=False,
                         multi_width=multi_width)
    if reason or not original["hard"]:
        return _publish(
            base,
            d,
            dict(selection="control", failure=reason or "Control failed native checks"),
            [],
        )
    alternative = None
    if explore:
        try:
            extra = candidate(
                src, d / "balanced", seed, price, via_cost, planning="balanced",
                multi_width=multi_width,
            )
            if extra["hard"]:
                alternative = d / "balanced"
        except (ValueError, RuntimeError, subprocess.SubprocessError) as exc:
            write(
                d / "alternative-failed.json",
                dict(reason=type(exc).__name__ + " " + str(exc)),
            )
    return finish(base, trial, d, alternative, replay_limit=replay_limit)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "src", help="unrouted directory with board.kicad_pcb and board.kicad_pro"
    )
    parser.add_argument("d", help="fresh destination for run and DRC evidence")
    parser.add_argument("--seed", type=int, default=202)
    parser.add_argument("--price", type=int, default=5)
    parser.add_argument("--via-cost", type=int, default=1350)
    parser.add_argument("--raw", action="store_true")
    parser.add_argument("--multi-width", action="store_true",
                        help="route at per-net widths with a common clearance and via class")
    parser.add_argument("--replay-limit", type=int, choices=range(1, 5), default=1)
    parser.add_argument("--module-contract", type=Path,
                        help="verify a saved blank-board or floorplan contract before routing")
    parser.add_argument(
        "--shared-plan", dest="shared", action="store_true",
        help="route using the shared module contract and priced fine-grid reservations",
    )
    parser.add_argument(
        "--no-bundle",
        action="store_false",
        dest="bundle",
        help="retain the baseline without the channel search",
    )
    parser.add_argument(
        "--no-plan",
        action="store_false",
        dest="planning",
        help="only run the previous fixed-layout workflow",
    )
    parser.add_argument(
        "--explore-order",
        action="store_true",
        dest="explore",
        help="also test a weighted ordering and compare complete module replacements",
    )
    opts = parser.parse_args()
    run(**vars(opts))
    if not read(Path(opts.d) / "result.json")["hard"]:
        sys.exit(1)
