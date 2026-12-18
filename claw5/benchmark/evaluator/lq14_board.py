"""LQ14F PCB-only control. Retain every source lock and keep reference copper private."""

import argparse
from collections import Counter, defaultdict
import json
import math
from pathlib import Path
from zipfile import ZipFile

from lq14 import ROOT, SPEC, require, sha, source_info

REFERENCE = ROOT / "references/LQ14F/board.epro2"
PINNED = "19824703d0ae665be91205552990f698b83b1215d99789ccfa02a3f9d1af3b4b"
REMOVE = {
    "LINE",
    "ARC",
    "VIA",
    "TEARDROP",
    "POUR",
    "POURED",
    "FILL",
    "STRING",
    "IMAGE",
    "ELE_PLACEHOLDER",
}
KEEP = {
    "LAYER",
    "LAYER_PHYS",
    "CANVAS",
    "ACTIVE_LAYER",
    "META",
    "PRIMITIVE",
    "NET",
    "COMPONENT",
    "ATTR",
    "PAD_NET",
    "RULE_TEMPLATE",
    "RULE",
    "RULE_SELECTOR",
    "PREFERENCE",
    "PANELIZE",
    "PANELIZE_STAMP",
    "PANELIZE_SIDE",
    "SILK_OPTS",
    "DIMENSION",
    "POLY",
}


def stream():
    require(sha(REFERENCE.read_bytes()) == PINNED, "Reference changed")
    with ZipFile(REFERENCE) as z:
        (name,) = [n for n in z.namelist() if n.endswith(".epru")]
        return z.read(name).decode("utf8")


def documents(text):
    docs = []
    for line in text.splitlines():
        if not line.strip():
            continue
        head, body = line.removesuffix("|").split("||", 1)
        h, b = json.loads(head), json.loads(body)
        if h["type"] == "DOCHEAD":
            docs.append((b, []))
        else:
            docs[-1][1].append((h, b))
    require(
        [d["docType"] for d, _ in docs if d["docType"] == "PCB"] == ["PCB"]
        and docs[-1][0]["docType"] == "PCB",
        "Expected a single final PCB",
    )
    return docs


def table(rows, kind):
    return [(h["id"], b) for h, b in rows if h["type"] == kind]


def designators(rows):
    pairs = [
        (a["parentId"], a["value"])
        for _, a in table(rows, "ATTR")
        if a["key"] == "Designator"
    ]
    require(
        len(set(k for k, _ in pairs))
        == len(set(n for _, n in pairs))
        == len(pairs)
        == 125,
        "Invalid references",
    )
    return dict(pairs)


def pinmap(rows):
    refs = designators(rows)
    pins = defaultdict(dict)
    for key, b in table(rows, "PAD_NET"):
        _, component, num, _ = json.loads(key)
        pin = pins[refs[component]]
        require(
            pin.get(num, b["padNet"]) == b["padNet"], "One pin assigned to two nets"
        )
        pin[num] = b["padNet"]
    return dict(pins)


def length(b):
    chord = math.hypot(b["endX"] - b["startX"], b["endY"] - b["startY"])
    theta = math.radians(abs(b.get("angle", 0)))
    require(theta < 2 * math.pi, "Unsupported sweep")
    return chord * theta / (2 * math.sin(theta / 2)) if theta else chord


def measure(rows):
    refs = designators(rows)
    pins = pinmap(rows)
    parts = {refs[k]: b for k, b in table(rows, "COMPONENT")}
    info = source_info()
    require(set(parts) == set(info["schematic_defaults"]) | {"U19"}, "Part mismatch")
    (canvas,) = table(rows, "CANVAS")
    ox, oy = canvas[1]["originX"], canvas[1]["originY"]
    require([ox, oy, canvas[1]["unit"]] == info["canvas"], "Canvas changed")
    require(
        [b["path"] for _, b in table(rows, "POLY") if b["layerId"] == 11]
        == [info["outline"]],
        "Outline changed",
    )
    for ref, (x, y, angle) in SPEC["fixed_mm_deg"].items():
        part = parts[ref]
        require(
            abs((part["x"] - ox) * 0.0254 - x) < 0.001
            and abs((part["y"] - oy) * 0.0254 - y) < 0.001
            and (angle is None or angle == part["angle"] % 360),
            "Fixed part " + ref,
        )
    routes = table(rows, "LINE") + table(rows, "ARC")
    bynet = Counter()
    for _, b in routes:
        bynet[b["netName"]] += length(b)
    pairs = []
    for a, b in SPEC["diff_pairs"]:
        require(bynet[a] > 0 and bynet[b] > 0, "Missing pair")
        skew = abs(bynet[a] - bynet[b])
        pairs.append(
            dict(
                nets=[a, b],
                lengths_mil=[round(bynet[x], 5) for x in [a, b]],
                skew_mil=round(skew, 5),
                within_limit=skew <= SPEC["max_skew_mil"],
            )
        )
    vias = [b for k, b in table(rows, "VIA")]
    pins_flat = [net for p in pins.values() for net in p.values()]
    return dict(
        sha256=PINNED,
        parts=len(parts),
        top=sum(b["layerId"] == 1 for b in parts.values()),
        fixed_match=sorted(SPEC["fixed_mm_deg"]),
        locked=sorted(n for n, b in parts.items() if b["locked"]),
        pad_records=len(table(rows, "PAD_NET")),
        unique_pins=len(pins_flat),
        connected_pin_assignments=sum(bool(n) for n in pins_flat),
        nets=len(set(pins_flat) - {""}),
        dpv=pins["U19"],
        line_count=len(table(rows, "LINE")),
        arc_count=len(table(rows, "ARC")),
        total_length_mm=round(sum(bynet.values()) * 0.0254, 4),
        minimum_width_mil=min(b["width"] for _, b in routes),
        vias=len(vias),
        min_drill_mil=min(v["holeDiameter"] for v in vias),
        min_diameter_mil=min(v["viaDiameter"] for v in vias),
        pairs=pairs,
        cin_cout_vias=sum(
            v["netName"]
            in {f"C{side}_{i}" for side in ["IN", "OUT"] for i in range(1, 5)}
            for v in vias
        ),
        pours=[(b["netName"], b["layerId"]) for _, b in table(rows, "POUR")],
        silk_matches=sum(
            b["key"] == "Designator"
            and b["valueVisible"]
            and b["fontSize"] == 45
            and b["strokeWidth"] == 6
            and b["layerId"] == 3
            for _, b in table(rows, "ATTR")
        ),
    )


def strip_board(rows):
    refs = designators(rows)
    parts = dict(table(rows, "COMPONENT"))
    centers = {}
    for i, k in enumerate(
        sorted((k for k, p in parts.items() if not p["locked"]), key=refs.get)
    ):
        centers[k] = (4700 + (i % 12) * 1250, 400 + (i // 12) * 1250)
    result = []
    for h, b in rows:
        kind = h["type"]
        if kind in REMOVE:
            continue
        require(kind in KEEP, "Unknown PCB record " + kind)
        if kind == "COMPONENT" and h["id"] in centers:
            x, y = centers[h["id"]]
            b = dict(b, x=x, y=y, angle=0)
        if kind == "ATTR" and b["parentId"] in centers:
            x, y = centers[b["parentId"]]
            b = dict(b, x=x, y=y + 100 if b["key"] == "Designator" else y, angle=0)
        result.append((h, b))
    require(pinmap(rows) == pinmap(result), "Connectivity changed")
    return result


def write_board(text, dest):
    docs = documents(text)
    head, rows = docs[-1]
    blank = strip_board(rows)
    prefix = text[: text.rindex('{"type":"DOCHEAD"')]
    header = text[len(prefix) :].splitlines()[0].removesuffix("|")

    def dump(o):
        return json.dumps(o, separators=(",", ":"), ensure_ascii=False)

    body = (
        prefix + header + "|\n" + "|\n".join(dump(h) + "||" + dump(b) for h, b in blank)
    )
    require(pinmap(documents(body)[-1][1]) == pinmap(rows), "Serialisation mismatch")
    dest.mkdir(parents=True)
    (dest / "pcb").mkdir()
    (dest / "pcb/PCB.epcb2").write_bytes(body.encode())
    uid = head["uuid"]
    profile = dict(
        boards={},
        schematics={},
        sheets={},
        panels={},
        pcbs={uid: dict(uuid=uid, title="PCB", board="", parent_uuid="", source="")},
    )
    project = dict(
        name="LQ14F-B10",
        format="folder",
        profile=profile,
        config=dict(defaultSheet="", settings={}),
        boards=[],
        default_sheet="",
        pcb_count=1,
        cbb_project=0,
    )
    (dest / "LQ14F-B10.eprj3").write_text(dump(project), encoding="utf8")


def native_snapshot(folder, expected):
    result = {}
    before = None
    for phase in ("readback", "refill2", "verify2", "stripped"):
        payload = (folder / (phase + ".json")).read_bytes()
        response = json.loads(payload)
        require(response["ok"] is True, "No native evidence")
        value = response["value"]
        parts = json.loads(value["netlist"])["components"]
        mapping = {
            v["props"]["Designator"]: {k: i["net"] for k, i in v["pinInfoMap"].items()}
            for v in parts.values()
        }
        require(
            mapping == expected and value["count"] == len(parts) == 125,
            "Native pin net mismatch",
        )
        require(
            [l["layerId"] for l in value["stackup"]["layers"] if l["kind"] == "copper"]
            == [1, 2],
            "Wrong copper stack",
        )
        drc = value["drc"]
        ratlines = value["second"]
        total = ratlines["total"]
        require(
            ratlines["hasMore"] is False
            and len(ratlines["items"]) == total == value["ratlines"]["total"],
            "Incomplete ratlines",
        )
        require(
            drc["failedItems"] == 0 and len(drc["violations"]) == drc["totalCount"],
            "Incomplete DRC",
        )
        kinds = Counter(v["errorType"] for v in drc["violations"])
        if phase == "stripped":
            require(
                total > 0 and set(kinds) == {"No Connection"}, "Unexpected control DRC"
            )
        else:
            require(
                value["ratlines"] == ratlines
                and total == 0
                and not kinds
                and drc["state"] == "passed",
                "Reference blocked",
            )
        if phase == "refill2":
            require(
                value["saved"] is True and value["rebuilt"] == 2,
                "Missing copper rebuild",
            )
            before = drc["checkedAt"]
        if phase == "verify2":
            require(drc["checkedAt"] > before, "Stale recheck")
        result[phase] = dict(
            report_sha256=sha(payload),
            ratlines=total,
            errors=kinds,
            checked_at=drc["checkedAt"],
        )
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--blank", type=Path)
    parser.add_argument(
        "--snapshot", type=Path, help="Check saved native receipts from this experiment"
    )
    args = parser.parse_args()
    if args.out.exists():
        parser.error("New output file required")
    text = stream()
    report = measure(documents(text)[-1][1])
    if args.snapshot:
        report["native"] = native_snapshot(
            args.snapshot, pinmap(documents(text)[-1][1])
        )
    if args.blank:
        write_board(text, args.blank)
    args.out.parent.mkdir(exist_ok=True, parents=True)
    with args.out.open("x", encoding="utf8") as f:
        json.dump(report, f, indent=2)
