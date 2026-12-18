"""Build an offline side-by-side atlas from independently checked automatic boards.

A manifest names run, baseline, CAM, ground, and comparison directories relative
to the manifest. Focus controls affect the drawing only, never routing.
"""

import argparse
import json
import re
import sys
from collections import Counter
from hashlib import sha256
from html import escape
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import shapely as sh
from bench import digest, read
from portable import (
    appearance,
    ground_paths,
    refine,
)
from portable import compare_plan as compare
from portable import verify_bundle as audit


def require(ok, what):
    if not ok:
        raise ValueError(what)


def signature(row):
    n, x, y, u, v, l, w = row
    return (
        n,
        l,
        round(w, 6),
        *sorted(((round(x, 6), round(y, 6)), (round(u, 6), round(v, 6)))),
    )


def delta(a, b):
    old, new = [Counter(signature(e) for e in rows) for rows in (a, b)]
    return [(old - new), (new - old)]


def read_case(spec, parent):
    base, run, oldcam, cam, results, gdir = [
        (parent / spec[k]).resolve()
        for k in ("base", "run", "before_cam", "cam", "comparison", "ground")
    ]
    paths = [base, run]
    report = read(results / "comparison.json")
    require(
        report["accepted"]
        and report["gates"]
        and all(report["gates"].values())
        and not refine.layer_failures(report),
        "comparison did not pass",
    )
    route_data = []
    records = []
    g = []
    for root, folder, label in zip(paths, (oldcam, cam), ("before", "after")):
        candidate = compare._load(root)
        check = refine.check_cam(root, folder)
        require(
            report["inputs"] == candidate["frozen"] and candidate["rules"],
            "input mismatch",
        )
        board = read(results / (label + ".json"))
        require(
            all(compare._enrich(board, candidate).values()) and board == report[label],
            "different route or saved measures",
        )
        require(
            not any(report["warnings"]["possible_limits"][label].values()),
            "warning list may be capped",
        )
        actual = read(folder / "saved/native-route.json")
        require(
            audit._selected(actual) == board["route_sha256"], "saved line signature"
        )
        route_data.append(actual)
        proof = gdir / (label + ".json")
        if label == "after" and not proof.is_file():
            proof = gdir / "ground.json"
        record = read(proof)
        require(
            record["script"] == digest(Path(ground_paths.__file__))
            and all(
                record["evidence"][k] == check[k]
                for k in ("layout", "inputs", "source", "selected_sha256", "artifacts")
            ),
            "stale ground",
        )
        g.append(record)
        records.append(
            {
                k: board[k]
                for k in (
                    "mm",
                    "hv_pct",
                    "bends",
                    "short",
                    "right",
                    "vias",
                    "paired_mm",
                    "uniform_mm",
                    "corners",
                    "route_sha256",
                )
            }
        )
        records[-1].update(
            source=check["source"],
            probes=check["probes"],
            warnings=board["checks"]["reopen"]["warnings"],
        )
    require(
        report["before"]["holes_sha256"] == report["after"]["holes_sha256"], "via drift"
    )
    diff = ground_paths.compare(*g)
    require(
        diff["eligible"]
        and all(read(gdir / "comparison.json")[k] == v for k, v in diff.items()),
        "ground changes",
    )
    frame = read(base / "geometry/frame.json")
    require(
        appearance.compare(*route_data, read(oldcam / "input/input.json"), frame)[
            "passed"
        ],
        "pad exit or pitch regression",
    )
    require(
        appearance.meaningful(frame, *records), "insufficient geometric improvement"
    )
    changes = delta(*(r["lines"] for r in route_data))
    names = sorted({r[0] for rows in changes for r in rows})
    require(
        names and (not spec.get("focus") or spec["focus"] in names),
        "focus not in changed routes",
    )
    data = read(oldcam / "input/input.json")
    require(data["layout"] == report["before"]["layout"], "different placement")
    plan = {
        "id": spec["id"],
        "name": spec["name"],
        "caption": spec["caption"],
        "changes": names,
        "stats": records,
        "zone": report["ground"]["delta"],
        "pins": {
            k: diff[k]
            for k in (
                "net",
                "mode",
                "same",
                "shorter",
                "longer",
                "plane_verified",
                "p90_mm",
                "worst_mm",
            )
        },
        "step": g[0]["step"],
        "ground_model": g[0]["script"],
        "production": False,
    }
    plan["evidence"] = {
        k: spec[k] for k in ("base", "run", "before_cam", "cam", "comparison", "ground")
    }
    plan["hashes"] = {
        k: digest(f)
        for k, f in (
            ("comparison", results / "comparison.json"),
            ("ground", gdir / "comparison.json"),
            ("oldcam", oldcam / "cam.json"),
            ("cam", cam / "cam.json"),
        )
    }
    return plan, paths, route_data, changes, data


def num(v):
    return f"{v:.6f}".rstrip("0").rstrip(".") or "0"


def path(rings):
    return "".join(
        "M" + " ".join(num(x) + "," + num(y) for x, y in ring) + "Z"
        for poly in rings
        for ring in poly
        if ring
    )


def rect(bounds, scale=1.3):
    x, y, u, v = bounds
    w = max(4, (u - x) * scale, (v - y) * scale * 1.78)
    return [(x + u - w) / 2, (y + v - w / 1.78) / 2, w, w / 1.78]


def windows(spec, changes, data):
    keys = sorted({(n, l) for group in changes for n, l, *_ in group})
    items = []
    for name, l in keys:
        old, new = [
            sh.union_all(
                [
                    sh.LineString([a, b])
                    for n, side, _, a, b in g
                    if n == name and l == side
                ]
            )
            for g in changes
        ]
        difference = sh.union_all(
            [old.difference(new.buffer(0.004)), new.difference(old.buffer(0.004))]
        )
        if difference.is_empty:
            continue
        box = rect(difference.bounds, 1.35)
        if spec.get("detail") == "context":
            # Show unchanged leads, plus the adjacent members of a moved group.
            region = sh.union_all([old, new]).buffer(2)
            group = [
                line
                for changeset in changes
                for _, side, _, a, b in changeset
                if side == l and (line := sh.LineString([a, b])).intersects(region)
            ]
            box = rect(sh.union_all(group).bounds, 1.4)
        if spec.get("focus") == name and spec.get("detail") == "start":
            x, y, u, _v = difference.bounds
            box = rect([x, y - 1, u, y + 2.3], 1.45)
        items.append({"net": name, "layer": l, "view": box})
        if spec.get("detail") == "context":
            items[-1]["context"] = True
    items.sort(key=lambda v: v["net"] != spec.get("focus"))
    require(items, "no visible changes")
    full = sh.union_all([sh.Polygon(p[0], p[1:]) for p in data["outline"]])
    return items, rect(full.bounds, 1.06)


def art(actual, change, data, color):
    """Native-coordinate SVG. Draw pad polygons, centre lines at actual width and holes."""

    def title(s):
        return "<title>" + escape(str(s)) + "</title>"

    out = [
        f'<path fill="#0c1c29" stroke="#405367" stroke-width=".075" fill-rule="evenodd" d="{path(data["outline"])}"/>'
    ]
    sides = []
    for layer in (0, 1):
        layer_svg = []
        for pad in data["pads"]:
            if layer not in pad["layers"]:
                continue
            label = pad["ref"] + "." + pad["pin"] + " " + pad["net"]
            layer_svg.append(
                f'<path d="{path(pad["shapes"])}" fill="#66584c" fill-rule="evenodd" stroke="#bd9e72" stroke-width=".035">{title(label)}</path>'
            )
        for line in sorted(actual["lines"], key=lambda r: signature(r) in change):
            n, x, y, u, v, l, w = line
            if l != layer:
                continue
            c = (
                color
                if signature(line) in change
                else ("#849cb0" if l == 0 else "#6986b0")
            )
            cls = "changed" if signature(line) in change else "normal"
            layer_svg.append(
                f'<path class="{cls}" d="M{num(x)},{num(y)} L{num(u)},{num(v)}" stroke="{c}" stroke-width="{num(w)}">{title(n)}</path>'
            )
        sides.append("".join(layer_svg))
        out.append(f'<g class="s{layer}">' + sides[-1] + "</g>")
    holes = []
    for n, x, y, d, h in actual["vias"]:
        holes.append(
            f'<circle cx="{num(x)}" cy="{num(y)}" r="{num(d / 2)}" fill="#dbbb7e">{title(n)}</circle>'
        )
        holes.append(
            f'<circle cx="{num(x)}" cy="{num(y)}" r="{num(h / 2)}" fill="#06101c"/>'
        )
    for pad in data["pads"]:
        w, h = pad["drill"]
        x, y = pad["xy"]
        if w and h:
            holes.append(
                f'<circle cx="{num(x)}" cy="{num(y)}" r="{num(min(w, h) / 2)}" fill="#06101c"/>'
            )
    out.extend(holes)
    return "".join(out)


def display(spec, parent):
    plan, paths, routes, changes, data = read_case(spec, parent)
    plan["windows"], plan["full"] = windows(spec, changes, data)
    drawing = [
        art(r, c, data, col)
        for r, c, col in zip(routes, changes, ("#ffad65", "#55efc6"))
    ]
    return plan, paths, drawing


def sheet(entries):
    """Compact static index of the same measured SVGs, without browser dependencies."""
    h = 100 + len(entries) * 370
    out = [
        f'<svg width="1200" height="{h}" viewBox="0 0 1200 {h}" xmlns="http://www.w3.org/2000/svg" font-family="Microsoft YaHei">',
        f'<rect width="1200" height="{h}" fill="#f2f5f6"/>',
        '<text x="35" y="45" font-weight="bold" fill="#092536" font-size="29">Claw5    /    跨板布线局部对照</text>',
        '<text x="1162" y="42" font-size="18" text-anchor="end" fill="#536878">相同布局与比例    ·    高亮改动线段</text>',
    ]
    labels = (
        ("原对照", "本轮候选")
        if entries[0][0]["windows"][0].get("context")
        else ("优化前", "优化后")
    )
    for col, caption in enumerate(labels):
        out.append(
            f'<text x="{36 + col * 574}" y="86" font-size="21" font-weight="bold" fill="{("#984819", "#007462")[col]}">{caption}</text>'
        )
    for index, (entry, _, images) in enumerate(entries):
        y = 100 + index * 370
        window = entry["windows"][0]
        x0, y0, w, _h0 = window["view"]
        for col, image in enumerate(images):
            x = 36 + col * 574
            key = f"p{index}_{col}"
            scale = 554 / w
            image = re.sub(
                '<g class="s' + str(1 - window["layer"]) + '">.*?</g>',
                "",
                image,
                flags=re.DOTALL,
            )
            out.append(
                f'<clipPath id="{key}"><rect x="{x}" y="{y}" width="554" height="310" rx="9"/></clipPath>'
                f'<g clip-path="url(#{key})"><rect x="{x}" y="{y}" width="554" height="310" fill="#0c1c29"/>'
                f'<g transform="translate({x},{y}) scale({scale}) translate({-x0},{-y0})" fill="none" stroke-linecap="round" stroke-linejoin="round">{image}</g></g>'
            )
        name = escape(entry["id"] + "   " + entry["name"])
        a, b = entry["stats"]
        if b["uniform_mm"] > a["uniform_mm"]:
            metric = f"三线等距覆盖   {a['uniform_mm']:.2f} → {b['uniform_mm']:.2f} mm"
        elif b["bends"] < a["bends"]:
            metric = f"整板折点   {a['bends']} → {b['bends']}"
        else:
            metric = f"伴行覆盖   {a['paired_mm']:.2f} → {b['paired_mm']:.2f} mm"
        out.append(
            f'<text x="36" y="{y + 342}" font-size="21" font-weight="bold" fill="#173349">{name}</text>'
            f'<text x="1162" y="{y + 342}" text-anchor="end" font-size="21" fill="#08624e">{metric}</text>'
        )
    return "".join(out) + "</svg>"


def relative_models(data):
    """Remove host directories from 3D references in the review archive only."""
    return re.sub(
        rb'(?i)(\(model\s+")(?:(?:[a-z]:)?[/\\])(?:[^"\r\n]*[/\\])?([^/\\\r\n"]+")',
        lambda m: m[1] + b"${KIPRJMOD}/" + m[2],
        data,
    )


def build(manifest, out, verify=False):
    specs = read(manifest)
    ids = [r["id"] for r in specs]
    require(
        ids
        and len(set(ids)) == len(ids)
        and all(re.fullmatch("[a-zA-Z0-9_-]+", v) for v in ids),
        "unsafe case ID",
    )
    entries = [display(spec, manifest.parent) for spec in specs]
    plans = [e[0] for e in entries]
    images = "".join(
        f'<g id="d{i}x{j}">{s}</g>'
        for i, (_, _, drawings) in enumerate(entries)
        for j, s in enumerate(drawings)
    )
    body = Path(__file__).with_suffix(".html").read_text(encoding="utf8")
    body = body.replace(
        "__CASES__",
        json.dumps(plans, ensure_ascii=False, allow_nan=False).replace("<", r"\u003c"),
    ).replace("__DRAWINGS__", images)
    files = {
        "index.html": body.encode("utf8"),
        "summary.json": json.dumps(plans, ensure_ascii=False, indent=2).encode("utf8"),
    }
    for i in range(0, len(plans), 3):
        files[f"panel-{1 + i // 3}.svg"] = sheet(entries[i : i + 3]).encode("utf8")
    projects = {}
    redirects = {}
    for plan, roots, _ in entries:
        for step, root in zip(("before", "after"), roots):
            for name in audit.FILES:
                original = root / "candidate" / name
                if original.exists():
                    key = plan["id"] + "/" + step + "/" + name
                    source = original.read_bytes()
                    data = (
                        relative_models(source)
                        if name.endswith(".kicad_pcb")
                        else source
                    )
                    if data != source:
                        redirects[key] = {
                            "source": sha256(source).hexdigest(),
                            "archive": sha256(data).hexdigest(),
                            "change": "3D path relative to project. Models not included.",
                        }
                    projects[key] = data
    if redirects:
        files["model-paths.json"] = json.dumps(redirects, indent=2).encode("utf8")
    archive = out / "Claw5-KiCad-comparisons.zip"
    if not verify:
        out.mkdir(parents=True)
        for name, data in files.items():
            (out / name).write_bytes(data)
        with ZipFile(archive, "x", ZIP_DEFLATED) as z:
            for name, data in {**files, **projects}.items():
                z.writestr(name, data)
    for name, data in files.items():
        require(data == (out / name).read_bytes(), "stale " + name)
    with ZipFile(archive) as z:
        require(
            sorted(z.namelist()) == sorted([*files, *projects]), "archive membership"
        )
        for name, data in {**files, **projects}.items():
            require(data == z.read(name), "archive differs " + name)
    print("REVIEW", ids, digest(archive))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("manifest", type=Path)
    cli.add_argument("out", type=Path)
    cli.add_argument("--verify", action="store_true")
    build(**vars(cli.parse_args()))
