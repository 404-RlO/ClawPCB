"""Compare two three-run trials using their archived Gerbers and independent DRC results."""

import argparse
from pathlib import Path
import re
import html
from statistics import median
from bench import read, catalog, digest, write
from score import copper, verify


def paths(layer):
    result = []
    for poly in copper(layer):
        if poly.geom_type != "Polygon":
            raise ValueError("Expected polygonal copper")
        for ring in [poly.exterior, *poly.interiors]:
            result.append(
                "M"
                + " ".join(f"{x - 100:.3f},{-y - 50:.3f}" for x, y in ring.coords)
                + "Z"
            )
    return "".join(result)


def board_svg(cam, task):
    w, h, r = [x * 0.0254 for x in task["size_mil"]]
    layers = ["B"] + (["In2", "In1"] if task["layers"] == 4 else []) + ["F"]
    svg = [
        f'<svg role="img" aria-label="PCB" viewBox="-1 -1 {w + 2} {h + 2}">',
        f'<rect width="{w}" height="{h}" rx="{r}" fill="#102b31" stroke="#85acaa" stroke-width=".09"/>',
    ]
    for k in layers:
        path = paths(cam / f"board-{k}_Cu.gbr")
        svg.append(f'<path class="{k}" fill-rule="evenodd" d="{path}"/>')
    for kind in ["PTH", "NPTH"]:
        drl = (cam / f"board-{kind}.drl").read_text(encoding="utf8")
        diameters = dict(re.findall(r"^T(\d+)C([.\d]+)", drl, re.M))
        for line in drl.splitlines():
            if m := re.fullmatch(r"T(\d+)", line):
                radius = float(diameters[m[1]]) / 2
            if m := re.fullmatch(r"X([.\d-]+)Y([.\d-]+)", line):
                svg.append(
                    f'<circle cx="{float(m[1]) - 100:.3f}" cy="{-float(m[2]) - 50:.3f}" r="{radius}" fill="#030b10"/>'
                )
    return "".join(svg) + "</svg>"


def collect(folder, cam, name):
    path = folder / "candidate"
    controls = read(folder / "trial.json")
    task = read(folder / "task.json")
    if (
        controls["case"] != name
        or digest(folder / "task.json") != catalog()[name]["inputs"]["task.json"]
    ):
        raise ValueError("Case mismatch")
    assessment = read(cam / "assessment.json")
    if assessment["source"] != digest(path / "board.kicad_pcb"):
        raise ValueError("CAM input mismatch")
    for fn, sha in assessment["artifacts"].items():
        if digest(cam / fn) != sha:
            raise ValueError("CAM changed")
    passed = (
        verify(path)
        and assessment["status"] == "REVIEW"
        and controls["status"] == "REVIEW"
    )
    drc = read(path / "reopen.json")
    checks = read(path / "checks.json")["reopen"]
    metrics = read(path / "metrics.json")
    issues = [x["type"] for x in drc["violations"] if x["severity"] == "error"]
    issues.extend(assessment["opens"] + assessment["mechanical"])
    row = dict(
        case=name,
        trial=controls["seed"],
        method=controls["method"],
        status="REVIEW" if passed else "BLOCK",
        issues=issues,
        length=metrics["length_mm"],
        vias=metrics["vias"],
        seconds=controls["total_s"],
        board=assessment["source"],
        **checks,
    )
    return row, board_svg(cam, task)


def render(name, records, title):
    count = sum(r["status"] == "REVIEW" for r, _ in records)
    lengths = [r["length"] for r, _ in records if r["status"] == "REVIEW"]
    typical = f"{median(lengths):.1f} mm" if lengths else "—"
    rows = [
        f"<article><h3>{title} · {count}/3</h3><p>通过初筛的板子走线中位数 {typical}</p>"
    ]
    for rec, svg in records:
        i = rec["trial"]
        ok = rec["status"] == "REVIEW"
        flag = "待复核" if ok else "未通过"
        reason = html.escape(" · ".join(rec["issues"]))
        rows.append(f'''<div data-run="{i}">{svg}<b class="{rec["status"]}">{flag}</b>
        <strong>{rec["length"]:.1f} mm · {rec["vias"]} 个过孔</strong>
        <p>飞线 {rec["opens"]}　错误 {rec["errors"]}　警告 {rec["warnings"]}　{rec["seconds"]:.1f} 秒</p>
        <code>{reason}</code></div>''')
    return "".join(rows) + "</article>"


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("manifest", type=Path)
    cli.add_argument("out", type=Path)
    args = cli.parse_args()
    data = read(args.manifest)
    base = args.manifest.parent
    template = Path(__file__).with_name("report.html").read_text(encoding="utf8")
    summaries = []
    sections = []
    for name, spec in catalog().items():
        if spec["mode"] != "B":
            continue
        sections.append(
            f'<section><h2>{name}　{html.escape(spec["title"])} · {spec["parts"]} 个器件 · {spec["layers"]} 层</h2><div class="pair">'
        )
        for key in ["codex", "search"]:
            run = data[key]
            root = base / run.get(name, run["default"]) / name
            records = [
                collect(root / str(i), base / data["cam"] / key / name / str(i), name)
                for i in [1, 2, 3]
            ]
            if [r[0]["trial"] for r in records] != [1, 2, 3]:
                raise ValueError("Inconsistent trial indices")
            sections.append(render(name, records, html.escape(run["label"])))
            summaries.extend(r for r, _ in records)
        sections.append("</div></section>")
    args.out.mkdir(parents=True)
    write(args.out / "trials.json", summaries)
    doc = template.replace("<!--BOARDS-->", "\n".join(sections))
    (args.out / "index.html").write_text(doc, encoding="utf8")


if __name__ == "__main__":
    main()
