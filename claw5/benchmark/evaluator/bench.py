"""CLAW5 bench. Prepare frozen inputs, audit controls and grade native KiCad runs."""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import time
import urllib.request
import zipfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
TOOLS = BASE.parent / ".local" / "kicad" / "bin"
CLI = os.getenv(
    "KICAD_CLI", str(TOOLS / "kicad-cli.exe") if TOOLS.exists() else "kicad-cli"
)
KPY = os.getenv(
    "KICAD_PYTHON", str(TOOLS / "python.exe") if TOOLS.exists() else "python3"
)
REV = "1e999b4eefd5fdfcc90dc376d2882390245a8e0d"
ARCHIVES = {
    "pcb-corpus": (
        f"https://codeload.github.com/punkfab/pcb-corpus/zip/{REV}",
        "b7b72df22bdf3ff421363849c44c6e8d460350b78da312a75d2a821c81ff1c8e",
    ),
    "lq16": (
        "https://gitee.com/JasonYANG170/lanqiao/releases/download/v1.0/"
        "%E7%AC%AC%E5%8D%81%E5%85%AD%E5%B1%8A%E8%93%9D%E6%A1%A5%E6%9D%AF%E7%BB%83%E4%B9%A0%E8%B5%84%E6%BA%90.zip",
        "ae9ccab48ef682de65ef86bfb2412c17cd56a0274f7057781299846a251b109e",
    ),
}


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf8", newline="\n") as f:
        json.dump(data, f, allow_nan=False, ensure_ascii=False, indent=2)
        f.write("\n")


def digest(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def hashes(root):
    return {p.name: digest(p) for p in sorted(root.glob("*")) if p.is_file()}


def archive(key):
    url, sha = ARCHIVES[key]
    dest = BASE / "sources" / (key + ".zip")
    dest.parent.mkdir(exist_ok=True)
    if not dest.exists():
        with urllib.request.urlopen(url, timeout=150) as response, dest.open("xb") as f:
            shutil.copyfileobj(response, f)
    if digest(dest) != sha:
        raise ValueError(f"Source changed: {key}")
    return zipfile.ZipFile(dest)


def materialize(name, files, info, answer=None):
    root = BASE / "cases" / name
    for path, content in [(root, files), (BASE / "references" / name, answer or {})]:
        path.mkdir(parents=True, exist_ok=True)
        for fn, data in content.items():
            dest = path / fn
            if dest.exists() and dest.read_bytes() != data:
                raise ValueError(
                    f"{name}/{fn} differs, preserve it and use a clean directory"
                )
            if not dest.exists():
                dest.write_bytes(data)
        if set(hashes(path)) != set(content):
            raise ValueError(f"Unexpected files in {name}")
    return dict(info, inputs=hashes(root), reference=hashes(BASE / "references" / name))


def prepare(group):
    out = {}
    if group == "K":
        with archive("pcb-corpus") as z:
            prefix = f"pcb-corpus-{REV}/"
            meta = {m["id"]: m for m in json.loads(z.read(prefix + "manifest.json"))}
            for name, spec in read(BASE / "constraints/corpus.json").items():
                code = spec["source"]
                m = meta[code]
                folder = prefix + "boards/" + code + "/"
                common = {
                    fn: z.read(folder + fn)
                    for fn in ["board.kicad_pro", "board.kicad_dru"]
                    if folder + fn in z.namelist()
                }
                if "board.kicad_pro" not in common:
                    raise ValueError(code)
                task = dict(
                    common, **{"board.kicad_pcb": z.read(folder + "unrouted.kicad_pcb")}
                )
                ref = dict(
                    common,
                    **{
                        fn: z.read(folder + fn)
                        for fn in ["board.kicad_pcb", "SOURCE.json"]
                        + [
                            i.split("/")[-1]
                            for i in z.namelist()
                            if i.startswith(folder + "LICENSE")
                        ]
                    },
                )
                info = dict(
                    spec,
                    mode="A",
                    parts=m["footprints"],
                    layers=m["copper_layers"],
                    licence=m["licence"],
                    revision=m["commit"],
                )
                out[name] = materialize(name, task, info, ref)
    else:
        from modules import boards

        with archive("lq16") as z:
            for name, files, spec in boards(z):
                out[name] = materialize(name, files, spec)
    lock = BASE / "constraints" / (group + ".lock.json")
    if lock.exists():
        if read(lock) != out:
            raise ValueError(f"Lock mismatch: {group}")
    else:
        write(lock, out)
    print(group, len(out), "inputs verified")


def learning_root():
    return BASE / "sources" / "learning-v1"


def expansion_root():
    return BASE / "sources" / "expansion-v2"


def catalog(*, learning=False, expansion=False):
    cases = {
        k: v
        for key in ("J", "K")
        if (p := BASE / "constraints" / (key + ".lock.json")).exists()
        for k, v in read(p).items()
    }
    # Local board data are optional. Preserve the versioned J/K suite by default.
    for enabled, lock, prefixes in (
        (learning, learning_root() / "L.lock.json", {"L": 3}),
        (expansion, expansion_root() / "X.lock.json", {"D": 3, "P": 4}),
    ):
        if not enabled:
            continue
        extra = read(lock)
        for name, spec in extra.items():
            if (len(name) != prefixes.get(name[:1]) or not name[1:].isascii()
                    or not name[1:].isdigit() or spec["mode"] != "A"
                    or spec["split"] not in ("dev", "heldout", "practice")):
                raise ValueError("Invalid learning case")
            if name[0] != "L" and spec["tier"] not in ("strict", "fixed", "repair"):
                raise ValueError("Invalid expansion tier")
            for role in ("inputs", "reference"):
                files = set(spec[role])
                if not {"board.kicad_pcb", "board.kicad_pro"} <= files <= {
                    "board.kicad_pcb", "board.kicad_pro", "board.kicad_dru"
                }:
                    raise ValueError("Unexpected learning case files")
        cases.update(extra)
    return cases


def copy_input(name, dest, reference=False):
    local = name.startswith("L")
    expanded = name.startswith(("D", "P"))
    spec = catalog(learning=local, expansion=expanded)[name]
    root = expansion_root() if expanded else learning_root() if local else BASE
    src = root / ("references" if reference else "cases") / name
    expected = spec["reference" if reference else "inputs"]
    if not expected or hashes(src) != expected:
        raise ValueError(f"{name}: missing or modified source")
    dest.mkdir(parents=True)
    for fn in expected:
        if fn.startswith("board.") or fn == "task.json":
            shutil.copyfile(src / fn, dest / fn)


def tally(report):
    violations, opens, parity = (
        report[key] for key in ("violations", "unconnected_items", "schematic_parity")
    )
    if any(not isinstance(items, list) for items in (violations, opens, parity)):
        raise ValueError("DRC details missing")
    if (
        "included_severities" in report
        and set(report["included_severities"]) != {"error", "warning", "exclusion"}
    ) or any(r["key"] == "unconnected_items" for r in report.get("ignored_checks", [])):
        raise ValueError("Incomplete DRC")
    return dict(
        errors=sum(x["severity"] == "error" for x in violations),
        warnings=sum(x["severity"] == "warning" for x in violations),
        excluded=sum(x["severity"] not in ("error", "warning") for x in violations),
        opens=len(opens),
        parity=len(parity),
    )


def inspect_board(path, *, timeout=120):
    start = time.monotonic()
    pro = read(path / "board.kicad_pro").get("board", {}).get("design_settings", {})
    ignored = sorted(
        k for k, v in pro.get("rule_severities", {}).items() if v == "ignore"
    )
    counts = {}
    board = path / "board.kicad_pcb"
    for step in ("refill", "reopen"):
        args = [
            CLI,
            "pcb",
            "drc",
            "--format",
            "json",
            "--severity-all",
            "--all-track-errors",
            "-o",
            str(path / (step + ".json")),
        ]
        if step == "refill":
            args.extend(["--refill-zones", "--save-board"])
        subprocess.run(
            [*args, str(board)], capture_output=True, check=True, timeout=timeout
        )
        counts[step] = tally(read(path / (step + ".json")))
    blocked = (
        "unconnected_items" in ignored
        or bool(pro.get("drc_exclusions"))
        or any(
            v[k]
            for v in counts.values()
            for k in ("errors", "excluded", "opens", "parity")
        )
    )
    result = dict(
        counts,
        ignored=ignored,
        project_exclusions=len(pro.get("drc_exclusions", [])),
        elapsed_s=round(time.monotonic() - start, 3),
        artifacts=hashes(path),
        status="BLOCK" if blocked else "REVIEW",
        score=None,
    )
    write(path / "checks.json", result)
    return result


HARD = {"shorting_items", "tracks_crossing", "unconnected_items", "invalid_outline"}


def finding_key(row):
    # Duplicate() regenerates route IDs. Only fixed errors may carry over, so
    # retain their UUIDs. Compare warnings by description, location and type.
    items = sorted(
        json.dumps({k: v for k, v in item.items()
                    if k != "uuid" or row["severity"] == "error"}, sort_keys=True)
        for item in row["items"]
    )
    data = [row["type"], row["severity"], row["description"], items]
    return hashlib.sha256(json.dumps(data).encode()).hexdigest()


def fixed_keys(report):
    return Counter(finding_key(row) for row in report["violations"]
                   if row["severity"] == "error" and row["type"] not in HARD
                   and row["items"] and all(i.get("uuid") for i in row["items"]))


def route_baseline(replay, blank):
    fixed = fixed_keys(replay) & fixed_keys(blank)
    warnings = Counter(finding_key(r) for r in replay["violations"]
                       if r["severity"] == "warning")
    return dict(fixed=dict(fixed), warnings=dict(warnings))


def compare_routes(folder, baseline, unconnected):
    """Separate regression evidence from KiCad's absolute acceptance status."""
    blocked = bool(unconnected)
    phases = {}
    for phase in ("refill", "reopen"):
        report = read(folder / (phase + ".json"))
        counts = tally(report)
        rows = report["violations"]
        hard = sum(r["type"] in HARD for r in rows)
        ignored = {r["key"] for r in report.get("ignored_checks", [])}
        incomplete = bool(ignored & (HARD | {"clearance"})) or any(
            n >= 199 for n in Counter(r["type"] for r in rows
                                      if r["severity"] == "error").values())
        allowed = Counter(baseline[phase]["fixed"])
        inherited = sum((fixed_keys(report) & allowed).values())
        errors = counts["errors"] - inherited
        warnings = Counter(finding_key(r) for r in rows if r["severity"] == "warning")
        new = sum((warnings - Counter(baseline[phase]["warnings"])).values())
        phases[phase] = dict(inherited=inherited, unmatched_errors=errors,
                             new_warnings=new, hard=hard, incomplete=incomplete,
                             opens=counts["opens"])
        if (hard or incomplete or errors or new or counts["opens"]
                or counts["excluded"] or counts["parity"]):
            blocked = True
    carries_errors = any(p["inherited"] for p in phases.values())
    return dict(status="BLOCK" if blocked else
                "BASELINE_ONLY" if carries_errors else "NO_REGRESSION", phases=phases)


def font_notices(path):
    log = path / "native.log"
    if not log.exists():
        return []
    return sorted(
        {
            line.split("Font ", 1)[1]
            for line in log.read_text(encoding="utf8", errors="replace").splitlines()
            if "Font " in line and "substituting" in line
        }
    )


def worker(*args, timeout=120):
    proc = subprocess.run(
        [KPY, str(BASE / "evaluator/native.py"), *map(str, args)],
        capture_output=True,
        timeout=timeout,
    )
    logdir = Path(args[1])
    if proc.stderr:
        with (logdir / "native.log").open("ab") as log:
            log.write(proc.stderr)
    if proc.returncode:
        raise ValueError(
            proc.stderr.decode("utf8", "replace").strip().splitlines()[-1]
            if proc.stderr
            else "Native worker failed"
        )


def audit(target, names):
    specs = catalog(learning=any(n.startswith("L") for n in names),
                    expansion=any(n.startswith(("D", "P")) for n in names))
    def one(pair):
        name, role = pair
        path = target / name / role
        copy_input(name, path, role != "input")
        try:
            result = inspect_board(path, timeout=420 if name.startswith("D") else 120)
            return (name, role, result)
        except Exception as exc:
            return (name, role, dict(status="INVALID", detail=str(exc)))

    pairs = [
        (n, role)
        for n in names
        for role in ("input", "reference" if n.startswith(("L", "D", "P")) else "human")
        if role == "input" or specs[n]["reference"]
    ]
    result = {}
    with ThreadPoolExecutor(3) as pool:
        for n, role, row in pool.map(one, pairs):
            result.setdefault(n, {})[role] = row
            print(n, role, row["status"], row.get("reopen", row.get("detail")))
    write(target / "audit.json", result)
    if any(
        row["status"] == "INVALID" for case in result.values() for row in case.values()
    ):
        raise RuntimeError("Incomplete audit")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    fixed = sub.add_parser("route-fixed", help="Route blind KiCad projects with placement frozen")
    fixed.add_argument("out", type=Path)
    fixed.add_argument("projects", nargs="+", type=Path)
    fixed.add_argument("--explore-order", action="store_true",help="also evaluate the weighted two-layer schedule")
    fixed.add_argument("--jobs", type=int, choices=range(1, 5), default=2)
    fixed.add_argument("--timeout", type=int, default=60, help="Java budget per multilayer project")
    sub.add_parser("prepare").add_argument("group", choices=["J", "K"])
    sub.add_parser("model-input").add_argument("out", type=Path)
    for action in ["audit", "pack", "grade", "pilot"]:
        cmd = sub.add_parser(action)
        cmd.add_argument("out", type=Path)
        cmd.add_argument("names", nargs="+" if action in ("pack", "grade") else "*")
        if action == "pilot":
            cmd.add_argument(
                "--autoplace",
                action="store_true",
                help="Claw5 v1 netlist-driven J placement",
            )
            cmd.add_argument(
                "--no-style", action="store_true", help="disable local alignment in v1"
            )
            cmd.add_argument("--plans", type=Path)
            cmd.add_argument("--round", type=int, choices=(1, 2, 3))
        if action == "grade":
            cmd.add_argument("--candidate", type=Path, required=True)
    args = parser.parse_args()
    if args.action == "route-fixed":
        from portable.batch import batch

        if not batch(args.projects, args.out, jobs=args.jobs, timeout=args.timeout, explore=args.explore_order):
            raise SystemExit(1)
        return
    if args.action == "prepare":
        return prepare(args.group)
    if args.action == "model-input":
        from trial import model_input

        return model_input(args.out)
    local = any(n.startswith("L") for n in args.names)
    expanded = any(n.startswith(("D", "P")) for n in args.names)
    if (local or expanded) and args.action == "pilot":
        parser.error("Fixed placement cases use pack, audit or grade.")
    if local and not (learning_root() / "L.lock.json").is_file():
        parser.error("Local learning-v1 dataset missing")
    if expanded and not (expansion_root() / "X.lock.json").is_file():
        parser.error("Local expansion-v2 dataset missing")
    cases = catalog(learning=local, expansion=expanded)
    names = args.names or [
        n for n in cases if args.action != "pilot" or n.startswith("J")
    ]
    if not names or len(set(names)) != len(names) or any(n not in cases for n in names):
        parser.error("Need distinct prepared case IDs")
    if args.action == "pilot":
        if args.autoplace and (args.plans or any(not n.startswith("J") for n in names)):
            parser.error("--autoplace requires J tasks without --plans")
        if args.no_style and not args.autoplace:
            parser.error("--no-style requires --autoplace")
    target = args.out.resolve()
    if target.exists():
        parser.error("Choose a new output directory")
    if args.action == "pack":
        for name in names:
            copy_input(name, target / name)
        return
    target.mkdir(parents=True)
    write(
        target / "run.json",
        dict(
            action=args.action,
            names=names,
            kicad=subprocess.check_output([CLI, "version"], text=True).strip(),
            source={n: cases[n]["inputs"] for n in names},
            tools=hashes(BASE / "evaluator"),
        ),
    )
    if args.action == "audit":
        return audit(target, names)
    if args.action == "grade":
        if len(names) != 1:
            parser.error("grade accepts exactly one case")
        name = names[0]
        copy_input(name, target / "input")
        timeout = 420 if name.startswith("D") else 120
        worker("accept", target / "input", args.candidate.resolve(),
               target / "candidate", timeout=timeout)
        checks = inspect_board(target / "candidate", timeout=timeout)
        result = {
            "case": name,
            "submission": digest(args.candidate),
            "font_notices": font_notices(target / "input"),
            "status": checks["status"],
            "score": None,
        }
        if cases[name]["mode"] == "B":
            from trial import validate
            from score import cam

            poses = read(target / "candidate" / "poses.json")
            task = read(target / "input" / "task.json")
            result["mechanical"] = validate(task, poses)
            if result["mechanical"]:
                result["status"] = "BLOCK"
            else:
                result["cam"] = cam(target / "candidate", task, poses, target / "cam")[
                    "status"
                ]
                if result["cam"] == "BLOCK":
                    result["status"] = "BLOCK"
        if local or expanded:
            result["split"] = cases[name]["split"]
            result["profile"] = cases[name]["profile"]
            worker("measure", target / "candidate", target / "routing.json", timeout=timeout)
            result["metrics"] = read(target / "routing.json")
            if result["metrics"]["unconnected"]:
                result["status"] = "BLOCK"
            result["reference_metrics"] = cases[name]["metrics"]
        if expanded:
            spec = cases[name]
            baseline = expansion_root() / "evidence" / name / "baseline.json"
            if digest(baseline) != spec["baseline_sha256"]:
                raise ValueError("Modified baseline")
            result["tier"] = spec["tier"]
            result["comparison"] = compare_routes(
                target / "candidate", read(baseline), result["metrics"]["unconnected"]
            )
            if result["comparison"]["status"] == "BLOCK":
                result["status"] = "BLOCK"
        write(target / "grade.json", result)
        print(result)
    if args.action == "pilot":
        from trial import pilot

        pilot(
            target,
            names,
            args.plans,
            (args.round,) if args.round else (1, 2, 3),
            args.autoplace,
            not args.no_style,
        )


if __name__ == "__main__":
    main()
