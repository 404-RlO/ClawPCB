"""Compare independently exported B10 placements and draw a same-scale function map."""

import argparse
import json
import math
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

import b10_autoplace as board
import numpy as np
import pcb_regions as reg
from pcb_autoplace import audit, rect, require
from scipy.optimize import linear_sum_assignment

CONFIG = board.CONF.with_name("LQ14F-B10.regions.json")
ROUTING = board.CONF.with_name("LQ14F-B10-routing.json")


def load(path):
    return json.loads(path.read_bytes())


def cap_values():
    """Only the schematic sheets provide capacitor values. Do not read PCB data."""
    src = board.HERE.parent / "sources/LQ14F/Project.zip"
    require(
        board.sha(src) == load(board.CONF.with_name("LQ14F.json"))["files"][src.name],
        "sheet archive drift",
    )
    caps = {}
    with zipfile.ZipFile(src) as archive:
        for name in archive.namelist():
            if not name.startswith("SHEET/") or not name.endswith(".esch"):
                continue
            attrs = [
                json.loads(line)
                for line in archive.read(name).splitlines()
                if line.startswith(b'["ATTR"')
            ]
            values = {a[2]: a[4] for a in attrs if a[3] == "Value"}
            for a in attrs:
                if a[3] == "Designator" and a[4].startswith("C") and a[2] in values:
                    caps[a[4]] = [name.split("/")[-1], values[a[2]]]
    return caps


def evaluate(folder, m, pads, pins, rows, profile, values):
    report = load(folder / "placement.json")
    pcb = folder / "project" / board.FILE
    require(
        board.sha(pcb) == report["board"]
        and report["source"] == board.sha(board.SOURCE / board.FILE)
        and report["config"] == board.sha(board.CONF)
        and report["electrical"]["profile"] == board.sha(board.RULE),
        "different baseline or changed artifact",
    )
    if "regions" in report:
        require(
            report["regions"] == board.sha(CONFIG)
            and report["routing"] == board.sha(ROUTING),
            "region input drift",
        )
    native = report["native"]
    require(
        native
        and native["save"] == native["reopen"]
        and native["reopen"]["sha256"] == report["board"],
        "native evidence required",
    )
    for phase in ["save", "reopen"]:
        raw = load(folder / (phase + ".json"))
        rats = raw["ratlines"]
        drc = raw["drc"]
        require(
            not rats["hasMore"]
            and rats["total"] == len(rats["items"]) == native[phase]["ratlines"],
            "incomplete airwires",
        )
        require(
            not drc["failedItems"]
            and len(drc["violations"]) == drc["totalCount"] == native[phase]["drc"]
            and all(v["errorType"] == "No Connection" for v in drc["violations"]),
            "placement violations",
        )
    winner = report["candidates"][report["selected"]]
    p = winner["parts"]
    audit(m, p)
    electrical = board.verify(pcb, rows, p)
    require(
        report["status"] == "UNROUTED"
        and json.loads(board.dump(electrical)) == report["electrical"],
        "placement evidence changed",
    )
    measure = reg.measure(m, p, profile)
    probe = board.usb_probe(pads, p, electrical["zones"], load(ROUTING))
    if "probe" in winner:
        require(winner["probe"] == json.loads(board.dump(probe)), "probe changed")
    # Check sensitivity to component assignment by considering every verified 100 nF VDD part.
    chips = reg.lands(m, "U17", p["U17"], "VDD")
    eligible = sorted(
        r
        for r in pins
        if values.get(r, [None, None])[1] == "100nF"
        and sorted(pins[r].values()) == ["GND", "VDD"]
    )
    matrix = np.array(
        [
            [math.dist(pin, reg.lands(m, r, p[r], "VDD")[0]) for r in eligible]
            for pin in chips
        ]
    )
    ix, iy = linear_sum_assignment(matrix)
    require(len(ix) == 4, "supply pairs missing")
    measure["any_100nF"] = {
        "eligible": eligible,
        "matched": [eligible[j] for j in iy],
        "mean_mm": round(float(matrix[ix, iy].mean()), 4),
    }
    measure["radius_by_anchor"] = {
        k: round(sum(ds) / len(ds), 4) for k, ds in measure["group_mm"].items()
    }
    measure["local_pads"] = {}
    for r, root, n in [
        ("C16", "U17", "VDDA"),
        ("C35", "U13", "VDD"),
        ("C40", "U14", "VDD"),
        ("C43", "U17", "$3N4426"),
        ("C4", "U21", "DC"),
        ("C6", "U21", "VDD"),
        ("C26", "U4", "LOAD"),
        ("C51", "U19", "+1V5"),
        ("C52", "L6", "+2V8"),
    ]:
        measure["local_pads"][r + "/" + root + "/" + n] = round(
            min(
                math.dist(a, b)
                for a in reg.lands(m, r, p[r], n)
                for b in reg.lands(m, root, p[root], n)
            ),
            4,
        )
    return {
        "metrics": measure,
        "board": report["board"],
        "probe": probe,
        "native": native["reopen"],
        "pitch": winner["pitch"],
        "parts": p,
        "zones": electrical["zones"],
    }


PALETTE = [
    ("MCU + status", "#69d2c0", ["U17"]),
    (
        "USB + serial",
        "#72b5f5",
        ["USB1", "USB2", "U20", "H2", "R3", "R4", "R52", "R53"],
    ),
    ("Power", "#efad72", ["DC1", "U21", "U4", "CN10"]),
    ("Camera", "#c69bf4", ["U19", "FPC1"]),
    ("Flash + sensing", "#d5dc7a", ["U13", "U14", "CN5", "CN11"]),
    ("Relay bank", "#78a6af", []),
]


def draw(m, profile, data):
    colors = {}
    for _, color, roots in PALETTE:
        for r in roots:
            colors[r] = color
            colors.update(dict.fromkeys(profile["members"].get(r, []), color))
    svg = [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 214 92" width="2568" height="1104" font-family="Segoe UI,Arial,sans-serif">',
        '<rect width="214" height="92" fill="#081920"/>',
    ]

    def text(x, y, value, size=1.6, fill="#eef8f6", anchor="start"):
        svg.append(
            f'<text x="{x}" y="{y}" fill="{fill}" font-size="{size}" text-anchor="{anchor}">{escape(value)}</text>'
        )

    text(5, 5, "CLAW5    /    LQ14F   B10      +      FUNCTIONAL PLACEMENT", 2.35)
    text(209, 5, "100 × 60 mm   /   TOP   /   UNROUTED", 1.6, "#89b4bf", "end")
    for j, (name, v) in enumerate(data.items()):
        svg.append(f'<g transform="translate({5 + 104 * j} 14)">')
        metric = v["metrics"]
        text(
            0, -2.4, ["01   /   Baseline", "02   /   Regions + local circuits"][j], 2.45
        )
        text(
            100,
            -2.4,
            f"USB pair probes     {v['probe']['passed']} / 2",
            1.6,
            "#b7cbd3",
            "end",
        )
        svg.append(
            '<rect width="100" height="60" rx="3" fill="#0e2c34" stroke="#54808a" stroke-width=".14"/>'
        )
        for z in v["zones"]:
            polygon = " ".join(f"{x:.3f},{60 - y:.3f}" for x, y in z["area"])
            svg.append(
                f'<polygon points="{polygon}" fill="#19463e" stroke="#65d4b7" stroke-dasharray=".4 .2" stroke-width=".12"/>'
            )
            colors.update(dict.fromkeys(z["parts"], PALETTE[0][1]))
        labels = []
        for r, pose in v["parts"].items():
            a, b, c, d = rect(m["parts"][r], pose)
            w, h = c - a, d - b
            color = colors.get(r, "#425961" if r.startswith("TP") else PALETTE[-1][1])
            bank = r in metric["banks"]
            if bank:
                color = "#fff8d7"
            svg.append(
                f'<rect x="{a:.3f}" y="{60 - d:.3f}" width="{w:.3f}" height="{h:.3f}" rx=".22" fill="{color}" fill-opacity="{1 if bank or r in profile["members"] else 0.76}"><title>{r}</title></rect>'
            )
            fs = min(1.6, min(w, h) * 0.57, max(w, h) / (0.85 * len(r) + 0.5))
            labels.append(
                f'<text transform="translate({(a + c) / 2:.3f} {60 - (b + d) / 2:.3f}) rotate({-90 if h > w * 1.15 else 0})" y="{fs * 0.35:.3f}" text-anchor="middle" font-size="{fs:.3f}" fill="#061a20" font-weight="600">{r}</text>'
            )
        for chain in v["probe"]["paths"].values():
            points = " ".join(f"{x:.3f},{60 - y:.3f}" for x, y in chain)
            svg.append(
                f'<polyline points="{points}" stroke="#fece73" stroke-width=".16" fill="none"/>'
            )
        for r, spec in metric["banks"].items():
            x, y = spec["terminal"]
            u, t = reg.lands(m, r, v["parts"][r], "VDD")[0]
            svg.append(
                f'<path d="M{x:.3f},{60 - y:.3f} L{u:.3f},{60 - t:.3f}" stroke="#fff" stroke-width=".16" stroke-dasharray=".46 .2"/><circle cx="{x:.3f}" cy="{60 - y:.3f}" r=".25" fill="#fff"/>'
            )
        svg.extend(labels)
        text(
            0,
            64,
            f"VDD mean    {metric['power_mean']:.2f} mm     /     Group radius    {metric['mean_radius']:.2f} mm     /     Aligned    {metric['aligned']} of {metric['sampled']}",
            1.76,
        )
        svg.append("</g>")
    for i, (label, color, _) in enumerate(PALETTE):
        svg.append(
            f'<rect x="{5 + 34 * i}" y="82" width="2.4" height="1.65" rx=".3" fill="{color}"/>'
        )
        text(9 + 34 * i, 83.5, label, 1.64)
    text(
        5,
        89,
        "White dashed lines   /   four VDD pad assignments                 Gold lines   /   trial USB paths only, no copper exported",
        1.52,
        "#a2c1c9",
    )
    return "\n".join([*svg, "</svg>"])


def compare(v1, v2, dest):
    docs = board.documents((board.SOURCE / board.FILE).read_text(encoding="utf-8-sig"))
    m, pads, pins = board.build(docs, load(board.CONF))
    profile = load(CONFIG)
    values = cap_values()
    require(
        all(values[r] == ["3.esch", "100nF"] for r in profile["banks"][0][3]),
        "schematic mismatch",
    )
    require(
        "regions" not in load(v1 / "placement.json")
        and "regions" in load(v2 / "placement.json"),
        "expected v1 and v2",
    )
    data = {
        k: evaluate(f, m, pads, pins, docs[-1][1], profile, values)
        for k, f in [("v1", v1), ("v2", v2)]
    }
    dest.mkdir(parents=True)
    (dest / "comparison.svg").write_text(draw(m, profile, data), encoding="utf8")
    (dest / "comparison.json").write_text(
        json.dumps(
            {
                "values": values,
                "regions": profile,
                "runs": data,
                "production_approved": False,
            },
            indent=2,
        ),
        encoding="utf8",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("v1", "v2", "out"):
        parser.add_argument(arg, type=Path)
    args = parser.parse_args()
    compare(args.v1, args.v2, args.out)
