"""Compare two or three B10 crystal circuits using their reopened PCB and Gerber copper."""

import argparse
import json
import math
import re
import shutil
import tempfile
from html import escape
from pathlib import Path

import shapely as sh
from placement_view import copper_path, evidence, segment, shape

# placement_view registers the sibling B10 adapters.
# isort: split
from electrical import PROFILE, documents, pad_rows, parse, pinmap, plan
from experiment import MM, PCB, check, read, save, sha, table
from ground_cam import arc_features, features, pads, topology

INK = "#102739"
BG = "#091a29"
MAIN = "#24688b"
OTHER = "#556274"
SIGNAL = "#ffb45d"
GROUND = "#6cf2bc"
ZONE = "#dae6f6"
MARK = "#ff82a1"


def main_copper(folder):
    """Recompute drill-linked nets in a disposable copy. Never populate input caches."""
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        for key in ("native.json", "gerber.zip", "project/" + PCB):
            (work / key).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(folder / key, work / key)
        info, plane, other = topology(work)
    check(
        info["nets"] == 108
        and info["ground_components"] == 1
        and not any(info[k] for k in ("opens", "shorts", "missing")),
        "ambiguous CAM connectivity",
    )
    ground = plane[1][0]
    return max(sh.get_parts(ground), key=lambda p: p.area), sh.union_all(
        [ground, *other[1]]
    )


def measure(zones, main, bottom, via):
    check(main.area > 0 and bottom.covers(main), "invalid reference copper")
    metrics = {}
    windows = []
    for z in zones:
        region = sh.Polygon(z["area"])
        check(region.area > 0 and region.is_valid, "invalid oscillator zone")
        windows.append(region.buffer(z["buffer"]))
        part = region.intersection(main).area
        metrics[z["id"]] = {
            "crystal": z["parts"][0],
            "bounds_mm": region.bounds,
            "mm2": region.area,
            "main_mm2": part,
            "main_percent": 100 * part / region.area,
            "all_bottom_copper_percent": 100
            * region.intersection(bottom).area
            / region.area,
            "buffer_mm": z["buffer"],
        }
    window = sh.union_all(windows)
    holes = [
        (k, x, y) for k, n, x, y in via if n == "GND" and window.covers(sh.Point(x, y))
    ]
    return {
        "zones": metrics,
        "ground_vias_nearby": len(holes),
        "vias_on_main": sum(main.covers(sh.Point(x, y)) for _, x, y in holes),
        "nearby_via_ids": [k for k, _, _ in holes],
    }


def measure_openings(folder, stats):
    """Report endpoint separation, not uninterrupted fence length or pad pitch."""
    receipt = json.loads((folder / "isolation.json").read_bytes())
    tag = receipt["tag"]
    check(
        re.fullmatch(r"K\d+L", tag)
        and receipt["board"] == stats["pcb"]
        and receipt["gerber"] == stats["gerber"],
        "stale fence evidence",
    )
    filename = folder.parent / (tag + "-fence") / "plan.json"
    check(sha(filename) == receipt["plan"], "changed fence geometry")
    measures = receipt["checks"]["normal"]["metrics"]
    openings = {}
    for z in json.loads(filename.read_bytes())["zones"]:
        guard = z["guard"]
        m = measures[z["id"]]
        d = math.dist(guard[0], guard[-1])
        check(
            abs(d - z["mouth_mm"]) < 0.00001
            and abs(sh.LineString(guard).length - m["guard_length_mm"]) < 0.00001,
            "inconsistent opening",
        )
        openings[z["id"]] = {
            "mm": d,
            "ends": [guard[0], guard[-1]],
            "holes": m["direct_vias"],
        }
    check(openings.keys() == stats["zones"].keys(), "incomplete opening coverage")
    return openings


def analyze(folder, openings=False):
    native, saved, diagnostic = evidence(folder)
    board = folder / "project" / PCB
    rows = read(board)
    docs = documents(board.read_text(encoding="utf-8-sig"))
    zones = plan(parse(PROFILE.read_bytes()), pinmap(rows), list(pad_rows(docs)))
    main, bottom = main_copper(folder)
    via, lines = features(rows)
    stats = measure(zones, main, bottom, via)
    check(
        sha(board) == native["reopen"]["sha"]
        and sha(folder / "gerber.zip") == native["gerber"],
        "board changed during comparison",
    )
    stats.update(
        pcb=native["reopen"]["sha"],
        gerber=native["gerber"],
        geometry=saved["geometry"],
        diagnostic=diagnostic,
        source=folder.parent.name + "/" + folder.name,
        ratlines=native["reopen"]["ratlines"],
        drc=native["reopen"]["drc"],
    )
    if openings:
        stats["openings"] = measure_openings(folder, stats)
    return stats, rows, zones, main, bottom, via, lines


def label(x, y, content, size, color=INK, weight=400, anchor="start"):
    return (
        f'<text x="{x}" y="{y}" text-anchor="{anchor}" font-weight="{weight}" '
        f'font-size="{size}" fill="{color}">{escape(str(content))}</text>'
    )


def bounds(samples):
    rect = sh.union_all(
        [sh.Polygon(z["area"]) for _, _, zones, *_ in samples for z in zones]
    ).bounds
    a, b, c, d = rect
    w = max(c - a + 3.2, (d - b + 3.2) * 1.2)
    h = w / 1.2
    return [(a + c - w) / 2, 60 - (b + d + h) / 2, w, h]


def focus_views(samples):
    # The crystals moved. Center each on its own pad cluster at a common scale.
    full = bounds(samples)
    boxes = {"all": [full] * len(samples)}
    for key in ("LXTAL", "HXTAL"):
        groups = [
            next(z for z in zones if z["id"] == key)["boxes"][0]
            for _, _, zones, *_ in samples
        ]
        w = min(
            full[2], max(max(c - a + 2.4, 1.2 * (d - b + 2.4)) for a, b, c, d in groups)
        )
        h = w / 1.2
        boxes[key] = [
            [(a + c - w) / 2, 60 - (b + d + h) / 2, w, h] for a, b, c, d in groups
        ]
    return boxes


def scene(sample, box):
    stats, rows, zones, main, bottom, via, lines = sample
    x, y, w, h = box
    window = sh.box(x, 60 - y - h, x + w, 60 - y)
    nets = {n for z in zones for n in z["nets"]}
    kinds = {z["parts"][0] for z in zones}
    parts = {r for z in zones for r in z["parts"]}
    signal = []
    ground = []
    labels = []
    for _, n, l, a, b, width, angle in [(*line, 0) for line in lines] + list(
        arc_features(rows)
    ):
        if l != 1 or (n not in nets and n != "GND"):
            continue
        color = GROUND if n == "GND" else SIGNAL
        bucket = ground if n == "GND" else signal
        bucket.append(
            f'<path d="{segment(a, b, angle)}" stroke="{color}" stroke-width="{width}" '
            f'fill="none" stroke-linecap="round"><title>{escape(n)} · {width / MM:g} mil</title></path>'
        )
    centers = {}
    for ref, pin, n, u, v, dx, dy, _, kind, *_ in pads(rows):
        if ref not in parts and n not in nets:
            continue
        centers.setdefault(ref, []).append((u, v))
        color = GROUND if n == "GND" else SIGNAL
        bucket = ground if n == "GND" else signal
        bucket.append(
            f"<g><title>{escape(ref + '.' + pin + ' · ' + n)}</title>{shape(u, v, dx, dy, kind, color)}</g>"
        )
        if ref in parts and n == "GND":
            labels.append(label(u, 60 - v + 0.15, ref, 0.42, BG, 700, "middle"))
    for ref in sorted(kinds):
        u, v = sh.MultiPoint(centers[ref]).centroid.coords[0]
        labels.append(
            f'<g stroke="{BG}" stroke-width=".11" paint-order="stroke">'
            + label(u, 60 - v + 0.20, ref, 0.61, "#fff", 700, "middle")
            + "</g>"
        )
    vias = []
    objects = dict(table(rows, "VIA"))
    for k, n, u, v in via:
        if k not in stats["nearby_via_ids"]:
            continue
        body = objects[k]
        inner, outer = (body[key] * MM / 2 for key in ("holeDiameter", "viaDiameter"))
        vias.append(
            f"<g><title>GND · 孔径 {inner * 2:.3f} mm</title>"
            f'<circle cx="{u}" cy="{60 - v}" r="{outer}" fill="{GROUND}"/>'
            f'<circle cx="{u}" cy="{60 - v}" r="{inner}" fill="{BG}"/></g>'
        )
    areas = []
    for z in zones:
        pts = " ".join(f"{u:.5f},{60 - v:.5f}" for u, v in z["area"])
        areas.append(
            f'<polygon points="{pts}" fill="none" stroke="{ZONE}" stroke-width=".047" '
            f'stroke-dasharray=".20 .13"><title>{escape(z["id"])}</title></polygon>'
        )
    layers = {
        "back": [
            copper_path(bottom.intersection(window), OTHER),
            copper_path(main.intersection(window), MAIN),
        ],
        "signal": signal,
        "ground": ground,
        "holes": vias,
        "zones": areas,
        "names": labels,
    }
    if "openings" in stats:
        marks = []
        for v in stats["openings"].values():
            (x1, y1), (x2, y2) = v["ends"]
            marks.append(
                f'<line x1="{x1}" y1="{60 - y1}" x2="{x2}" y2="{60 - y2}" '
                f'stroke="{MARK}" stroke-width=".09" stroke-dasharray=".18 .12"/>'
            )
            for x, y in v["ends"]:
                marks.append(
                    f'<circle cx="{x}" cy="{60 - y}" r=".14" fill="{MARK}" stroke="{BG}" stroke-width=".04"/>'
                )
        layers["openings"] = marks
    return "".join(
        f'<g class="{key}">{"".join(items)}</g>' for key, items in layers.items()
    )


def compare(samples, names):
    box = bounds(samples)
    width = 600 * len(samples) + 40
    extra = 64 if all("openings" in s[0] for s in samples) else 0
    height = 820 + extra
    image = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        '<style>text{font-family:"Microsoft YaHei","Noto Sans CJK SC",sans-serif}</style>',
        '<rect width="100%" height="100%" fill="#edf3f5"/>',
        label(
            30,
            48,
            "B10  ·  晶振护线开口与主地覆盖" if extra else "B10  ·  双晶振与底层主地铜",
            32,
            INK,
            700,
        ),
        label(
            width - 30,
            47,
            "顶视投影　/　同一比例　/　工程诊断",
            18,
            "#476478",
            500,
            "end",
        ),
    ]
    for i, (color, title) in enumerate(
        [
            (SIGNAL, "顶层晶振信号"),
            (GROUND, "顶层地线 / 地孔"),
            (MAIN, "底层主地铜"),
            (OTHER, "其他底层铜"),
            (BG, "底层无铜"),
            (ZONE, "保护区边界"),
        ]
    ):
        x = 30 + 190 * i
        image.append(
            f'<rect x="{x}" y="72" width="25" height="17" rx="4" fill="{color}" stroke="#8aa2b7" stroke-width=".6"/>'
            + label(x + 34, 87, title, 17)
        )
    for i, (sample, name) in enumerate(zip(samples, names, strict=True)):
        stats = sample[0]
        x = 30 + 600 * i
        image.extend(
            [
                f'<rect x="{x - 5}" y="111" width="590" height="{620 + extra}" rx="12" fill="white"/>',
                label(x + 9, 148, name, 21 if len(name) <= 29 else 16, INK, 700),
                label(
                    x + 567,
                    148,
                    (
                        f"直达主地的围栏孔 {sum(i['holes'] for i in stats['openings'].values())} 个"
                        if extra
                        else f"附近地孔 {stats['ground_vias_nearby']} 个"
                    ),
                    17,
                    "#14695d",
                    600,
                    "end",
                ),
                f'<rect x="{x + 2}" y="167" width="576" height="480" fill="{BG}"/>',
                f'<svg class="board" x="{x + 2}" y="167" width="576" height="480" viewBox="{" ".join(map(str, box))}" overflow="hidden">',
                scene(sample, box),
                "</svg>",
            ]
        )
        for j, (key, z) in enumerate(stats["zones"].items()):
            pos = x + 14 + j * 281
            rate = z["main_percent"]
            if extra:
                value = stats["openings"][key]
                image.extend(
                    [
                        label(pos, 747, z["crystal"] + " 护线开口", 17, "#435c71"),
                        label(
                            pos + 256, 748, f"{value['mm']:.2f} mm", 23, INK, 700, "end"
                        ),
                        f'<rect x="{pos}" y="763" width="256" height="7" rx="3" fill="#dfe9ef"/>',
                        f'<rect x="{pos}" y="763" width="{min(256, 21.333 * value["mm"])}" height="7" rx="3" fill="#c44367"/>',
                    ]
                )
            image.extend(
                [
                    label(pos, 683, z["crystal"] + " 主地覆盖", 17, "#435c71"),
                    label(pos + 256, 684, f"{rate:.2f}%", 24, INK, 700, "end"),
                    f'<rect x="{pos}" y="699" width="256" height="7" rx="3" fill="#dfe9ef"/>',
                    f'<rect x="{pos}" y="699" width="{2.56 * rate}" height="7" rx="3" fill="{MAIN}"/>',
                ]
            )
    image.append(
        label(
            31,
            765 + extra,
            (
                "粉色虚线连接护线两端，标出开口直线距离。蓝色区域取自 Gerber 底层最大连续地铜，覆盖率按各板实际保护区计算。"
                if extra
                else "覆盖率按虚线区与底层最大连续地铜的相交面积计算。底层铜面来自 Gerber，顶层仅绘出晶振线路、相关焊盘及地线。"
            ),
            17,
        )
    )
    image.append(
        label(
            31,
            797 + extra,
            (
                "图中也显示附近的普通地孔，计数仅含直达主地的围栏孔。省略顶层铺铜。图示无法验证实物抗干扰性能，未制造放行。"
                if extra
                else "地孔按孔心落入两区及其缓冲带的并集计数。图示省略顶层铺铜，覆盖率不能证明回流性能。未制造放行。"
            ),
            17,
            "#476478",
        )
    )
    return "".join(image) + "</svg>"


HTML = """<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>B10 双晶振主地覆盖</title><style>
body{margin:0;padding:12px;background:#edf3f5;color:#122e41;font:15px/1.65 "Microsoft YaHei",sans-serif}
nav{display:flex;flex-wrap:wrap;gap:7px;align-items:center;margin:8px 12px}
button,label,a{font:inherit;color:inherit;background:white;border:1px solid #ccdae5;border-radius:7px;padding:5px 12px;cursor:pointer}
main{overflow:auto}main>svg{display:block;width:100%;min-width:1050px;height:auto}
.board{cursor:grab;touch-action:none}small{display:block;margin:10px;overflow-wrap:anywhere}</style>
<nav><button data-view="all">全部区域</button><button data-view="LXTAL">放大 X1</button><button data-view="HXTAL">放大 U12</button>
<button id="plus">＋</button><button id="minus">－</button>__CONTROLS__<a href="comparison.svg">打开静态图</a></nav>
<main>__SVG__</main><small>各图同步缩放和平移。滚轮或按钮缩放，拖动查看局部。所有百分比按各板保护区单独量测，未按显示窗口裁剪。</small>__NOTES__
<script>
const views=__BOXES__, boards=[...document.querySelectorAll('.board')];let boxes=views.all;
function show(bs){
 const [l,t,W,H]=views.all[0];
 boxes=bs.map(([x,y,w,h])=>[Math.max(l,Math.min(l+W-w,x)),Math.max(t,Math.min(t+H-h,y)),w,h]);
 boards.forEach((s,i)=>s.setAttribute('viewBox',boxes[i].join(' ')))
}
for(const o of document.querySelectorAll('[data-view]'))o.onclick=()=>show(views[o.dataset.view]);
for(const o of document.querySelectorAll('input'))o.onchange=()=>document.querySelectorAll('.'+o.value).forEach(n=>n.style.display=o.checked?'':'none');
function zoom(k,u=boxes[0][2]/2,v=boxes[0][3]/2){
 k=Math.max(2/boxes[0][2],Math.min(views.all[0][2]/boxes[0][2],k));
 show(boxes.map(([x,y,w,h])=>[x+u*(1-k),y+v*(1-k),w*k,h*k]))}
document.getElementById('plus').onclick=()=>zoom(.8);
document.getElementById('minus').onclick=()=>zoom(1.25);
for(const [i,s] of boards.entries()){
 let drag;
 const p=e=>new DOMPoint(e.clientX,e.clientY).matrixTransform(s.getScreenCTM().inverse());
 s.onwheel=e=>{e.preventDefault();let q=p(e);zoom(e.deltaY>0?1.15:1/1.15,q.x-boxes[i][0],q.y-boxes[i][1])};
 s.onpointerdown=e=>{drag=p(e);s.setPointerCapture(e.pointerId)};
 s.onpointermove=e=>{if(drag){let q=p(e);show(boxes.map(([x,y,w,h])=>[x+drag.x-q.x,y+drag.y-q.y,w,h]))}};
 s.onlostpointercapture=s.onpointercancel=s.onpointerup=()=>drag=null;
}
</script></html>"""


def render(out, folders, names=None, openings=False):
    check(
        len(folders) in (2, 3) and len({f.resolve() for f in folders}) == len(folders),
        "supply two or three distinct native folders",
    )
    check(
        not out.exists()
        and not any(out.resolve().is_relative_to(f.resolve()) for f in folders),
        "use a new output directory outside the native evidence",
    )
    names = names or [
        (
            "人工参考 · H0"
            if f.name == "H0" and f.parent.name == "ground02"
            else f.parent.name + " / " + f.name
        )
        for f in folders
    ]
    check(
        len(names) == len(folders) and all(0 < len(n) <= 40 for n in names),
        "one short title per board",
    )
    samples = [analyze(folder, openings) for folder in folders]
    boxes = focus_views(samples)
    svg = compare(samples, names)
    controls = "".join(
        f'<label><input type="checkbox" value="{key}" checked>{title}</label>'
        for key, title in [
            ("signal", "晶振信号"),
            ("ground", "地线"),
            ("holes", "地孔"),
            ("back", "底层铜面"),
            ("zones", "保护区"),
            ("names", "位号"),
        ]
    )
    if openings:
        controls += (
            '<label><input type="checkbox" value="openings" checked>护线开口</label>'
        )
    boards = [dict(s[0], name=n) for s, n in zip(samples, names)]
    notes = "".join(
        f"<small>{escape(b['name'])}　·　{escape(b['source'])}　·　重开飞线 {b['ratlines']} 条　·　DRC {b['drc']} 项　·　走线几何 {escape(b['geometry'])}　·　PCB {b['pcb'][:12]}</small>"
        for b in boards
    )
    page = (
        HTML.replace("__CONTROLS__", controls)
        .replace("__BOXES__", json.dumps(boxes))
        .replace("__NOTES__", notes)
        .replace("__SVG__", svg)
    )
    out.mkdir(parents=True)
    (out / "comparison.svg").write_text(svg, encoding="utf8")
    (out / "index.html").write_text(page, encoding="utf8")
    save(
        out / "measures.json",
        {
            "boards": boards,
            "profile": sha(PROFILE),
            "views": boxes,
            "production_approved": False,
            "svg": sha(out / "comparison.svg"),
            "html": sha(out / "index.html"),
        },
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "output_dir",
        type=Path,
        help="new directory for comparison.svg, index.html and measures.json",
    )
    p.add_argument(
        "native",
        type=Path,
        nargs="+",
        help="two or three native evidence directories in left-to-right order",
    )
    p.add_argument(
        "--labels", nargs="+", help="optional short title per board, in the same order"
    )
    p.add_argument(
        "--openings",
        action="store_true",
        help="annotate matched native fence endpoints",
    )
    args = p.parse_args()
    render(args.output_dir, args.native, args.labels, args.openings)
