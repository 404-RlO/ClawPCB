"""Convert only the pinned LQ16 exercises into board-level KiCad test fixtures."""

import base64
import gzip
import json
import sqlite3

# Explicitly transcribed from the oscillator sheet's pin locations and NET labels.
# This training circuit leaves unrelated MCU pins open. It is not a core board.
OSC = {
    "U1": {
        "3": "OSC32-IN",
        "4": "OSC32-OUT",
        "7": "OSC-IN",
        "8": "OSC-OUT",
        "10": "XTAL",
    },
    "X1": {"1": "OSC32-OUT", "2": "OSC32-IN"},
    "X4": {"1": "OSC-OUT", "2": "GND", "3": "OSC-IN", "4": "GND"},
    "X3": {"2": "GND", "3": "XTAL", "4": "VOSC"},
    "C1": {"1": "VOSC", "2": "GND"},
    "C6": {"1": "GND", "2": "XTAL"},
    "C2": {"1": "GND", "2": "OSC32-IN"},
    "C3": {"1": "GND", "2": "OSC32-OUT"},
    "C7": {"1": "GND", "2": "OSC-OUT"},
    "C8": {"1": "OSC-IN", "2": "GND"},
    "L1": {"1": "VOSC", "2": "VCC"},
}
SPECS = [
    ("LDO", "pcb1", 0, "LD1117", 1, {"U1", "RL", "C1", "C2", "C3", "C4"}),
    ("LDO", "pcb1", 1, "XC6219", 1, {"U2", "RL1", "C5", "C6"}),
    ("晶振", "pcb1", 0, "GD32F130 oscillators", 2, set(OSC)),
    ("开关电源", "pcb1", 0, "Buck", 2, None),
    ("开关电源", "tps5430pcb", 0, "TPS5430 +/-5V", 4, None),
    ("天线", "esp32-c3", 0, "ESP32-C3 RF", 4, None),
]


def decode(blob):
    data = gzip.decompress(base64.b64decode(blob[6:])).decode()
    return [
        item
        for line in data.splitlines()
        if line.strip() and (item := json.loads(line))
    ]


def extract(db, title, idx, subset, crystal):
    (raw,) = db.execute(
        "SELECT dataStr FROM documents WHERE title=? AND docType=3", (title,)
    ).fetchone()
    doc = decode(raw)
    if crystal:
        doc = decode(
            db.execute("SELECT dataStr FROM documents WHERE docType=1").fetchone()[0]
        )
        attrs = {(x[2], x[3]): x[4] for x in doc if x[0] == "ATTR"}
        size = [1400, 1000, 0]
    else:
        attrs = {(x[3], x[7]): x[8] for x in doc if x[0] == "ATTR"}
        rect = [x[6] for x in doc if x[0] == "POLY" and x[4] == 11][idx]
        if rect[0] != "R" or rect[5]:
            raise ValueError("Unsupported outline")
        size = [rect[3], rect[4], rect[6]]
    result = {}
    for (cid, key), ref in attrs.items():
        if key != "Designator" or (subset and ref not in subset):
            continue
        dev = attrs.get((cid, "Device"))
        props = dict(
            db.execute("SELECT key,value FROM attributes WHERE device_uuid=?", (dev,))
        )
        fp = attrs.get((cid, "Footprint"), props.get("Footprint"))
        label, lib = db.execute(
            "SELECT title,dataStr FROM components WHERE uuid=? AND docType=4", (fp,)
        ).fetchone()
        pinmap = (
            OSC[ref]
            if crystal
            else {p[2]: p[3] for p in doc if p[0] == "PAD_NET" and p[1] == cid}
        )
        pads = []
        for pad in decode(lib):
            if pad[0] == "VIA":
                pads.append(
                    [
                        pad[1],
                        pinmap[pad[1]],
                        pad[5],
                        -pad[6],
                        0,
                        pad[7],
                        ["ELLIPSE", pad[8], pad[8]],
                    ]
                )
            if pad[0] == "PAD":
                pads.append(
                    [
                        pad[5],
                        pinmap.get(pad[5], ""),
                        pad[6],
                        -pad[7],
                        -pad[8],
                        pad[9][1] if pad[9] else 0,
                        pad[10],
                    ]
                )
        if not pads or set(pinmap) - {p[0] for p in pads} or ref in result:
            raise ValueError(f"Unexpected pad inventory {ref}")
        value = (
            attrs.get((cid, "Value"))
            or props.get("Value")
            or props.get("Manufacturer Part")
            or label
        )
        result[ref] = dict(footprint=label, value=value, pads=pads)
    if subset and set(result) != subset:
        raise ValueError("Missing references")
    return dict(size_mil=size, layers=4 if title == "esp32-c3" else 2, parts=result)


def mm(mil):
    return round(mil * 0.0254, 6)


def pad_text(p, nets):
    num, net, x, y, angle, hole, shape = p
    typ = "thru_hole" if hole else "smd"
    layers = '"*.Cu" "*.Mask"' if hole else '"F.Cu" "F.Paste" "F.Mask"'
    extra = f"(drill {mm(hole)})" if hole else ""
    if shape[0] == "POLY":
        coords = [v for v in shape[1] if v != "L"]
        pts = " ".join(
            f"(xy {mm(a - x)} {mm(-b - y)})"
            for a, b in zip(coords[::2], coords[1::2], strict=True)
        )
        kind, w, h = "custom", 0.2, 0.2
        extra += f"(options (clearance outline) (anchor rect)) (primitives (gr_poly (pts {pts}) (width 0) (fill yes)))"
    else:
        kind = {"OVAL": "oval", "RECT": "rect", "ELLIPSE": "circle"}[shape[0]]
        w, h = mm(shape[1]), mm(shape[2])
        if kind == "circle" and w != h:
            raise ValueError("ellipse")
        if hole and w == h == mm(hole):
            typ = "np_thru_hole"
    link = f'(net {nets[net]} "{net}")' if net else ""
    return (
        f'(pad "{num}" {typ} {kind} (at {mm(x)} {mm(y)} {angle}) (size {w} {h}) '
        f"(layers {layers}) {extra} {link})"
    )


def kicad(task):
    w, h, r = map(mm, task["size_mil"])
    nets = sorted(
        {p[1] for part in task["parts"].values() for p in part["pads"] if p[1]}
    )
    ids = {n: i for i, n in enumerate(nets, 1)}
    inner = '(1 "In1.Cu" power) (2 "In2.Cu" power)' if task["layers"] == 4 else ""
    lines = [
        '(kicad_pcb (version 20240108) (generator "claw5_benchmark")',
        f'(general (thickness 1.6)) (layers (0 "F.Cu" signal) {inner} (31 "B.Cu" signal)'
        ' (37 "F.SilkS" user "F.Silkscreen") (44 "Edge.Cuts" user))',
        *[f'(net {i} "{n}")' for n, i in ids.items()],
    ]
    for i, (ref, part) in enumerate(sorted(task["parts"].items())):
        x, y = 110 + w + 20 * (i % 6), 50 + 20 * (i // 6)
        lines.append(
            f'(footprint "LQ16:{part["footprint"]}" (layer "F.Cu") (at {x} {y})'
        )
        for key, value in (("Reference", ref), ("Value", part["value"])):
            layer = "F.SilkS" if key == "Reference" else "F.Fab"
            lines.append(
                f'(property "{key}" {json.dumps(value, ensure_ascii=False)} (at 0 0) (layer "{layer}") '
                "(effects (font (size 0.8 0.8) (thickness 0.12))))"
            )
        lines.extend(pad_text(p, ids) for p in part["pads"])
        lines.append(")")
    style = '(stroke (width 0.05) (type default)) (layer "Edge.Cuts"))'
    if not r:
        lines.append(f"(gr_rect (start 100 50) (end {100 + w} {50 + h}) {style}")
    else:
        for x, y, sx, sy in [
            (100, 50, 1, 1),
            (100 + w, 50, -1, 1),
            (100 + w, 50 + h, -1, -1),
            (100, 50 + h, 1, -1),
        ]:
            d = r * (1 - 2**-0.5)
            lines.append(
                f"(gr_arc (start {x + sx * r} {y}) (mid {x + sx * d} {y + sy * d}) (end {x} {y + sy * r}) {style}"
            )
        for x in (100, 100 + w):
            lines.append(
                f"(gr_line (start {x} {50 + r}) (end {x} {50 + h - r}) {style}"
            )
        for y in (50, 50 + h):
            lines.append(
                f"(gr_line (start {100 + r} {y}) (end {100 + w - r} {y}) {style}"
            )
    return ("\n".join(lines) + ")\n").encode()


def boards(z):
    for i, (token, title, idx, label, level, subset) in enumerate(SPECS, 1):
        (entry,) = [
            x
            for x in z.infolist()
            if token in x.filename and x.filename.endswith(".eprj")
        ]
        db = sqlite3.connect(":memory:")
        try:
            db.deserialize(z.read(entry))
            db.execute("PRAGMA trusted_schema=OFF")
            task = extract(db, title, idx, subset, i == 3)
        finally:
            db.close()
        task.update(
            name=label,
            origin_mm=[100, 50],
            mode="B",
            unit="mil",
            pad_fields=["number", "net", "x", "y_down", "angle_deg", "drill", "shape"],
            constraints="Keep board outline, layers, footprint geometry and all pad nets. Top-side placement.",
        )
        project = {
            "board": {
                "design_settings": {
                    "rules": {
                        "min_clearance": 0.15,
                        "min_track_width": 0.15,
                        "min_via_diameter": 0.5,
                        "min_through_hole_diameter": 0.25,
                    }
                }
            }
        }
        files = {
            "task.json": json.dumps(
                task, ensure_ascii=False, indent=2, sort_keys=True
            ).encode(),
            "board.kicad_pcb": kicad(task),
            "board.kicad_pro": json.dumps(project).encode(),
        }
        yield (
            f"J{i:02}",
            files,
            dict(
                source="LQ16",
                title=label,
                level=level,
                mode="B",
                split="dev",
                parts=len(task["parts"]),
                layers=task["layers"],
            ),
        )


if __name__ == "__main__":
    import argparse

    argparse.ArgumentParser(
        description=__doc__ + " Use bench.py prepare J."
    ).parse_args()
