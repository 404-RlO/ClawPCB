"""Refine a fixed-placement route before pour. Keep the electrical modules intact."""

import shutil

from validate import HERE, PCB, check, geometry, load, read, save, sha, table

# validate registers the B10 geometry and manufacturing adapters.
# isort: split
from branches import inputs
from electrical import gate
from ground_cam import arc_features, artwork, features, sh
from pcb_accept import metrics
from pcb_channels import alignment, lost_pairs
from pcb_fanout_style import fanouts
from pcb_fillet import curve, fillets
from pcb_sweep import face_entries, optimize, retap
from sweep import complexity, emit

PROFILE = HERE.parents[1] / "constraints/LQ14F-B10-acceptance.json"


def limits(g, profile):
    actual = metrics(g)
    bounds = dict(profile["guard"], **profile["goals"])
    return {
        k: round((v - actual[k] if k.endswith(".hv_pct") else actual[k] - v), 6)
        for k, v in bounds.items()
        if k in actual and (actual[k] < v if k.endswith(".hv_pct") else actual[k] > v)
    }


def lanes(rows, bundle):
    shift = bundle.get("shift_mm", 0.025)
    return alignment(
        bundle,
        [
            (n, l, (p[0] - shift, p[1]), (q[0] - shift, q[1]))
            for _, n, l, p, q, w in features(rows)[1]
        ],
    )


def scope(rows, g, zones):
    fixed = {n for group in g["match_groups"] for n in group["nets"]}
    fixed.update(n for z in zones for n in z["nets"])
    fixed.update(
        b["netName"]
        for t in ("VIA", "ARC", "LINE")
        for _, b in table(rows, t)
        if b["locked"] and b["netName"] != "GND"
    )
    # Ground guards stay physical obstacles. Keep unrelated corners editable.
    locks = {k for k, b in table(rows, "LINE") if b["locked"]}
    tracks, objects = inputs(rows)
    objects = [o for o in objects if o[2] != "arc"]
    objects.extend(
        (n, l, "locked", sh.LineString((a, b)).buffer(w / 2))
        for k, n, l, a, b, w in tracks
        if k in locks
    )
    objects.extend(
        ("", l, "reserve", sh.Polygon(z["area"])) for z in zones for l in (1, 2)
    )
    edges = [(*t, 0) for t in tracks if t[0] not in locks] + list(arc_features(rows))
    return edges, objects, fixed


def edit(mode, rows, g, zones, bundle, avoid):
    edges, objects, fixed = scope(rows, g, zones)
    if mode in ("corners", "jogs", "tight"):
        objects.extend(
            (n, l, "arc", curve(a, b, r).buffer(w / 2))
            for _, n, l, a, b, w, r in edges
            if r
        )
        steps = g["stairs"]["items"]
        straight = [e[:-1] for e in edges if not e[-1]]
        if mode != "corners":
            # Narrow the second pass to nets with remaining stairs.
            fixed.update({e[1] for e in straight} - {item["net"] for item in steps})
        edits, _ = fillets(
            straight,
            objects,
            fixed,
            steps,
            selective=True,
            minimum=0.32 if mode == "tight" else 0.4,
        )
        changes = {}
        for k, n, l, a, b, w, r in edges:
            if k in edits:
                changes[k] = {
                    "ids": [k],
                    "route": [(k, n, l, p, q, w, s) for p, q, s in edits[k]],
                }
        return changes, {}
    fixed.add("GND")
    if mode == "offsets":
        from pcb_offsets import align_offsets

        return align_offsets(edges, objects, fixed, 2), {}
    if mode in ("lanes", "balance"):
        diam = dict(table(rows, "VIA"))
        vias = [(*v, diam[v[0]]["viaDiameter"] * 0.0127) for v in features(rows)[0]]
        changes, moves, _ = retap(
            edges,
            objects,
            fixed,
            {},
            "GND",
            bundle,
            vias,
            avoid,
            shift=bundle.get("shift_mm", 0.025),
            phase="corridor" if mode == "lanes" else mode,
        )
        return changes, moves
    if mode == "face":
        return face_entries(edges, objects, fixed, {}, "GND", bundle), {}
    if mode == "fanout":
        return fanouts(
            edges,
            objects,
            fixed,
            {},
            "GND",
            gap=0.18,
            via_gap=0.207,
            margin=0.32,
            bundle=bundle,
            shift=bundle.get("shift_mm", 0.025),
        ), {}
    return optimize(
        edges, objects, fixed, {}, {}, "GND", bundle, shift=bundle.get("shift_mm", 0.025), phase=mode
    )[0], {}


def exclude(rows, changes, moves, blocked):
    owners = {
        k: b["netName"] for kind in ("LINE", "ARC", "VIA") for k, b in table(rows, kind)
    }
    keep = {k: v for k, v in changes.items() if owners[k] not in blocked}
    holes = {k: v for k, v in moves.items() if owners[k] not in blocked}
    return keep, holes


def refine(root, tag, work):
    path = root / tag / PCB
    g = load(root / (tag + "-quality.json"))
    check(g["board_sha256"] == sha(path) and g["geometry"] == "PASS", "stale geometry")
    zones = gate(root, path)["zones"]
    bundle = load(root / "channels.json")["joint"]
    profile = load(PROFILE)
    work.mkdir()
    rows = read(path)
    base = lanes(rows, bundle)
    avoid = sh.union_all(
        [
            artwork(next((root / "D-template-cam").glob("*." + ext)))
            for ext in ("GTO", "GTS")
        ]
    )
    history = []
    before = base
    best = (path, g, base)

    def rank(report, board_rows):
        violations = limits(report, profile)
        # Arcs still count towards steering effort. Do not hide a winding path
        # by rounding its vertices. GND compliance is measured only after refill.
        data = metrics(report)
        return (
            len(violations),
            complexity(report, board_rows),
            data["short_between_bends"],
            data["stairs"],
            data["arcs"],
            data["total_mm"],
        )

    best_rank = rank(g, rows)
    for mode in [
        "corners",
        "corridor",
        "lanes",
        "escape",
        "ease",
        "balance",
        "ease",
        "face",
        "fanout",
        "jogs",
        "tight",
        "offsets",
    ]:
        if mode == "offsets" and not any(
            k.startswith("bottom.") for k in limits(g, profile)
        ):
            continue
        if (
            mode in ("jogs", "tight")
            and g["stairs"]["count"] <= profile["goals"]["stairs"]
        ):
            continue
        changes, moves = edit(mode, rows, g, zones, bundle, avoid)
        if not changes:
            continue
        excluded = set()
        for attempt in range(3):
            dest = work / f"{len(history) + 1}-{mode}-{attempt}.epcb2"
            emit(path, dest, changes, moves)
            new = geometry(dest)
            updated = read(dest)
            now = lanes(updated, bundle)
            regressions = lost_pairs(base, now)
            accepted = new["geometry"] == "PASS" and not regressions
            if accepted:
                gate(root, dest)
                break
            blocked = {v["net"] for v in new["issues"] if v.get("net")}
            blocked.update(n for pair in regressions for n in pair)
            keep, holes = exclude(rows, changes, moves, blocked)
            if not keep or len(keep) == len(changes) or attempt == 2:
                break
            excluded.update(blocked)
            changes, moves = keep, holes
        row = {
            "excluded": sorted(excluded),
            "mode": mode,
            "changes": len(changes),
            "moves": len(moves),
            "geometry": new["geometry"],
            "metrics": metrics(new),
            "failed": limits(new, profile),
            "effective": complexity(new, updated),
            "regressions": regressions,
            "accepted": accepted,
            "board": sha(dest),
        }
        print(
            mode,
            accepted,
            len(changes),
            regressions,
            row["effective"],
            row["failed"],
            new["issues"][:1],
            flush=True,
        )
        history.append(row)
        if accepted:
            path, g, rows, base = dest, new, updated, now
            score = rank(g, rows)
            if score < best_rank:
                best = (path, g, base)
                best_rank = score
    save(work / "steps.json", history)
    path, g, after = best
    save(
        work / "selection.json",
        {
            "source": sha(root / tag / PCB),
            "selected": sha(path),
            "stage": path.name,
            "profile": sha(PROFILE),
            "failed": limits(g, profile),
            "before": before,
            "after": after,
        },
    )
    return path, g


def apply(root, tag):
    target = root / tag / PCB
    receipt = root / (tag + "-quality.json")
    work = root / (tag + "-modules")
    path, g = refine(root, tag, work)
    if path != target:
        check(sha(path) == g["board_sha256"], "module candidate drift")
        gate(root, path)
        target.rename(work / "original.epcb2")
        receipt.rename(work / "original.json")
        shutil.copyfile(path, target)
        save(receipt, g)
    coordinate(root, tag)


def coordinate(root, tag):
    """Exchange space across modules. Refuse partial edits and remeasure every lane."""
    if not load(root / "input.json").get("co_plan"):
        return
    from pcb_lane_exchange import exchange
    from pcb_plane import visual
    from co_plan import verify

    path = root / tag / PCB
    receipt = root / (tag + "-quality.json")
    g = load(receipt)
    check(g["board_sha256"] == sha(path) and g["geometry"] == "PASS", "trial drift")
    work = root / (tag + "-exchange")
    work.mkdir()
    stamp = verify(root, path)
    rows = read(path)
    profile = load(PROFILE)
    bundle = load(root / "channels.json")["joint"]
    base = lanes(rows, bundle)
    zones = gate(root, path)["zones"]
    edges, objects, fixed = scope(rows, g, zones)
    changes = exchange(edges, objects, fixed, bundle, load(root / "corridors.json"), shift=bundle.get("shift_mm", .025))
    detail = dict(binding=stamp, before=base, accepted=False, changes=changes)
    if changes:
        dest = work / "candidate.epcb2"
        emit(path, dest, changes, {})
        new = geometry(dest)
        updated = read(dest)
        after = lanes(updated, bundle)
        accepted = (new["geometry"] == "PASS" and not visual(g,new) and not limits(new, profile) and
                    not lost_pairs(base, after) and after["ordered"] > base["ordered"] and
                    complexity(new, updated) <= complexity(g, rows) and
                    new["counts"]["vias"] <= g["counts"]["vias"])
        detail.update(after=after, accepted=accepted, candidate=sha(dest))
        if accepted:
            gate(root, dest)
            path.rename(work / "original.epcb2")
            receipt.rename(work / "original.json")
            shutil.copyfile(dest, path)
            save(receipt, new)
    save(work / "decision.json", detail)


def relieve(source, root, tag):
    """Reroute from a measured non-main return. Native results must be regenerated."""
    from ground_cam import topology
    from pcb_plane_relief import proposals
    from pcb_transfer import receipts

    probe = source / ("probe-" + tag)
    path = root / tag / PCB
    check(sha(path) == sha(probe / "trial.epcb2"), "different trial at refill")
    _, cam, _, models = receipts(probe)
    info, planes, _ = topology(probe)
    profile = load(PROFILE)
    check(
        info["gerber"] == cam["gerber"] == sha(probe / "gerber.zip")
        and info["ground_components"] == 1
        and not any(info[k] for k in ("missing", "opens", "shorts")),
        "unverified source copper",
    )
    normal = models["normal"]
    check(
        normal["worst"] > profile["goals"]["worst_mm"]
        or normal["p90"] > profile["goals"]["p90_mm"],
        "existing return meets target",
    )
    bundle = load(root / "channels.json")["joint"]
    g = geometry(path)
    rows = read(path)
    zones = gate(root, path)["zones"]
    base = lanes(rows, bundle)
    work = root / (tag + "-relief")
    work.mkdir()
    for i, (changes, point) in enumerate(
        proposals(*scope(rows, g, zones), planes[1][0], 2, "GND")
    ):
        candidate = work / f"{i}.epcb2"
        emit(path, candidate, changes, {})
        new = geometry(candidate)
        if new["geometry"] != "PASS" or limits(new, profile):
            continue
        if lost_pairs(base, lanes(read(candidate), bundle)):
            continue
        gate(root, candidate)
        save(
            work / "repair.json",
            {
                "source": sha(path),
                "gerber": info["gerber"],
                "via": point,
                "changes": changes,
                "candidate": sha(candidate),
            },
        )
        path.rename(work / "original.epcb2")
        receipt = root / (tag + "-quality.json")
        receipt.rename(work / "original.json")
        shutil.copyfile(candidate, path)
        save(receipt, new)
        coordinate(root, tag)
        return
    raise ValueError("no safe return channel")
