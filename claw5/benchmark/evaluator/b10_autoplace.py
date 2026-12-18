"""B10 placement experiment. Only the stripped input, its locks and local libraries enter search."""

import argparse
import hashlib
import json
import math
import sys
import zipfile
from collections import Counter
from copy import deepcopy
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(HERE / "fresh_route"), str(ROOT / "scripts")]
import pcb_autoplace as ap
import pcb_intent
from electrical import identify, inspect, pad_rows
from lq14_board import designators, documents, pinmap, table
from pcb_autoplace import rect, require
from pcb_electrical import PlacementConflict, parse, plan
from pcb_fillet import curve

SOURCE = HERE.parent / "cases/LQ14F-B10"
FILE = Path("pcb/PCB.epcb2")
CONF = HERE.parent / "constraints/LQ14F-B10.placement.json"
RULE = HERE.parent / "constraints/LQ14F-B10.electrical.json"
MM = 0.0254


def points(path):
    if path[0] == "CIRCLE":
        _, x, y, r = path
        yield x - r, y - r
        yield x + r, y + r
        return
    if path[0] == "R":
        _, x, y, w, h, *_ = path
        yield x, y
        yield x + w, y - h
        return
    x, y, *tail = path
    yield x, y
    while tail:
        if tail[0] == "L":
            tail = tail[1:]
        if tail[0] == "ARC":
            _, angle, u, v, *tail = tail
            if abs(angle) <= 180:
                yield from curve((x, y), (u, v), angle).coords
            else:
                require(abs(angle) < 360, "unsupported silk arc")
                k = 0.5 / math.tan(math.radians(angle / 2))
                cx = (x + u) / 2 - (v - y) * k
                cy = (y + v) / 2 + (u - x) * k
                r = math.hypot(x - cx, y - cy)
                yield cx - r, cy - r
                yield cx + r, cy + r
            x, y = u, v
        else:
            x, y, *tail = tail
            yield x, y


def build(docs, cfg):
    rows = docs[-1][1]
    refs = designators(rows)
    pins = pinmap(rows)
    canvas = table(rows, "CANVAS")[0][1]
    links = {
        v["parentId"]: v["value"]
        for _, v in table(rows, "ATTR")
        if v["key"] == "Footprint"
    }
    lib = {h["uuid"]: r for h, r in docs if h["docType"] == "FOOTPRINT"}
    require(
        not any(
            table(rows, k) for k in ("LINE", "VIA", "ARC", "POUR", "POURED", "TEARDROP")
        ),
        "requires stripped input",
    )
    fixed = {}
    parts = {}
    pads = {}
    for uid, v in table(rows, "COMPONENT"):
        ref = refs[uid]
        require(v["layerId"] == 1, "top only")
        if v["locked"]:
            fixed[ref] = [
                round((v["x"] - canvas["originX"]) * MM, 6),
                round((v["y"] - canvas["originY"]) * MM, 6),
                v["angle"] % 360,
            ]
        fp = lib[links[uid]]
        c = table(fp, "CANVAS")[0][1]
        name = table(fp, "META")[0][1]["title"]

        def xy(x, y, c=c):
            return (x - c["originX"]) * MM, (y - c["originY"]) * MM

        lands = []
        bbox = []
        for _, pad in table(fp, "PAD"):
            x, y = xy(pad["centerX"], pad["centerY"])
            p = pad["defaultPad"]
            w, h = ap.rotate(p["width"] * MM, p["height"] * MM, pad["padAngle"] % 360)
            n = pins[ref].get(pad["num"], "")
            lands.append((n, x, y, abs(w), abs(h)))
            bbox.extend([(x - w / 2, y - h / 2), (x + w / 2, y + h / 2)])
        for _, poly in table(fp, "POLY"):
            if poly["layerId"] in (3, 13, 48):
                radius = poly["width"] / 2 if poly["layerId"] != 48 else 0
                for x, y in points(poly["path"]):
                    bbox.extend(
                        [xy(x - radius, y - radius), xy(x + radius, y + radius)]
                    )
        if ref.startswith("TP"):
            bbox.extend([(-2.73, -2.73), (2.73, 2.73)])
        if ref.startswith("Q"):
            bbox.extend([(-0.8, -1.55), (0.8, 1.55)])
        for _, hole in table(fp, "FILL"):
            if hole["layerId"] in (3, 13) or (
                name == "SOT_DPV" and hole["layerId"] in (49, 50, 51)
            ):
                paths = hole["path"]
                for path in paths if isinstance(paths[0], list) else [paths]:
                    bbox.extend(xy(x, y) for x, y in points(path))
            if hole["layerId"] == 12:
                _, x, y, r = hole["path"][0]
                bbox.extend([xy(x - r, y - r), xy(x + r, y + r)])
        xx, yy = zip(*bbox)
        kind = next(
            (
                role
                for prefix, role in [
                    ("LED", "led"),
                    ("USB", "connector"),
                    ("CN", "connector"),
                    ("C", "capacitor"),
                    ("R", "resistor"),
                    ("K", "relay"),
                    ("Q", "transistor"),
                    ("D", "diode"),
                    ("L", "inductor"),
                    ("U", "ic"),
                ]
                if ref.startswith(prefix)
            ),
            "other",
        )
        if name.startswith(("CRYSTAL-", "FC-135")):
            kind = "crystal"
        parts[ref] = {
            "kind": kind,
            "footprint": name,
            "box": [min(xx), min(yy), max(xx), max(yy)],
            "pads": [a[:3] for a in lands],
        }
        pads[ref] = lands
    require(set(fixed) == set(cfg["locks"]), "lock drift")
    spec = json.loads((HERE.parent / "constraints/LQ14F.json").read_bytes())
    for r, (x, y, a) in spec["fixed_mm_deg"].items():
        require(
            math.dist(fixed[r][:2], (x, y)) < 0.001 and (a is None or fixed[r][2] == a),
            "fixed " + r,
        )
    model = {
        "format": ap.SCHEMA,
        "units": "mm",
        "size": spec["outline_mm"][:2],
        "gap": cfg["gap"],
        "edge": cfg["edge"],
        "step": cfg["step"],
        "angles": [0, 90, 180, 270],
        "parts": parts,
        "fixed": fixed,
        "weights": {},
    }
    for n in {n for p in pins.values() for n in p.values()}:
        if n.startswith(("CIN_", "COUT_", "USB_D")):
            model["weights"][n] = 4
    return model, pads, pins


def role_groups(parts, pins):
    def take(kind, *ns):
        matches = [
            r
            for r, f in parts.items()
            if f["kind"] == kind and set(ns) <= set(pins[r].values())
        ]
        require(len(matches) == 1, "ambiguous " + kind + str(ns))
        return matches[0]

    channels = []
    for i in range(1, 5):
        k = take("relay", f"OC{i}A", f"OC{i}B")
        cn = take("connector", f"OC{i}A", f"OC{i}B")
        u = take("ic", f"IO_CTRL{i}", "0")
        coil = pins[k]["2"]
        base = pins[u]["4"]
        channels.append(
            {
                "output": cn,
                "relay": k,
                "driver": u,
                "clamp": take("diode", coil, "LOAD"),
                "switch": take("transistor", base, coil),
                "input_r": take("resistor", pins[u]["1"], "VDD"),
                "bias": take("resistor", base, "LOAD"),
                "pull": take("resistor", base, "0"),
            }
        )
    for key in channels[0]:
        require(
            len({parts[g[key]]["footprint"].lower() for g in channels}) == 1,
            "channel signature",
        )
    return channels


def bank(m, groups, cfg, pitch):
    template = cfg["relay_unit"]
    x = m["size"][0] - cfg["terminal_inset"]
    for j, g in enumerate(groups):
        y = m["size"][1] / 2 + (j - 1.5) * pitch
        for role, ref in g.items():
            dx, dy, a = template[role]
            m["fixed"][ref] = [x + dx, y + dy, a]
    for j, r in enumerate(sorted(r for r in m["parts"] if r.startswith("USB"))):
        y = m["size"][1] / 2 + (j - 0.5) * cfg["usb_pitch"]
        m["fixed"][r] = [cfg["usb_inset"], y, 270]
        nets = {n for n, _, _ in m["parts"][r]["pads"] if n}
        for sign, name in [(1, "DN"), (-1, "DP")]:
            target = "USB_" + name + str(j + 1)
            matches = [
                ref
                for ref, f in m["parts"].items()
                if f["kind"] == "resistor"
                and target in {t[0] for t in f["pads"]}
                and nets.intersection(t[0] for t in f["pads"])
            ]
            require(len(matches) == 1, "USB series link " + target)
            m["fixed"][matches[0]] = [cfg["usb_inset"] + 5.5, y + sign * 1.25, 0]
    return m


def crystal_candidates(m, pads, pins, rules, cfg):
    """Enumerate relative poses at the actual two MCU port pairs, before filling the board."""
    a, b = rules["rules"]
    require([a["id"], b["id"]] == ["LXTAL", "HXTAL"], "B10 clock roles")
    anchor = a["anchor"]
    ports = {n: (x, y) for n, x, y in ap.padxy(m["parts"][anchor], m["fixed"][anchor])}
    mid = sum(ports[n][0] for n in a["nets"] + b["nets"]) / 4
    edge = min(ports[n][1] for n in a["nets"] + b["nets"])
    out = []
    for dx in cfg["clock_split"]:
        for dy in cfg["clock_depth"]:
            for shift in cfg["clock_shift"]:
                x = mid + shift
                y = edge - dy
                # Rotate the narrow low-speed group. Keep both signal ends facing their crystal.
                poses = {
                    a["crystal"]: [x - dx - 2.5, y, 90],
                    a["loads"][0]: [x - dx, y + 2.25, 270],
                    a["loads"][1]: [x - dx, y - 2.25, 90],
                    b["crystal"]: [x + dx, y - 2.4, 180],
                    b["feedback"]: [x + dx, y + 1, 0],
                    b["loads"][0]: [x + dx - 4.25, y + 1, 0],
                    b["loads"][1]: [x + dx + 4.25, y + 1, 180],
                }
                fixed = {**m["fixed"], **poses}
                rows = []
                for r, (u, v, angle) in fixed.items():
                    for n, px, py, w, h in pads[r]:
                        ox, oy = ap.rotate(px, py, angle)
                        if angle % 180:
                            w, h = h, w
                        rows.append((r, n, u + ox, v + oy, w, h))
                try:
                    ap.audit(
                        dict(
                            m, parts={r: m["parts"][r] for r in fixed}, fixed=m["fixed"]
                        ),
                        fixed,
                    )
                    zones = plan(rules, pins, rows)
                except (PlacementConflict, ValueError):
                    continue
                score = sum(sum(z["span_mm"].values()) for z in zones)
                out.append((score, poses, zones))
    require(out, "no feasible crystal pattern")
    return sorted(out, key=lambda x: x[0])


def isolation_inputs(docs):
    """Read footprint-local hole flags and silk strokes only, never placed coordinates."""
    board = docs[-1][1]
    refs = designators(board)
    library = {h["uuid"]: r for h, r in docs if h["docType"] == "FOOTPRINT"}
    result = {}
    for _, v in table(board, "ATTR"):
        if v["key"] != "Footprint":
            continue
        fp = library[v["value"]]
        c = table(fp, "CANVAS")[0][1]
        holes = [bool(p["hole"]) for _, p in table(fp, "PAD")]
        strokes = []
        for _, p in table(fp, "POLY"):
            if p["layerId"] == 3:
                strokes.append(
                    (
                        p["width"] * MM / 2,
                        [
                            ((x - c["originX"]) * MM, (y - c["originY"]) * MM)
                            for x, y in points(p["path"])
                        ],
                    )
                )
        result[refs[v["parentId"]]] = (holes, strokes)
    return result


def isolation_plan(m, pads, poses, pins, rules, library, fence):
    import shapely as sh
    from pcb_crystal_place import probe

    rows, through, silk = [], [], []
    members = {
        p for r in rules["rules"] for p in [r["crystal"], r["feedback"], *r["loads"]]
    }
    for ref, (x, y, angle) in poses.items():
        holes, strokes = library[ref]
        for hole, (n, u, v, w, h) in zip(holes, pads[ref], strict=True):
            dx, dy = ap.rotate(u, v, angle)
            if angle % 180:
                w, h = h, w
            rows.append((ref, n, x + dx, y + dy, w, h))
            if hole and n != rules["ground"]:
                through.append(
                    sh.box(
                        x + dx - w / 2, y + dy - h / 2, x + dx + w / 2, y + dy + h / 2
                    )
                )
        if ref in members:
            for radius, pts in strokes:
                line = [ap.rotate(u, v, angle) for u, v in pts]
                silk.append(
                    sh.LineString([(x + u, y + v) for u, v in line]).buffer(radius)
                )
    zones = plan(rules, pins, rows)
    return zones, probe(
        zones, (0, 0, *m["size"]), rows, through, sh.union_all(silk), fence
    )


def preflight_clocks(m, pads, pins, rules, library, fence, clocks):
    from pcb_crystal_patterns import variants

    options, failed = [], Counter()
    for _, poses, zones in clocks:
        for local in variants(poses, zones, rules, m["step"] / 2):
            fixed = {**m["fixed"], **local}
            try:
                ap.audit(dict(m, parts={r: m["parts"][r] for r in fixed}), fixed)
                rebuilt, check = isolation_plan(
                    m, pads, fixed, pins, rules, library, fence
                )
                options.append((check["cost"], local, rebuilt, check))
            except ValueError as exc:
                failed[str(exc)] += 1
    require(options, "no feasible fence " + str(failed))
    options.sort(key=lambda x: x[0])
    return options, failed


def make_model(m, groups, pitch, clock, cfg, pins):
    mm = bank(deepcopy(m), groups, cfg, pitch)
    _, poses, zones = clock[:3]
    mm["fixed"].update(poses)
    ap.audit(
        dict(mm, parts={r: mm["parts"][r] for r in mm["fixed"]}, fixed=m["fixed"]),
        mm["fixed"],
    )
    mm["reserved"] = [list(b) for z in zones for b in z["boxes"]]
    if len(clock) > 3:
        mm["reserved"].extend(clock[3]["reserved"])
    # Keep miscellaneous parts out of the relay channels and USB entry slots.
    mm["reserved"].extend([[56.3, 7, 100, 51.5], [0, 17, 5, 27], [0, 33, 5, 43]])
    leds = []
    for led, r in ap.topology(m["parts"])["pairs"]:
        shared = set(pins[led].values()) & set(pins["U17"].values()) - {"GND", "VDD"}
        if shared:
            pin = next(int(k) for k, n in pins["U17"].items() if n in shared)
            leds.append((pin, led, r))
    require(len(leds) == 3, "LED signal cluster")
    array = {}
    for j, (_, led, r) in enumerate(sorted(leds)):
        x = 2.55 * (j - 1)
        array[led] = (x, 0, 90)
        array[r] = (x, 4.35, 270 if pins[r]["1"] == "VDD" else 90)
    mm["patterns"] = [{"id": "status", "members": array, "angles": [0, 90, 180, 270]}]
    return mm


def dump(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def export(raw, rows, m, poses, path):
    refs = designators(rows)
    c = table(rows, "CANVAS")[0][1]
    out = []
    for h, b in rows:
        if h["type"] in ("COMPONENT", "ATTR"):
            r = refs[h["id"] if h["type"] == "COMPONENT" else b["parentId"]]
            if r not in m["fixed"]:
                x, y, a = poses[r]
                if h["type"] == "COMPONENT":
                    b = dict(b, angle=a)
                else:
                    a = 0
                    if b["key"] == "Designator":
                        # Provisional designator. Final fabrication silk requires a separate pass.
                        box = rect(m["parts"][r], poses[r])
                        x, y = box[0], box[3] + 0.12
                    b = dict(b, angle=a)
                b = dict(
                    b,
                    x=round(c["originX"] + x / MM, 6),
                    y=round(c["originY"] + y / MM, 6),
                )
        out.append(dump(h) + "||" + dump(b))
    i = raw.rindex('{"type":"DOCHEAD"')
    text = raw[:i] + raw[i:].splitlines()[0].removesuffix("|") + "|\n" + "|\n".join(out)
    path.parent.mkdir(parents=True)
    path.write_bytes(text.encode())
    verify(path, rows, poses)


def verify(path, original, poses):
    rows = documents(path.read_text(encoding="utf-8-sig"))[-1][1]
    require(pinmap(rows) == pinmap(original), "netlist drift")
    refs = designators(rows)
    original_refs = designators(original)
    orig = {original_refs[k]: b for k, b in table(original, "COMPONENT")}
    c = table(rows, "CANVAS")[0][1]
    require(set(refs.values()) == set(poses) and len(poses) == 125, "lost parts")
    for uid, v in table(rows, "COMPONENT"):
        r = refs[uid]
        x, y, a = poses[r]
        require(
            v["layerId"] == 1
            and v["locked"] == orig[r]["locked"]
            and v["angle"] % 360 == a
            and math.dist(
                [x, y], [(v["x"] - c["originX"]) * MM, (v["y"] - c["originY"]) * MM]
            )
            < 0.00001,
            "pose drift " + r,
        )
    require(
        [b["path"] for _, b in table(rows, "POLY") if b["layerId"] == 11]
        == [b["path"] for _, b in table(original, "POLY") if b["layerId"] == 11],
        "outline drift",
    )
    return inspect(path, RULE, True)


def native(dest, original, poses):
    from b10_ground.experiment import cli, invoke_ready

    project = dest.resolve() / "project"
    board = project / FILE
    receipts = {}
    uid = documents(board.read_text(encoding="utf8"))[-1][0]["uuid"]
    for phase in ("save", "reopen"):
        script = dest / (phase + ".js")
        script.write_text(
            """const id="""
            + dump(uid)
            + """;
const tab=await eda.dmt_EditorControl.openDocument(id);
const ready=await eda.dmt_EditorControl.waitForDocumentReady(tab||id,15000);
if(!ready||ready.ok===false)return {clawDocumentPending:true};
const count=(await eda.pcb_PrimitiveComponent.getAll()).length;
if(count!==125)throw Error("component count");
"""
            + (
                "if(!(await eda.pcb_Document.save()))throw Error('save');"
                if phase == "save"
                else ""
            )
            + """
const drc=await eda.pcb_Drc.checkDetailed();
const ratlines=await eda.pcb_Document.getRatlines({limit:1000});
const netlist=await eda.pcb_Net.getNetlist('JLCEDA');
return {drc,ratlines,netlist,count};""",
            encoding="utf8",
        )
        sid = cli(
            "open", "--path", str(next(project.glob("*.eprj3"))), "--headless", "true"
        )["sessionId"]
        try:
            # On a cold start an editor may accept CLI requests before the
            # headless renderer can service its document queue.
            import time
            time.sleep(9)
            resp = invoke_ready(sid, script)
        finally:
            cli("session", "close", "--session", sid)
        (dest / (phase + ".json")).write_text(dump(resp), encoding="utf8")
        pn = {
            v["props"]["Designator"]: {k: i["net"] for k, i in v["pinInfoMap"].items()}
            for v in json.loads(resp["netlist"])["components"].values()
        }
        require(pn == pinmap(original), "native network change")
        verify(board, original, poses)
        rats = resp["ratlines"]
        drc = resp["drc"]
        require(
            not rats["hasMore"] and rats["total"] == len(rats["items"]),
            "truncated airwires",
        )
        require(
            not drc["failedItems"] and len(drc["violations"]) == drc["totalCount"],
            "truncated DRC",
        )
        counts = Counter(v["errorType"] for v in drc["violations"])
        receipts[phase] = {
            "sha256": sha(board),
            "count": resp["count"],
            "drc": drc["totalCount"],
            "state": drc["state"],
            "ratlines": rats["total"],
            "by_type": dict(counts),
        }
        print(phase, receipts[phase], flush=True)
    require(receipts["save"] == receipts["reopen"], "native results changed")
    return receipts


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def preview(dest):
    """Draw envelopes and pad extents from the actual exported board, in millimetres."""
    from xml.sax.saxutils import escape

    m = json.loads((dest / "geometry.json").read_bytes())
    report = json.loads((dest / "placement.json").read_bytes())
    pcb = dest / "project" / FILE
    require(sha(pcb) == report["board"], "preview board changed")
    poses = report["candidates"][report["selected"]]["parts"]
    w, h = m["size"]
    svg = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="1620" height="1110" viewBox="-4 -8 108 74" font-family="Segoe UI,Arial,sans-serif">',
        "<title>Claw5 · LQ14F B10 · placement only</title>",
        '<rect x="-4" y="-8" width="108" height="74" fill="#091820"/>',
        '<text x="0" y="-3.1" fill="#f0f5ed" font-size="2.15" font-weight="600">CLAW5   /   B10     ·     Placement  01</text>',
        '<text x="100" y="-3.1" text-anchor="end" fill="#f1c37c" font-size="1.26">100 × 60 mm     /     TOP     /     UNROUTED</text>',
        f'<rect width="{w}" height="{h}" rx="3" stroke="#77aaa0" stroke-width=".12" fill="#16383d"/>',
    ]
    for zone in report["electrical"]["zones"]:
        pts = " ".join(f"{x:.4f},{h - y:.4f}" for x, y in zone["area"])
        svg.append(
            f'<polygon points="{pts}" fill="#24625e" stroke="#6df5c6" stroke-width=".14" stroke-dasharray=".46 .26"><title>{escape(zone["id"])}</title></polygon>'
        )
    labels = []
    for r, pose in poses.items():
        part = m["parts"][r]
        l, b, u, t = rect(part, pose)
        a, d = u - l, t - b
        lock = r in m["fixed"]
        color = "#84b4ff" if lock else "#95beb6"
        body = "#183450" if lock else "#10242f"
        svg.append(
            f'<rect x="{l:.4f}" y="{h - t:.4f}" width="{a:.4f}" height="{d:.4f}" rx=".12" fill="{body}" stroke="{color}" stroke-width=".072"><title>{escape(r + " · " + part["footprint"])}</title></rect>'
        )
        size = min(1.46, min(a, d) * 0.55, max(a, d) / (len(r) * 0.8 + 0.5))
        labels.append(
            f'<text transform="translate({(l + u) / 2:.4f} {h - (b + t) / 2:.4f}) rotate({-90 if d > a * 1.25 else 0})" y="{size * 0.35:.4f}" font-size="{size:.4f}" stroke-width="{0.27 * size:.4f}">{escape(r)}</text>'
        )
    for r, net, x, y, dx, dy in pad_rows(documents(pcb.read_text(encoding="utf8"))):
        if r.startswith("TP"):
            svg.append(f'<circle cx="{x}" cy="{h - y}" r="{dx / 2}" fill="#091820"/>')
        else:
            svg.append(
                f'<rect x="{x - dx / 2:.4f}" y="{h - y - dy / 2:.4f}" width="{dx:.4f}" height="{dy:.4f}" rx=".06" fill="#e1b375"><title>{escape(r + " · " + net)}</title></rect>'
            )
    svg.append(
        '<g text-anchor="middle" fill="#fffdf1" font-weight="600" paint-order="stroke" stroke="#10242f" stroke-linejoin="round">'
    )
    svg.extend(labels)
    svg.append(
        '</g><g font-size="1.14"><text x="0" y="63.5" fill="#84b4ff">10 locked</text><text x="12" y="63.5" fill="#b8d8d2">115 placed</text><text x="25" y="63.5" fill="#6df5c6">Clock reservations</text><text x="100" y="63.5" text-anchor="end" fill="#9fbcbf">Envelope and pad bounds   /   Labels for review only</text></g></svg>'
    )
    if "regions" in report:
        svg[3] = svg[3].replace("Placement  01", "Placement  02")
    (dest / "placement.svg").write_text("\n".join(svg), encoding="utf8")


def usb_probe(pads, poses, zones, routing):
    """Attempt the same two top-side matched paths for every placement, without adding copper."""
    import shapely as sh
    from pcb_pair import pair

    lands = []
    for ref, (x, y, a) in poses.items():
        for n, u, v, w, h in pads[ref]:
            dx, dy = ap.rotate(u, v, a)
            if a % 180:
                w, h = h, w
            lands.append((n, x + dx, y + dy, w, h))
    paths = {}
    report = []
    for group in routing["match_groups"]:
        names = group["nets"]
        widths = {
            routing["widths_mil"].get(n, routing["default_width_mil"]) * MM
            for n in names
        }
        require(len(widths) == 1, "pair widths")
        width = widths.pop()
        ports = sorted([p for p in lands if p[0] in names], key=lambda p: p[1])
        start = sorted(ports[:2], key=lambda p: p[2])
        end = ports[2:]
        obstacles = sh.union_all(
            [
                sh.box(x - w / 2, y - h / 2, x + w / 2, y + h / 2)
                for n, x, y, w, h in lands
                if n not in names
            ]
            + [sh.LineString(chain).buffer(width / 2) for chain in paths.values()]
            + [sh.Polygon(z["area"]) for z in zones]
        )
        try:
            require(
                len(ports) == 4 and [a[0] for a in start] == [b[0] for b in end],
                "port order",
            )
            wires = pair(
                [p[1:] for p in start], [p[1:] for p in end], obstacles, width=width
            )
            lengths = [sh.LineString(chain).length for chain in wires]
            require(
                abs(lengths[0] - lengths[1]) <= group["max_skew_mil"] * MM,
                "length tolerance",
            )
            require(
                all(
                    0.4 <= x <= 99.6 and 0.4 <= y <= 59.6
                    for chain in wires
                    for x, y in chain
                ),
                "edge",
            )
            paths.update({p[0]: chain for p, chain in zip(start, wires)})
            report.append({"nets": names, "lengths_mm": lengths})
        except ValueError as e:
            report.append({"nets": names, "blocked": str(e)})
    return {"pairs": report, "paths": paths, "passed": len(paths) // 2}


def shift_usb(mm, centres):
    require(
        len(centres) == 2
        and all(math.isfinite(c) and 5 <= c <= mm["size"][1] - 5 for c in centres),
        "USB placement options",
    )
    for j, centre in enumerate(centres, 1):
        ref = "USB" + str(j)
        delta = centre - mm["fixed"][ref][1]
        ns = {"USB_DN" + str(j), "USB_DP" + str(j)}
        for r, pose in mm["fixed"].items():
            if r == ref or (
                mm["parts"][r]["kind"] == "resistor"
                and any(n in ns for n, _, _ in mm["parts"][r]["pads"])
            ):
                pose[1] += delta
        mm["reserved"][j - 3] = [0, centre - 5, 5, centre + 5]


def reserve_paths(model, paths):
    from itertools import pairwise

    for path in paths.values():
        for (x, y), (u, v) in pairwise(path):
            count = math.ceil(min(abs(x - u), abs(y - v))) or 1
            for i in range(count):
                a, b = x + (u - x) * i / count, y + (v - y) * i / count
                c, d = x + (u - x) * (i + 1) / count, y + (v - y) * (i + 1) / count
                model["reserved"].append(
                    [
                        min(a, c) - 0.12,
                        min(b, d) - 0.12,
                        max(a, c) + 0.12,
                        max(b, d) + 0.12,
                    ]
                )


def regional(model, pads, clock, routing, contract, profile, j, style, weighted):
    import pcb_regions as reg

    centres = profile["usb_centres"][j]
    shift_usb(model, centres)
    poses, global_plan = reg.floorplan(model, profile, contract, weighted)
    model["fixed"].update(poses)
    trial = usb_probe(pads, model["fixed"], clock[2], routing)
    reserve_paths(model, trial["paths"])
    policy = reg.Local(model, profile, weighted)
    result = ap.solve(model, j + 1, style, policy=policy)
    reg.polish(model, result, policy)
    result["floorplan"] = global_plan
    result["usb_centres"] = centres
    result["probe"] = usb_probe(pads, result["parts"], clock[2], routing)
    result["metrics"] = reg.measure(model, result["parts"], profile)
    result["cost"] = reg.cost(result, style)
    return result


def design_brief(model, pins, cfgfile, rules, regions):
    from co_plan import grouping
    routing = HERE.parent / "constraints/LQ14F-B10-routing.json"
    contract, _ = grouping(SOURCE / FILE, rules, json.loads(routing.read_bytes()))
    hashes = {k: sha(p) for k,p in (("source", SOURCE/FILE), ("rules", RULE),
              ("placement", cfgfile), ("regions", regions), ("routing", routing))}
    return pcb_intent.brief(model, hashes,
        {r: [[str(k),n] for k,n in names.items()] for r,names in pins.items()},
        {n: row["kind"] for n,row in contract["nets"].items()})


def run(
    dest,
    cfgfile,
    check,
    style=True,
    regions=None,
    weighted=True,
    keep_usb=False,
    fence=None,
    clock_rank=0,
    single_pass=False,
    *, ai=False, plan_file=None, brief_only=False,
):
    require(
        sha(SOURCE / FILE)
        == "dc41162d71408e0f20d4f413e051df8747efe96a7fd386a43185fe5c8be5cdf8",
        "input drift",
    )
    cfg = json.loads(cfgfile.read_bytes())
    require(
        cfg["format"] == "claw5.b10-placement/v1" and cfg["units"] == "mm", "profile"
    )
    raw = (SOURCE / FILE).read_text(encoding="utf-8-sig")
    docs = documents(raw)
    original = docs[-1][1]
    m, pads, pins = build(docs, cfg)
    rules = parse(RULE.read_bytes())
    require(
        all(
            any(all(r[k] == v for k, v in group.items()) for r in rules["rules"])
            for group in identify(docs)
        ),
        "role mismatch",
    )
    intent = None
    if ai or plan_file or brief_only:
        require(single_pass and regions and weighted and not keep_usb, "intent requires weighted single pass")
        require(not dest.exists(), "select a fresh output")
        intent = pcb_intent.decide(design_brief(m, pins, cfgfile, rules, regions),
                                   dest, plan=plan_file, ai=ai, brief_only=brief_only)
        if brief_only:
            return
        pcb_intent.weights(m, intent)
    groups = role_groups(m["parts"], pins)
    clocks = crystal_candidates(m, pads, pins, rules, cfg)
    if not intent:
        dest.mkdir(parents=True)
    if fence:
        require(regions is not None, "fence requires regional search")
        library = isolation_inputs(docs)
        spec = json.loads(fence.read_bytes())
        clocks, rejected = preflight_clocks(m, pads, pins, rules, library, spec, clocks)
        require(0 <= clock_rank < len(clocks), "no such clock option")
        (dest / "clock-search.json").write_text(
            dump(
                {
                    "rejected": rejected,
                    "options": [{"parts": c[1], "probe": c[3]} for c in clocks],
                }
            ),
            encoding="utf8",
        )
        print(
            "clock candidates",
            len(clocks),
            "rank",
            clock_rank,
            clocks[clock_rank][1],
            flush=True,
        )
    else:
        require(clock_rank == 0, "clock rank requires preflight")
    if regions:
        from co_plan import grouping

        profile = json.loads(regions.read_bytes())
        routing_file = HERE.parent / "constraints/LQ14F-B10-routing.json"
        routing = json.loads(routing_file.read_bytes())
        contract, _ = grouping(SOURCE / FILE, rules, routing)
        (dest / "modules.json").write_text(dump(contract), encoding="utf8")
        require(len(profile["usb_centres"]) == len(cfg["relay_pitch"]), "domain count")
        if keep_usb:
            centres = [m["size"][1] / 2 + s * cfg["usb_pitch"] / 2 for s in (-1, 1)]
            profile["usb_centres"] = [centres] * len(cfg["relay_pitch"])
            profile["domains"]["U20"] = [
                [x1, centres[1] - 3, x2, centres[1] + 4, step]
                for x1, _, x2, _, step in profile["domains"]["U20"]
            ]
    results = []
    failed = []
    # A legal local shield may block an entire connector domain. If all
    # global searches fail, try the next ranked local option from scratch.
    pitches = cfg["relay_pitch"]
    attempts = range(clock_rank, len(clocks)) if fence else [0]
    # Use the centre of the configured mechanical range before any trial.
    choices = list(enumerate(pitches))
    if single_pass:
        attempts = [clock_rank]
        choices = [sorted(choices, key=lambda entry: entry[1])[len(choices) // 2]]
    for rank, j, pitch in ((k, j, p) for k in attempts for j, p in choices):
        if not j and results:
            break
        clock_rank = rank
        clock = clocks[rank]
        try:
            model = make_model(m, groups, pitch, clock, cfg, pins)
            result = (
                regional(
                    model,
                    pads,
                    clock,
                    routing,
                    contract,
                    profile,
                    j,
                    style,
                    weighted,
                )
                if regions
                else ap.solve(model, j + 1, style)
            )
            ap.audit(m, result["parts"])
            if fence:
                _, full = isolation_plan(
                    m, pads, result["parts"], pins, rules, library, spec
                )
                require(full["lanes"] == clock[3]["lanes"], "blocked bottom reference")
                result["isolation_plan"] = full
            result["pitch"] = pitch
            results.append(result)
            print(
                pitch,
                {k: v for k, v in result["metrics"].items() if not isinstance(v, dict)},
                result.get("probe", {}).get("passed"),
                flush=True,
            )
        except ValueError as err:
            failed.append([pitch, str(err)] if not fence else [rank, pitch, str(err)])
            print(pitch, err, flush=True)
    require(results, "no valid board")
    if regions:
        results.sort(key=lambda r: (-r["probe"]["passed"], r["cost"]))
    else:
        results.sort(key=lambda r: ap.cost(r["metrics"], style))
    poses = results[0]["parts"]
    board = dest / "project" / FILE
    export(raw, original, m, poses, board)
    project = next(SOURCE.glob("*.eprj3"))
    (dest / "project" / project.name).write_bytes(project.read_bytes())
    if intent:
        (dest / "pre-native.json").write_text(dump(dict(board=sha(board),
            poses=poses, plan=intent["plan_sha256"])), encoding="utf8")
    receipts = native(dest, original, poses) if check else None
    electrical = verify(board, original, poses)
    report = {
        "format": ap.SCHEMA,
        "units": "mm",
        "source": sha(SOURCE / FILE),
        "board": sha(board),
        "config": sha(cfgfile),
        "locks": sorted(m["fixed"]),
        "assigned": len(poses) - len(m["fixed"]),
        "channels": groups,
        "crystal_options": len(clocks),
        "candidates": results,
        "selected": 0,
        "electrical": electrical,
        "native": receipts,
        "status": "UNROUTED",
        "production_approved": False,
    }
    if single_pass:
        report["single_pass"] = True
    if intent:
        report["intent"] = {n: sha(dest/n) for n in ("brief.json","design_plan.json","intent.json")}
    if regions:
        report.update(
            algorithm="claw5.autoplace/v2",
            regions=sha(regions),
            routing=sha(routing_file),
            failed=failed,
            keep_usb=keep_usb,
            module_contract=sha(dest / "modules.json"),
            weighted=weighted,
        )
        require(
            usb_probe(pads, poses, electrical["zones"], routing) == results[0]["probe"],
            "probe drift",
        )
    if fence:
        report["crystal_preflight"] = {
            "profile": sha(fence),
            "rank": clock_rank,
            "search": sha(dest / "clock-search.json"),
            "status": "PLANNED",
        }
    (dest / "placement.json").write_text(json.dumps(report, indent=2), encoding="utf8")
    (dest / "geometry.json").write_text(dump(m), encoding="utf8")
    preview(dest)
    with zipfile.ZipFile(
        dest / "B10-placement.zip", "x", compression=zipfile.ZIP_DEFLATED
    ) as z:
        for f in [Path(project.name), FILE]:
            z.write(dest / "project" / f, f.as_posix())
    if receipts:
        require(
            not set(receipts["reopen"]["by_type"]) - {"No Connection"},
            "native placement violations",
        )
    return report


def single_route(dest, name, fence):
    """Exactly one global solve. A rejected, nearly closed grid may get one local repair."""
    import subprocess

    command = [
        sys.executable,
        "-B",
        HERE / "fresh_route/pipeline.py",
        name,
        "--placement",
        dest.name,
        "--electrical",
        RULE,
        "--crystal-fence",
        fence,
        "--return-aware",
        "--co-plan",
        "early" if (dest / "intent.json").is_file() else "staged",
        "--rounds",
        "1",
        "--seeds",
        "246",
        "--via-cost",
        "2240",
        "--congestion-ramp",
        "50",
        "--module-contract",
        dest / "modules.json",
    ]
    first = subprocess.run(command, cwd=ROOT, check=False)
    route = dest.parent / name
    records = list(route.glob("runY*.json"))
    if first.returncode != 2 or len(records) != 1:
        return first.returncode
    if json.loads(records[0].read_bytes())["status"] != 1:
        return first.returncode
    stop = json.loads((route / "stop.json").read_bytes())
    if stop["runs"][-1].get("error") != "fresh returned 1":
        return first.returncode
    # Never reseed. Only use the conflict set of the verified checkpoint.
    command[3] = name + "-local"
    return subprocess.run(
        [*command, "--continue-grid", name], cwd=ROOT, check=False
    ).returncode


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("out", type=Path)
    cli.add_argument("--profile", type=Path, default=CONF)
    cli.add_argument("--regions", type=Path, help="enable v2 global and local search")
    cli.add_argument(
        "--crystal-fence", type=Path, help="probe ground shield space during placement"
    )
    cli.add_argument(
        "--clock-rank",
        type=int,
        default=0,
        help="alternative preflight rank, zero-based",
    )
    cli.add_argument(
        "--keep-usb",
        action="store_true",
        help="retain original configured USB positions and order for comparison",
    )
    cli.add_argument(
        "--uniform",
        action="store_true",
        help="equal region link weights for the v2 control",
    )
    cli.add_argument(
        "--no-style", action="store_true", help="disable alignment bonuses"
    )
    cli.add_argument(
        "--native",
        action="store_true",
        help="save and reopen a new local EasyEDA Pro work copy",
    )
    cli.add_argument(
        "--single-pass", action="store_true", help="solve once at the median pitch"
    )
    cli.add_argument(
        "--route-to",
        help="single-pass native placement and routing into a new sibling batch",
    )
    pcb_intent.options(cli)
    args = cli.parse_args()
    if args.brief_only and args.route_to:
        cli.error("brief only cannot route")
    if args.ai or args.plan or args.brief_only:
        args.single_pass = True
        args.regions = args.regions or HERE.parent / "constraints/LQ14F-B10.regions.json"
    if args.route_to is not None:
        import re

        dest = args.out.resolve()
        if (
            dest.parent != (HERE.parent / "results/LQ14F").resolve()
            or not all(
                re.fullmatch("[A-Za-z0-9_-]+", key)
                for key in (dest.name, args.route_to)
            )
            or any(
                dest.name == key or (dest.parent / key).exists()
                for key in (args.route_to, args.route_to + "-local")
            )
        ):
            cli.error("provide new, distinct placement and routing batches under LQ14F")
        args.single_pass = args.native = True
        args.regions = (
            args.regions or HERE.parent / "constraints/LQ14F-B10.regions.json"
        )
    if (args.clock_rank and not args.crystal_fence) or (
        args.crystal_fence and not args.regions
    ):
        cli.error("clock rank requires --crystal-fence and --regions")
    if (args.uniform or args.keep_usb) and not args.regions:
        cli.error("--uniform and --keep-usb require --regions")
    run(
        args.out.resolve(),
        args.profile,
        args.native,
        not args.no_style,
        args.regions,
        not args.uniform,
        args.keep_usb,
        args.crystal_fence,
        args.clock_rank,
        args.single_pass,
        ai=args.ai, plan_file=args.plan, brief_only=args.brief_only,
    )
    if args.route_to:
        fence = (
            args.crystal_fence or HERE.parent / "constraints/LQ14F-B10-fence-alt.json"
        )
        rc = single_route(dest, args.route_to, fence.resolve())
        if args.ai:
            proof = {"status":"ROUTE_FINISHED" if not rc else "BLOCKED", "runs":[]}
            for name in (args.route_to, args.route_to+"-local"):
                stop = dest.parent/name/"stop.json"
                if stop.is_file():
                    record = json.loads(stop.read_bytes())
                    proof["runs"].append({key:record.get(key) for key in ("state","budget","production_approved")})
            pcb_intent.review(dest, proof)
        raise SystemExit(rc)
