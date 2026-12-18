"""Create a standalone B10 routing view from a reopened project and its own Gerbers."""

import argparse
import math
import sys
import tempfile
import zipfile
from html import escape
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "b10_ground"))
from experiment import MM, PCB, check, load, read, save, sha, table
from ground_cam import arc_features, artwork, features, pads
from view import path as copper_path


def evidence(folder):
    native = load(folder / "native.json")
    saved = load(folder / "saved.json")
    board = sha(folder / "project" / PCB)
    check(board == saved["board_sha256"] == native["stats"]["sha256"], "wrong board")
    check(sha(folder / "gerber.zip") == native["gerber"], "wrong Gerbers")
    diagnostic = saved["geometry"] != "PASS"
    for key in ("save", "reopen"):
        receipt = folder / (key + ".json")
        summary = native[key]
        check(
            summary["sha"] == board and sha(receipt) == summary["receipt"],
            "stale receipt",
        )
        data = load(receipt)
        drc = data["drc"]
        check(
            drc["totalCount"] == summary["drc"]
            and drc["state"] == summary["state"]
            and all(
                data[name]["total"] == summary["ratlines"]
                for name in ("ratlines", "second")
            ),
            "inconsistent native counts",
        )
        if (
            drc["state"] != "passed"
            or drc["totalCount"]
            or drc["failedItems"]
            or drc["violations"]
            or any(
                data[name][k]
                for name in ("ratlines", "second")
                for k in ("total", "items", "hasMore")
            )
        ):
            diagnostic = True
    return native, saved, diagnostic


def copper(archive):
    # ground_cam.layers writes a geometry cache to the input. Keep this viewer read-only.
    result = []
    with tempfile.TemporaryDirectory() as tmp, zipfile.ZipFile(archive) as z:
        for layer, ext, color in [(2, "GBL", "#3e84bd"), (1, "GTL", "#f29157")]:
            (name,) = [n for n in z.namelist() if n.endswith("." + ext)]
            file = Path(tmp) / ("layer." + ext)
            file.write_bytes(z.read(name))
            result.append(
                f'<g class="cam l{layer}">{copper_path(artwork(file), color)}</g>'
            )
    return "".join(result)


def segment(a, b, angle):
    cmd = "L"
    if angle:
        check(0 < abs(angle) < 360 and a != b, "unsupported arc")
        r = math.dist(a, b) / (2 * math.sin(math.radians(abs(angle) / 2)))
        cmd = f"A{r} {r} 0 {int(abs(angle) > 180)} {int(angle < 0)}"
    return f"M{a[0]} {60 - a[1]:.6f} {cmd} {b[0]} {60 - b[1]:.6f}"


def shape(x, y, w, h, kind, color):
    radius = min(w, h) / 2 if kind == "OVAL" else 0
    if kind == "ELLIPSE":
        return f'<ellipse cx="{x}" cy="{60 - y:.6f}" rx="{w / 2}" ry="{h / 2}" fill="{color}"/>'
    return f'<rect x="{x - w / 2:.6f}" y="{60 - y - h / 2:.6f}" width="{w}" height="{h}" rx="{radius}" fill="{color}"/>'


def group(net, layer, title, content, locked=False):
    kind = (
        "guard"
        if locked and net == "GND"
        else "xtal"
        if net in {"M_LX1", "M_LX2", "M_HX1", "M_HX2"}
        else "usb"
        if net in {"USB_DN1", "USB_DP1", "USB_DN2", "USB_DP2"}
        else "power"
        if net in {"VDD", "VDDA", "+1V5", "+2V8", "CAMV", "DC"}
        else "other"
    )
    label = escape((net or "无网络") + " · " + title)
    return (
        f'<g class="item l{layer} {kind}" data-net="{escape(net)}">'
        f"<title>{label}</title>{content}</g>"
    )


def drawing(rows):
    vias, lines = features(rows)
    arcs = list(arc_features(rows))
    locked = {k for k, b in table(rows, "LINE") + table(rows, "ARC") if b["locked"]}
    items = []
    tracks = [(*line, 0) for line in lines] + arcs
    for k, n, l, a, b, w, angle in sorted(tracks, key=lambda e: -e[2]):
        side = "顶层" if l == 1 else "底层"
        detail = "锁定 " if k in locked else ""
        detail += "圆弧" if angle else "直线"
        shape_svg = f'<path d="{segment(a, b, angle)}" stroke-width="{w}" fill="none" stroke-linecap="round"/>'
        items.append(
            group(n, l, f"{side} {detail} · {w / MM:g} mil", shape_svg, k in locked)
        )
    for ref, pin, n, x, y, w, h, t, kind, dw, dh in pads(rows):
        obj = shape(x, y, w, h, kind, "#f5dcb0")
        if t:
            obj += shape(x, y, dw, dh, "OVAL", "#071825")
        items.append(
            group(n, 0 if t else 1, ref + ("." + pin if pin else " 机械孔"), obj)
        )
    via_data = dict(table(rows, "VIA"))
    for k, n, x, y in vias:
        body = via_data[k]
        obj = "".join(
            shape(x, y, body[key] * MM, body[key] * MM, "ELLIPSE", color)
            for key, color in [("viaDiameter", "#ffda72"), ("holeDiameter", "#08121e")]
        )
        items.append(group(n, 0, "过孔", obj))
    return "".join(items), sorted({t[1] for t in tracks}), len(tracks), len(vias)


def svg(scene, title, summary, diagnostic):
    status = "仅供诊断" if diagnostic else "重开后走线"
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="-4 -8 108 76" width="2160" height="1520">
<title>{escape(title)} · {status} · 未制造放行</title>
<style>text{{font-family:'Microsoft YaHei',sans-serif;fill:#b4cbd6;font-size:1.2px}}
.l2 path{{stroke:#62b8f8}}.l1 path{{stroke:#ff9b5a}}.cam path{{stroke:none}}
.cam{{display:none;pointer-events:none}}.cam.show{{display:block;opacity:.35}}
.item.dim{{opacity:.07}}.item:hover path{{stroke:white}}.item:hover rect,.item:hover ellipse{{fill:white}}
.item.guard path{{stroke:#65efb0}}.hidden{{display:none!important}}</style>
<rect x="-4" y="-8" width="108" height="76" fill="#071523"/>
<text x="0" y="-3" style="fill:white;font-size:2.3px;font-weight:600">LQ14F-B10　/　{status}</text>
<text x="100" y="-3" text-anchor="end">{escape(title)}　·　未制造放行</text>
<rect width="100" height="60" rx="3" stroke="#688994" stroke-width=".12" fill="#102939"/>
{scene}
<text x="0" y="63.6">{escape(summary)}</text>
<text x="0" y="66" style="fill:#ff9b5a">顶层</text><text x="5" y="66" style="fill:#62b8f8">底层</text>
<text x="10" y="66" style="fill:#65efb0">锁定地线</text><text x="18" y="66">焊盘与过孔　·　顶视投影　·　100 × 60 mm</text>
</svg>"""


PAGE = """<!DOCTYPE html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Claw5 · 国赛板双层布线</title>
<style>
*{box-sizing:border-box}body{margin:0 auto;padding:18px;max-width:1480px;background:#edf2f3;color:#162e3a;font:15px/1.55 "Microsoft YaHei",sans-serif}
h1{font-size:23px;margin:0}p{margin:5px 0}header,nav{display:flex;align-items:center;flex-wrap:wrap;gap:9px}header{justify-content:space-between}
button,select,label,a{border:1px solid #c7d7da;background:white;border-radius:7px;padding:6px 10px;color:#154a52;cursor:pointer;font:inherit}
nav{margin:10px 0}svg{background:#071523;display:block;width:100%;height:72vh;border-radius:10px;touch-action:none;cursor:grab}
output{display:block;font-weight:600;color:#135e63;margin-top:8px}small{overflow-wrap:anywhere}
@media(max-width:740px){body{padding:10px}svg{height:54vh}nav{gap:6px}}
</style>
<header><h1>Claw5　·　国赛板走线检查</h1><a href="board.svg">打开整板 SVG</a></header>
<p>__STATUS__　·　__SUMMARY__</p>
<nav><select id="side" aria-label="铜层"><option value="0">双层</option><option value="1">顶层</option><option value="2">底层</option></select>
<select id="mode" aria-label="网络筛选"><option value="">全部走线</option><option value="usb">USB 差分对</option>
<option value="xtal">双晶振及锁定地线</option><option value="power">主要电源</option><option value="gnd">GND 走线</option></select>
<select id="net" aria-label="单个网络"><option value="">按网络定位</option>__NETS__</select>
<label><input id="cam" type="checkbox">叠加 Gerber 铜面</label><button id="zoom">放大</button><button id="reset">恢复整板</button></nav>
__SVG__
<output id="hover">悬停查看网络、器件引脚或线宽。滚轮缩放，拖动平移。</output>
<p>橙色为顶层，蓝色为底层，绿色为锁定地线。两层均从顶面观察。走线、圆弧、焊盘和过孔取自原生重开的 PCB，隐藏丝印。锁定地线的颜色不证明接地连通。</p>
<p>Gerber 叠加显示同次导出的整层铜面，包含铺铜，网络筛选仅作用于 PCB 图元。图形为浏览而简化，未作制造放行。</p>
<small>__HASH__</small>
<script>
const by=id=>document.getElementById(id),s=document.querySelector("svg"),v=s.viewBox.baseVal;
const side=by('side'),mode=by('mode'),net=by('net'),cam=by('cam');
const items=[...s.querySelectorAll('.item')],layers=[...s.querySelectorAll('.cam')];
function apply(){
 let focus=[];
 for(const o of [...items,...layers]){
  const c=o.classList,h=side.value==='1'?c.contains('l2'):side.value==='2'&&c.contains('l1');
  c.toggle('hidden',h);
  if(c.contains('cam')){c.toggle('show',cam.checked);continue}
  const match=net.value?net.value===o.dataset.net:!mode.value||c.contains(mode.value)||
    (mode.value==='gnd'&&o.dataset.net==='GND')||(mode.value==='xtal'&&c.contains('guard'));
  c.toggle('dim',!match);if(!h&&match)focus.push(o)
 }
 if(!(mode.value||net.value)||!focus.length){fit();return}
 const bs=focus.map(o=>o.getBBox()),x=Math.min(...bs.map(b=>b.x)),y=Math.min(...bs.map(b=>b.y));
 const r=Math.max(...bs.map(b=>b.x+b.width)),b=Math.max(...bs.map(b=>b.y+b.height));
 s.setAttribute('viewBox',[x-2,y-2,r-x+4,b-y+4].join(' '));
}
const fit=()=>s.setAttribute('viewBox','-4 -8 108 76');
mode.onchange=()=>{net.value='';apply()};net.onchange=()=>{mode.value='';apply()};
side.onchange=apply;cam.onchange=()=>layers.forEach(o=>o.classList.toggle('show',cam.checked));
by('reset').onclick=()=>{side.value='0';mode.value=net.value='';cam.checked=false;apply()};
function zoom(x,y,k){if(v.width*k<1||v.width*k>180)return;
 v.x=x+(v.x-x)*k;v.y=y+(v.y-y)*k;v.width*=k;v.height*=k}
by('zoom').onclick=()=>zoom(v.x+v.width/2,v.y+v.height/2,.7);
const pt=e=>new DOMPoint(e.clientX,e.clientY).matrixTransform(s.getScreenCTM().inverse());
s.onwheel=e=>{e.preventDefault();let p=pt(e);zoom(p.x,p.y,e.deltaY>0?1.18:1/1.18)};
let drag=null;s.onpointerdown=e=>{drag=pt(e);s.setPointerCapture(e.pointerId)};
s.onpointerup=s.onpointercancel=s.onlostpointercapture=()=>drag=null;
s.onpointermove=e=>{if(drag){let p=pt(e);v.x+=drag.x-p.x;v.y+=drag.y-p.y;return}
 const item=e.target.closest('.item');if(item)by('hover').textContent=item.querySelector('title').textContent};
</script></html>"""


def render(folder, out):
    check(
        not out.resolve().is_relative_to(folder.resolve()) and not out.exists(),
        "choose a new separate output folder",
    )
    native, saved, diagnostic = evidence(folder)
    rows = read(folder / "project" / PCB)
    scene, nets, count, holes = drawing(rows)
    stats = native["stats"]
    check(
        count == stats["line_count"] + stats["arc_count"] and holes == stats["vias"],
        "primitive count mismatch",
    )
    name = folder.parent.name + " / " + folder.name
    current = native["reopen"]
    status = (
        "仅供诊断，原生或几何检查有异常" if diagnostic else "重开后走线，未制造放行"
    )
    summary = f"重开飞线 {current['ratlines']}　DRC {current['drc']} 项　·　走线 {stats['total_length_mm']:.2f} mm　·　过孔 {holes}　·　转折 {saved.get('counts', {}).get('bends', '未统计')}"
    static = svg(scene, name, summary, diagnostic)
    interactive = svg(copper(folder / "gerber.zip") + scene, name, summary, diagnostic)
    options = "".join(f"<option>{escape(n)}</option>" for n in nets)
    page = (
        PAGE.replace("__STATUS__", status)
        .replace("__SUMMARY__", summary)
        .replace(
            "__HASH__",
            f"PCB SHA-256　{current['sha']}<br>Gerber SHA-256　{native['gerber']}",
        )
        .replace("__NETS__", options)
        .replace("__SVG__", interactive)
    )
    out.mkdir(parents=True)
    (out / "board.svg").write_text(static, encoding="utf8")
    (out / "index.html").write_text(page, encoding="utf8")
    save(
        out / "view.json",
        {
            "board": current["sha"],
            "gerber": native["gerber"],
            "diagnostic": diagnostic,
            "production_approved": False,
            "segments": count,
            "vias": holes,
            "html": sha(out / "index.html"),
            "svg": sha(out / "board.svg"),
        },
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "folder", type=Path, help="native probe or verified candidate directory"
    )
    parser.add_argument("out", type=Path, help="new independent output directory")
    args = parser.parse_args()
    render(args.folder, args.out)
