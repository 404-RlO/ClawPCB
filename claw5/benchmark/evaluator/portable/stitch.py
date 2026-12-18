"""Optional ground stitching after an accepted two-layer route. Never overwrite it."""

from pathlib import Path
import argparse
from collections import Counter
import shutil
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from portable.route import bench, stage, copper, read, write, digest, profile


def scores(zones, n):
    return [
        round(sum(v["area"] for v in zones if v["net"] == n and v["side"] == l), 3)
        for l in (0, 1)
    ]


def patches(source, dest, nets, limit=24):
    import shapely as sh

    source = Path(source).resolve()
    dest = Path(dest).resolve()
    result = read(source / "result.json")
    if not result["hard"] or limit <= 0:
        raise ValueError("Requires a clean route and positive via limit")
    for key in ("board.kicad_pcb", "board.kicad_pro"):
        if digest(source / "candidate" / key) != result["checks"]["artifacts"][key]:
            raise ValueError("Stale candidate")
    frozen = read(source / "policy.json")["inputs"]
    if any(digest(source / k) != v for k, v in frozen.items()):
        raise ValueError("Stale input")
    stage(source / "candidate", dest)
    actual = copper(dest, "actual")
    virtual = copper(dest, "preview")
    data = read(source / "input.json")
    if actual["layout"] != data["layout"] or actual["unconnected"]:
        raise ValueError("Changed board")
    chosen = read(source / "selected.json")
    w, gap, edge, hole, drill, via = profile(
        read(source / "board.kicad_pro"), data["pads"], data.get("native_rules")
    )
    radius = via / 2

    def geoms(polys):
        return [sh.Polygon(r, h).buffer(0) for r, *h in polys if len(r) >= 3]

    def zones(model, n, k):
        return [
            g
            for a in model["planes"]
            if a["net"] == n and a["side"] == k
            for g in geoms(a["polys"])
        ]

    # Only consider floating islands with substantial overlap on the original,
    # connected opposite layer. Protect even same-net traces, pads and artwork.
    block = []
    for v in data["pads"]:
        block.extend(geoms(v["shapes"]))
    for v in data["keepouts"]:
        if v["vias"]:
            block.extend(geoms(v["polys"]))
    for v in data["masks"]["openings"]:
        block.extend(geoms(v["polys"]))
    for _, x, y, u, v, _, width in chosen["lines"]:
        block.append(sh.LineString([(x, y), (u, v)]).buffer(width / 2))
    for _, x, y, d, h in chosen["vias"]:
        block.append(sh.Point(x, y).buffer(d / 2))
    tree = sh.STRtree(block)
    islands = []
    margin = radius + max(gap, hole, data["masks"]["gap"]) + 0.06
    for n in sorted(set(nets)):
        sides = [sh.union_all(zones(actual, n, k)) for k in range(2)]
        for k in (0, 1):
            if sides[1 - k].is_empty:
                continue
            for g in zones(virtual, n, k):
                if g.area < 4 or g.intersection(sides[k]).area > 0.05 * g.area:
                    continue
                loc = g.intersection(sides[1 - k]).buffer(-margin)
                if loc.is_empty:
                    continue
                local = tree.query(loc.buffer(margin))
                free = loc.difference(
                    sh.union_all([block[i].buffer(margin) for i in local])
                )
                if free.is_empty or free.area < 0.04:
                    continue
                pt = sh.maximum_inscribed_circle(free, tolerance=0.04).coords[0]
                islands.append((g.area, n, pt))
    new = []
    for area, n, pt in sorted(islands, reverse=True):
        if all(
            sh.Point(x, y).distance(sh.Point(*pt)) > via + gap + 0.1
            for _, x, y, *_ in new
        ):
            new.append([n, *pt, via, drill])
        if len(new) >= limit:
            break
    before = {n: scores(actual["zones"], n) for n in nets}
    if not new:
        write(dest / "result.json", dict(status="UNCHANGED", before=before))
        return "UNCHANGED", before
    work = dest / "proposal"
    stage(source, work)
    write(
        work / "selected.json", dict(lines=chosen["lines"], vias=chosen["vias"] + new)
    )
    copper(work, "add")
    out = dest / "candidate"
    stage(source, out)
    shutil.copyfile(work / "routed.kicad_pcb", out / "board.kicad_pcb")
    checks = bench.inspect_board(out, timeout=300)
    final = copper(out, "saved")
    after = {n: scores(final["zones"], n) for n in nets}

    def warnings(folder, key):
        return Counter(
            a["type"]
            for a in read(folder / (key + ".json"))["violations"]
            if a["severity"] == "warning"
        )

    safe = (
        checks["status"] == "REVIEW"
        and final["layout"] == actual["layout"]
        and not final["unconnected"]
    )
    safe &= all(
        digest(out / k) == v for k, v in frozen.items() if k != "board.kicad_pcb"
    )
    safe &= all(
        not (warnings(out, k) - warnings(source / "candidate", k))
        for k in ("refill", "reopen")
    )
    safe &= all(b <= a + 0.01 for n in nets for b, a in zip(before[n], after[n]))
    safe &= any(sum(after[n]) > sum(before[n]) + 1 for n in nets)
    status = "REVIEW" if safe else "BLOCK"
    write(
        dest / "result.json",
        dict(
            status=status,
            base=digest(source / "result.json"),
            vias=new,
            before=before,
            after=after,
            checks=checks,
            opens=final["unconnected"],
        ),
    )
    return status, len(new), before, after


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path)
    p.add_argument("dest", type=Path)
    p.add_argument("nets", nargs="+", help="Exact names of the intended return nets")
    p.add_argument("--limit", type=int, default=24)
    r = patches(**vars(p.parse_args()))
    print(r)
    sys.exit(int(r[0] == "BLOCK"))
