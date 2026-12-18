"""Prepare the LQ14F native exam and preflight EasyEDA Pro 2.x ZIP submissions."""

import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import shutil
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]
SPEC = json.loads((ROOT / "constraints/LQ14F.json").read_text(encoding="utf8"))
SOURCE = ROOT / "sources/LQ14F"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def require(test, detail):
    if not test:
        raise ValueError(detail)


def records(z, fn):
    return [
        json.loads(line)
        for line in z.read(fn).decode("utf-8-sig").splitlines()
        if line.strip() and line.strip() != "[]"
    ]


def board(z):
    names = z.namelist()
    require(len(names) == len(set(names)) and z.testzip() is None, "Bad ZIP")
    names = [s for s in names if s.endswith(".epcb")]
    require(len(names) == 1, "Expected one native .epcb")
    return records(z, names[0])


def footprints(z):
    meta = json.loads(z.read("project.json"))
    return Counter(
        (x["title"], sha(z.read(f"FOOTPRINT/{k}.efoo")))
        for k, x in meta["footprints"].items()
    )


def schematic(z):
    meta = json.loads(z.read("project.json"))
    counts = {}
    refs = {}
    for n in sorted(z.namelist()):
        if not n.endswith(".esch"):
            continue
        attrs = defaultdict(dict)
        for x in records(z, n):
            if x[0] == "ATTR":
                attrs[x[2]][x[3]] = x[4]
        before = len(refs)
        for item in attrs.values():
            if not (ref := item.get("Designator")):
                continue
            require(ref not in refs, "Duplicate schematic reference " + ref)
            defaults = meta["devices"][item["Device"]]["attributes"]
            uid = item.get("Footprint") or defaults["Footprint"]
            refs[ref] = meta["footprints"][uid]["title"]
        counts[Path(n).name] = len(refs) - before
    return refs, counts


def source_info():
    for fn, key in SPEC["files"].items():
        require(sha((SOURCE / fn).read_bytes()) == key, "Source changed: " + fn)
    with ZipFile(SOURCE / "Project.zip") as project, ZipFile(SOURCE / "LIB.zip") as lib:
        pcb = board(project)
        other = board(lib)
        refs, counts = schematic(project)
        require(
            len(refs) == 124 and "U19" not in refs and len(counts) == 3,
            "Unexpected starter",
        )
        require(
            not any(r[0] in ("COMPONENT", "LINE", "VIA", "POUR") for r in pcb),
            "Starter changed",
        )
        require(footprints(project) == footprints(lib), "Different library geometry")
        require(
            not any(r[3] for r in other if r[0] == "PAD_NET"), "Unexpected library nets"
        )
        return dict(
            sheets=counts,
            source_parts=len(refs),
            expected_parts=len(refs) + 1,
            footprint_files=sum(footprints(lib).values()),
            library_placements=sum(r[0] == "COMPONENT" for r in other),
            library_pads=sum(r[0] == "PAD_NET" for r in other),
            board_components=0,
            schematic_defaults=refs,
            canvas=next(r[1:4] for r in pcb if r[0] == "CANVAS"),
            outline=next(r[6] for r in pcb if r[0] == "POLY" and r[4] == 11),
        )


def prepare(out):
    info = source_info()
    out.mkdir(parents=True)
    for name in ["14F_EDA设计试题.pdf", "Project.zip"]:
        shutil.copyfile(SOURCE / name, out / name)
    # The library board carries old placements. Retain the original component
    # files and project index; discard all board instances and rendered caches.
    with (
        ZipFile(SOURCE / "LIB.zip") as src,
        ZipFile(out / "LIB.zip", "x", ZIP_DEFLATED) as dest,
    ):
        for fn in src.namelist():
            data = src.read(fn)
            if fn.endswith(".epcb"):
                allowed = {
                    "DOCTYPE",
                    "CANVAS",
                    "LAYER",
                    "LAYER_PHYS",
                    "ACTIVE_LAYER",
                    "PRIMITIVE",
                    "RULE",
                    "RULE_TEMPLATE",
                    "PREFERENCE",
                    "NET",
                    "SILK_OPTS",
                    "PANELIZE",
                    "PANELIZE_STAMP",
                    "PANELIZE_SIDE",
                }
                data = "".join(
                    json.dumps(x, ensure_ascii=False, separators=(",", ":")) + "\n"
                    for x in records(src, fn)
                    if x[0] in allowed
                ).encode()
            if fn.endswith(".efon"):
                data = data.splitlines()[0]
            dest.writestr(fn, data)
    with ZipFile(SOURCE / "LIB.zip") as raw, ZipFile(out / "LIB.zip") as clean:
        require(footprints(raw) == footprints(clean), "Footprint changes")
        require(
            not any(
                x[0] in {"COMPONENT", "PAD_NET", "REUSE_BLOCK", "ATTR", "PROP"}
                for x in board(clean)
            ),
            "Layout leak",
        )
    return dict(
        status="INPUT_VERIFIED",
        files={f.name: sha(f.read_bytes()) for f in out.iterdir()},
        original=info,
        native_editor_reopen=None,
    )


def checks(pcb, info):
    failures = []
    warnings = []
    wanted = dict(info["schematic_defaults"], U19="SOT_DPV")
    if [r[1:4] for r in pcb if r[0] == "CANVAS"] != [info["canvas"]]:
        failures.append("canvas")
    if [r[6] for r in pcb if r[0] == "POLY" and r[4] == 11] != [info["outline"]]:
        failures.append("outline or outline representation changed")
    names = {r[3]: r[8] for r in pcb if r[0] == "ATTR" and r[7] == "Designator"}
    parts = [r for r in pcb if r[0] == "COMPONENT"]
    refs = {names.get(r[1]): r for r in parts}
    if len(parts) != len(refs) or set(refs) != set(wanted):
        failures.append("component inventory")
    if any(r[3] != 1 for r in parts):
        failures.append("bottom placement")
    ox, oy, _ = info["canvas"]
    for ref, (x, y, a) in SPEC["fixed_mm_deg"].items():
        r = refs.get(ref)
        if (
            not r
            or abs((r[4] - ox) * 0.0254 - x) > 0.001
            or abs((r[5] - oy) * 0.0254 - y) > 0.001
            or (a is not None and r[6] % 360 != a)
        ):
            failures.append("fixed " + ref)
    lines = [r for r in pcb if r[0] == "LINE" and r[4] in (1, 2)]
    vias = [r for r in pcb if r[0] == "VIA"]
    if not lines:
        failures.append("no routing")
    if any(r[9] < SPEC["min_width_mil"] for r in lines):
        failures.append("track width")
    if any(
        r[7] < SPEC["via_mil"]["drill_min"] or r[8] < SPEC["via_mil"]["diameter_min"]
        for r in vias
    ):
        failures.append("via size")
    if {r[4] for r in pcb if r[0] == "POUR" and r[3] == "GND"} != {1, 2}:
        failures.append("GND pour boundaries")
    if any(
        r[3] in {f"C{io}_{i}" for io in ("IN", "OUT") for i in range(1, 5)}
        for r in vias
    ):
        warnings.append("U14/CN5 vias")
    return dict(
        parts=len(parts),
        tracks=len(lines),
        vias=len(vias),
        failures=failures,
        warnings=warnings,
    )


def preflight(candidate):
    info = source_info()
    with ZipFile(candidate) as z:
        result = checks(board(z), info)
        refs, _ = schematic(z)
        if refs != dict(info["schematic_defaults"], U19="SOT_DPV"):
            result["failures"].append("schematic footprint mapping")
    return dict(
        status="BLOCK" if result["failures"] else "REVIEW",
        **result,
        sha256=sha(candidate.read_bytes()),
        score=None,
        native_drc=None,
        ratlines=None,
        pending=[
            "native reopen, full DRC and ratlines",
            "differential pairs, clearance and stack",
            "symbol, pad geometry, schematic and .enet parity",
            "CAM GND connectivity and silkscreen",
        ],
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", required=True, type=Path)
    group = cli.add_mutually_exclusive_group(required=True)
    group.add_argument("--prepare", type=Path)
    group.add_argument("--candidate", type=Path)
    args = cli.parse_args()
    if args.out.exists():
        cli.error("New report path required")
    result = prepare(args.prepare) if args.prepare else preflight(args.candidate)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x", encoding="utf8") as stream:
        json.dump(result, stream, indent=2, ensure_ascii=False)
    print(result["status"])
