"""Post-selection, two-board review of final *teardrop* copper. No routing entry points."""

import argparse
from collections import Counter
import html
import json
from pathlib import Path
import re
from zipfile import ZipFile

from validate import HOME, PCB, check, check_initial, load, sha
from pcb_channels import compare_lanes
from pcb_transfer import compare
from pcb_accept import metrics
from teardrops import audit, PROFILE
from viewer import render, PAGE, progress


def measured(root, target):
    folder = root / "teardrops"
    stop = load(root / "stop.json")
    check(
        stop["state"] == "TARGET_MET" and stop["selected"] == root.name + "/teardrops",
        "unselected project",
    )
    record = audit(root, root)
    check(
        record == load(folder / "checklist.json")
        and sha(folder / "checklist.json") == stop["checklist"]
        and record["state"] == "TARGET_MET"
        and len(record["checks"]) == 28
        and all(r["passed"] for r in record["checks"]),
        "original checklist",
    )
    manifest = load(root / "input.json")
    check(
        manifest["blank"] == target["blank"]
        and manifest["electrical"] == target["electrical"]
        and record["profile_sha256"] == target["profile"] == sha(PROFILE),
        "different constraints",
    )
    check_initial(folder)
    check(
        record["board"] == stop["board"]
        and record["coverage"]["checked"] == sum(record["counts"].values())
        and all(record["counts"][k] > 0 for k in ("pad", "via", "tee")),
        "finish coverage",
    )
    archive = root / ("B10-" + root.name + "-teardrops.zip")
    check(
        archive.name == stop["archive"] and sha(archive) == stop["archive_sha256"],
        "archive drift",
    )
    with ZipFile(archive) as z:
        check(
            len(z.namelist()) == 2
            and all(
                z.read(p.relative_to(folder / "project").as_posix()) == p.read_bytes()
                for p in [
                    next((folder / "project").glob("*.eprj3")),
                    folder / "project" / PCB,
                ]
            ),
            "archive content",
        )
    electrical = load(folder / "electrical.json")
    check(
        electrical["status"] == "CAM_PASS"
        and len(electrical["metrics"]) == 2
        and all(
            not z["foreign_nets"]
            and not z["guard_gap_mm"]
            and not any(s["vias"] for s in z["signals"].values())
            for z in electrical["metrics"].values()
        ),
        "crystal",
    )
    g = load(folder / "saved.json")
    check(
        len(g["match_groups"]) == 2
        and all(v["within_limit"] for v in g["match_groups"]),
        "pairs",
    )
    return record


def targets(t, stats, ground, previous, comparison):
    """Additional goals do not offset original gates or any pair or layer regression."""
    lanes = stats["parallel"]
    check(
        len(lanes["pairs"]) == t["pairs"]
        and len(comparison["lanes"]["pairs"]) == t["pairs"],
        "lane inventory",
    )
    values = dict(
        ordered_mm=lanes["ordered"],
        reverse_mm=lanes["reverse"],
        tight_mm=lanes["tight"],
        worse_pairs=len(comparison["lanes"]["regressions"]),
        arcs=stats["arcs"],
        effective_turns=round(stats["bends"] + stats["sweep"] / 45, 6),
    )
    for mode in ("normal", "fine", "no_shells"):
        for name in ("p90_mm", "worst_mm"):
            values[mode + "_" + name] = ground[mode][name]
    rows = []
    for k, v in values.items():
        sign = "min_" if k == "ordered_mm" else "max_"
        bound = t[sign + k]
        gap = max(0.0, bound - v if sign == "min_" else v - bound)
        rows.append(
            dict(
                metric=k,
                actual=v,
                limit=bound,
                op=">=" if sign == "min_" else "<=",
                gap=round(gap, 7),
                passed=gap < 1e-7,
            )
        )
    improvement = max(
        previous[m][k] - ground[m][k] for m in previous for k in ("p90_mm", "worst_mm")
    )
    rows.append(
        dict(
            metric="ground_gain_mm",
            actual=round(improvement, 6),
            limit=0.05,
            op=">=",
            gap=round(max(0.0, 0.05 - improvement), 7),
            passed=improvement >= 0.05 - 1e-7,
        )
    )
    return rows


def overlay(plan):
    palette = dict(
        ground="#4bd5ad", supply="#ffb657", critical="#fa8585", bus="#91baff"
    )
    output = []
    for r in plan["reservations"]:
        x, y, u, v = r["box"]
        title = html.escape(" / ".join(r["nets"]))
        color = palette[r["kind"]]
        output.append(
            f'<rect x="{x}" y="{60 - v}" width="{u - x}" height="{v - y}" fill="{color}" '
            f'fill-opacity=".42" stroke="{color}" stroke-width=".045"><title>L{r["layer"]} · {title}</title></rect>'
        )
    return '<g class="reserved">' + "".join(output) + "</g>"


def page(images, stats, names, result, checklist, plan):
    a, b = [v["parallel"] for v in stats]
    b0, b1 = (v["ordered"] for v in (a, b))
    reg = len(result["lanes"]["regressions"])
    lines = []
    for row in result["lanes"]["pairs"]:
        name = html.escape(" / ".join(row["pair"]))
        cells = "".join(
            f"<td>{row[k]:+.3f}</td>" for k in ("ordered", "reverse", "tight")
        )
        lines.append(f"<tr><td>{name}</td>{cells}</tr>")
    rows = []
    for mode, caption in [
        ("normal", "普通"),
        ("fine", "精细"),
        ("no_shells", "不依赖外壳"),
    ]:
        u, v = [item["ground"][mode] for item in result["copper"]]
        change = result["ground"][mode]
        rows.append(
            f"<tr><td>{caption}</td><td>{u['p90_mm']:.3f} → {v['p90_mm']:.3f}</td>"
            f"<td>{u['worst_mm']:.3f} → {v['worst_mm']:.3f}</td>"
            f"<td>{change['shorter']} / {change['same']} / {change['longer']}</td></tr>"
        )
    org = result["organization"]
    status = "跨版目标通过" if not result["failed"] else "保留旧版"
    issues = result["failed"] + result["board"]["style_issues"]
    verdict = (
        "未通过项为 " + html.escape(", ".join(issues))
        if issues
        else "逐层几何和逐脚回流比较通过"
    )
    proof = "已比对独立空板重跑" if "reproduction" in result else "本页未附空板复现"
    summary = f"""<section><h2>最终铜面 · {status}</h2>
    <p>{verdict}。新增量化目标 {sum(row["passed"] for row in result["checks"])} / {len(result["checks"])}。{proof}。丝印 {html.escape(checklist["ink"])}，未放行生产。</p>
    <p>规划中有 {org["multi"]} 个多器件模块，{org["nets"]["internal"]} 条模块内网络，{org["nets"]["cross"]} 条跨模块网络。共 {org["groups"]} 个调度组。</p>
    <p>同序并行 {b0:.3f} → {b1:.3f} mm　偏近 {a["tight"]:.3f} → {b["tight"]:.3f} mm　逆序 {a["reverse"]:.3f} → {b["reverse"]:.3f} mm　{reg} 对退步</p>
    <p>按同层轴向直段的投影并集计算。规划图显示新版本寻路前的软预留，不能代替实际铜面或串扰验证。绿色为接地、黄色为供电、红色为关键网络、蓝色为总线。</p>
    <details><summary>逐对变化量（mm）</summary><table><tr><th>邻线</th><th>同序</th><th>逆序</th><th>偏近</th></tr>{"".join(lines)}</table></details>
    <h3>地脚至主地铜的路径（mm）</h3>
    <table><tr><th>模型</th><th>P90</th><th>最差路径</th><th>缩短 / 不变 / 变长</th></tr>{"".join(rows)}</table>
    </section>"""
    fixed = progress(checklist, names[1]).replace("布线达标", "原 28 项通过")
    document = PAGE.replace("<main></main>", "<main></main>" + summary + fixed)
    document = document.replace("IMAGES", "".join(images)).replace(
        "STATS", json.dumps(stats).replace("<", r"\u003c")
    )
    document = document.replace("NAMES", json.dumps(names)).replace(
        "双层走线</option>",
        '双层走线</option><option value="planning">通道预留</option>',
    )
    document = document.replace(
        "</style>",
        ".reserved,.planning .base{display:none}.planning .reserved{display:block}.planning .trace,.planning .hole{opacity:.23}</style>",
        1,
    )
    document = document.replace(
        "历史板只用于事后对照。",
        "两侧均为泪滴版。总线模式下顶层为虚线，底层为实线。切换到通道预留可查看新规划在两块板上的位置。",
    )
    return document


def review(d, rule, reproduction=None):
    t = load(rule)
    label, suffix = t["baseline"].split("/")
    check(
        suffix == "teardrops"
        and re.fullmatch("[A-Za-z0-9_-]+", label)
        and label != d.name,
        "baseline",
    )
    old = HOME / label
    roots = [old, d]
    names = [r.name + "/teardrops" for r in roots]
    folders = [r / "teardrops" for r in roots]
    records = [measured(root, t) for root in roots]
    check(records[0]["board"] == t["baseline_board"], "baseline changed")
    meta = load(d / "input.json")
    check(
        "co_plan" in meta and all(meta[k] == t[k] for k in ("nets", "parts")),
        "missing plan",
    )
    for key in (
        "pads-only.txt",
        "width.txt",
        "computed-pairs.json",
        "poses.json",
        "channels.json",
        "grid.txt",
    ):
        check(sha(old / key) == sha(d / key), "different inputs " + key)
    contract = load(d / "modules.json")
    plan = load(d / "corridors.json")
    bundle = load(d / "channels.json")["joint"]
    stats, images = [], []
    mask = overlay(plan)
    for i, f in enumerate(folders):
        sample, drawing = render(f, load(f / "access-normal.json"), bundle)
        check(
            sample["arc_cam"] == sample["arcs"]
            and sample["parallel"]["board"] == records[i]["board"],
            "arc coverage",
        )
        images.append(f'<g id="b{i}">' + drawing + mask + '<g class="focus"></g></g>')
        stats.append(sample)
    changes = {}
    for i, m in enumerate(("normal", "fine", "no_shells")):
        a, b = [load(f / ("access-" + m + ".json")) for f in folders]
        check(
            a["step"] == b["step"] == t["grid_mm"][i]
            and a["pins"].keys() == b["pins"].keys()
            and len(b["pins"]) == t["ground_pins_per_model"],
            "ground terminals",
        )
        deltas = {
            k: round(b["pins"][k]["mm"] - p["mm"], 5) for k, p in a["pins"].items()
        }
        changes[m] = dict(
            shorter=sum(x < 0 for x in deltas.values()),
            longer=sum(x > 0 for x in deltas.values()),
            same=sum(x == 0 for x in deltas.values()),
            delta_mm=deltas,
        )
    result = dict(
        policy=sha(rule),
        control=names[0],
        trial=names[1],
        production_approved=False,
        board=compare(*folders),
        lanes=compare_lanes(*(s["parallel"] for s in stats)),
        ground=changes,
        copper=[
            dict(
                board=r["board"],
                gerber=r["gerber"],
                counts=r["counts"],
                ground=r["ground"],
                arcs=s["arcs"],
                arc_cam=s["arc_cam"],
                sweep=s["sweep"],
                parallel=s["parallel"],
                style=metrics(load(f / "saved.json")),
            )
            for f, r, s in zip(folders, records, stats)
        ],
        organization=dict(
            multi=sum(len(v["members"]) > 1 for v in contract["modules"].values()),
            units=len(contract["modules"]),
            nets=Counter(r["scope"] for r in contract["nets"].values()),
            reservations=Counter(r["kind"] for r in plan["reservations"]),
            conflicts=len(plan["conflicts"]),
            groups=len(plan["schedule"]),
            reassigned=plan["reassigned"],
            rejected=plan["rejected_bundles"],
        ),
    )
    if reproduction:
        from return_map import verify_reproduction

        check(re.fullmatch("[A-Za-z0-9_-]+", reproduction), "invalid reproduction")
        result["reproduction"] = verify_reproduction(d, HOME / reproduction, PROFILE)
    result["checks"] = targets(
        t, stats[1], records[1]["ground"], records[0]["ground"], result
    )
    failed = [r["metric"] for r in result["checks"] if not r["passed"]]
    if not result["board"]["eligible"]:
        failed.append("cross_version_comparison")
    result.update(failed=failed, state="RETAIN_BASELINE" if failed else "TARGET_MET")
    return result, page(images, stats, names, result, records[1], plan)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("batch")
    cli.add_argument("targets", type=Path)
    cli.add_argument(
        "--reproduction",
        help="bind an independent blank rerun and check the resume chain",
    )
    cli.add_argument("--verify", action="store_true")
    args = cli.parse_args()
    check(re.fullmatch("[A-Za-z0-9_-]+", args.batch), "batch id")
    root = HOME / args.batch
    result, document = review(root, args.targets, args.reproduction)
    out = root / "co-review.json"
    view = root / "index.html"
    if args.verify:
        check(
            load(out) == result and view.read_text(encoding="utf8") == document,
            "changed result",
        )
    else:
        check(not out.exists() and not view.exists(), "choose unused outputs")
        with out.open("x", encoding="utf8") as stream:
            json.dump(result, stream, indent=2, allow_nan=False)
        with view.open("x", encoding="utf8") as stream:
            stream.write(document)
    print(result["state"], result["failed"], result["organization"])
    raise SystemExit(int(bool(result["failed"])))
