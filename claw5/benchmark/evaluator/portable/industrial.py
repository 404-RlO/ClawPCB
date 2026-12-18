"""Fixed-layout multilayer routing probe. Only a fresh, unrouted project is valid.

The Java budget covers startup, routing and SES export. KiCad replay, refill,
reopen and full connectivity counting are separate and never skipped on timeout
if Freerouting saved a usable partial session.
"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parents[1]))
import bench
sys.path.pop(0)


# Scope deliberately limited to KiCad's indented Specctra export. Unrecognised
# formatting passes through unchanged. These paths depict component artwork,
# not physical obstacles. Leave even the image polygons and keepouts alone.
_LIBRARY = re.compile(r"(?m)^  \(library *\r?\n(?s:.*?)^  \)\r?$")
_IMAGE = re.compile(r"(?m)^    \(image [^\r\n]+\r?\n(?s:.*?)^    \)\r?$")
_DRAWING = re.compile(
    r"(?m)^      \(outline \(path signal [-+0-9.eE \t\r\n]+\)\)[ \t]*\r?\n"
)


def compact_dsn(source):
    """Omit graphic lines only in the temporary fixed-placement DSN."""
    count = 0

    def image(match):
        nonlocal count
        result, n = _DRAWING.subn("", match[0])
        count += n
        return result

    return _LIBRARY.sub(lambda m: _IMAGE.sub(image, m[0]), source), count


def enforce_clearance(source, minimum_mm):
    """KiCad exports class clearance even when below its board-wide minimum.

    Only unqualified copper clearance inside rule blocks is adjusted. Do not
    change fixed SMD-to-SMD exceptions or round a stricter class down.
    """
    from decimal import Decimal

    if not minimum_mm:
        return source, 0
    if not re.search(r"(?m)^  \(unit um\)\r?$", source):
        raise ValueError("Expected KiCad DSN in micrometres")
    floor = Decimal(str(minimum_mm)) * 1000
    if not floor.is_finite() or floor < 0:
        raise ValueError("Invalid minimum clearance")
    count = 0

    def rule(block):
        def raise_minimum(match):
            nonlocal count
            if Decimal(match[2]) >= floor:
                return match[0]
            count += 1
            return match[1] + format(floor.normalize(), "f") + ")"

        return re.sub(r"(?m)^([ ]+\(clearance )(\d+(?:\.\d+)?)\)(?=\r?$)",
                      raise_minimum, block[0])

    return re.sub(r"(?m)^( +)\(rule\r?\n(?s:.*?)^\1\)\r?$", rule, source), count


def session_state(log, session):
    """Reject swallowed exceptions. A timed out job can save a real partial SES."""
    if re.search(r"(?m)\bERROR\s|NegativeArraySizeException|OutOfMemoryError", log):
        raise ValueError("Freerouting reported an error, see router.log")
    states = re.findall(r"finished with state: (\w+)", log)
    if not states or states[-1] not in {"COMPLETED", "TIMED_OUT"}:
        raise ValueError("Missing or invalid Freerouting completion state")
    if not re.search(rb"(?m)^[ \t]*\(wire\s", session):
        raise ValueError("No routed wires in SES")
    return states[-1]


def _stage(source, dest):
    dest.mkdir(parents=True)
    for ext in ("pcb", "pro", "dru"):
        path = source / ("board.kicad_" + ext)
        if ext != "dru" or path.is_file():
            shutil.copyfile(path, dest / path.name)


def _native(folder):
    """KiCad Python subprocess. DRC lists can stop at 499 unconnected entries."""
    import atexit
    import pcbnew as p
    import wx

    sink = wx.LogStderr()
    old = wx.Log.SetActiveTarget(sink)
    atexit.register(wx.Log.FlushActive)
    board = p.LoadBoard(str(folder / "board.kicad_pcb"))
    board.BuildConnectivity()

    def fingerprint(fp):
        xy = fp.GetPosition()
        pads = sorted(
            (u.GetNumber(), u.GetNetname(), u.GetPosition().x, u.GetPosition().y,
             u.GetSizeX(), u.GetSizeY(), u.GetDrillSizeX(), u.GetDrillSizeY())
            for u in fp.Pads()
        )
        return (fp.GetReference(), fp.GetFPIDAsString(), xy.x, xy.y,
                fp.GetOrientationDegrees(), fp.GetLayer(), pads)

    layout = sorted(map(fingerprint, board.GetFootprints()))
    bench.write(folder / "count.json", dict(
        layout=hashlib.sha256(json.dumps(layout).encode()).hexdigest(),
        layers=board.GetCopperLayerCount(),
        unconnected=board.GetConnectivity().GetUnconnectedCount(False),
        route_items=len(list(board.GetTracks())),
    ))


def _count(folder):
    with (folder / "native.log").open("ab") as log:
        subprocess.run([bench.KPY, "-B", str(HERE), "--count", str(folder)],
                       check=True, timeout=240, stdout=log, stderr=log)
    return bench.read(folder / "count.json")


def _pin_rules(folder, frozen):
    # pcbnew.SaveBoard can upgrade project defaults and re-encode exclusions.
    # Always grade the replay against the exact, hash-pinned input sidecars.
    for name in ("board.kicad_pro", "board.kicad_dru"):
        if name not in frozen:
            continue
        if bench.digest(folder / name) != frozen[name]:
            raise ValueError("Project changed during replay")
        shutil.copyfile(folder / name, folder / "candidate" / name)


def _route(folder, timeout, heap_mb, result):
    raw, work = folder / "route.dsn", folder / "work.dsn"
    bench.worker("dsn", folder, raw)
    text, n = compact_dsn(raw.read_bytes().decode("utf8"))
    rules = bench.read(folder / "board.kicad_pro")["board"]["design_settings"]["rules"]
    text, changed = enforce_clearance(text, rules.get("min_clearance"))
    result["clearance_floors"] = changed
    work.write_bytes(text.encode("utf8"))
    tool = bench.BASE.parent / ".local/freerouting-2.6.0"
    java = os.getenv("BENCH_JAVA") or (tool / "java-path.txt").read_text(
        encoding="utf-8-sig").strip()
    jar = Path(os.getenv("BENCH_JAR", tool / "freerouting.jar")).resolve()
    ses = folder / "route.ses"
    # Freerouting starts its timer after DSN loading. Reserve a quarter of
    # the process budget for import, cooperative cancellation and SES export.
    clock = time.strftime("%H:%M:%S", time.gmtime(timeout * 3 // 4))
    cmd = [
        java, f"-Xmx{heap_mb}m", "-jar", str(jar), "-de", str(work), "-do", str(ses),
        "--router.autorouter.max_passes=3", "--router.max_threads=1",
        "--router.autorouter.item_order_seed=1", "--router.fanout.enabled=false",
        "--router.optimizer.enabled=false", "--router.job_timeout=" + clock,
        "--gui.enabled=false", "--api_server.enabled=false",
        "--usage_and_diagnostic_data.disable_analytics=true",
        "--logging.file.enabled=false", "--user_data_path=" + str(folder / "settings"),
    ]
    result.update(graphic_paths=n, raw_dsn=bench.digest(raw),
                  work_dsn=bench.digest(work), jar=bench.digest(jar), clock=clock)
    bench.write(folder / "plan.json", dict(
        command=cmd, timeout_s=timeout, inputs=result["inputs"],
        goal="fixed layout and rules, no DRC errors or opens on refill and reopen",
    ))
    start = time.monotonic()
    path = folder / "router.log"
    with path.open("xb") as log:
        subprocess.run(cmd, cwd=folder, stdout=log, stderr=subprocess.STDOUT,
                       check=True, timeout=timeout)
    result["java_s"] = round(time.monotonic() - start, 2)
    result["state"] = session_state(path.read_text(encoding="utf8", errors="replace"),
                                    ses.read_bytes() if ses.is_file() else b"")
    bench.worker("import", folder, ses, timeout=240)
    bench.worker("accept", folder, folder / "routed.kicad_pcb",
                 folder / "candidate", timeout=240)


def run(source, output, *, timeout=60, heap_mb=1400):
    """Stage board.kicad_* from a blind directory. Never read a reference."""
    if not 5 <= timeout < 86400 or not 128 <= heap_mb <= 1536:
        raise ValueError("Invalid Java budget")
    source, output = Path(source).resolve(), Path(output).resolve()
    start = time.monotonic()
    _stage(source, output)
    result = dict(status="INVALID", hard=False, inputs=bench.hashes(output))
    blank, candidate = output / "blank", output / "candidate"
    try:
        original = _count(output)
        if original["layers"] <= 2 or original["route_items"]:
            raise ValueError("Expected an unrouted multilayer board")
        _stage(output, blank)
        _route(output, timeout, heap_mb, result)
        _pin_rules(output, result["inputs"])
        for label, path in (("checks", candidate), ("baseline", blank)):
            result[label] = bench.inspect_board(path, timeout=240)
            result[label]["native"] = _count(path)
        checks = result["checks"]
        before, after = result["baseline"]["native"], checks["native"]
        fixed = before["layout"] == original["layout"] == after["layout"]
        rules = all(bench.digest(candidate / f) == h
                    for f, h in result["inputs"].items() if f != "board.kicad_pcb")
        hard = (fixed and rules and not after["unconnected"]
                and checks["status"] == "REVIEW" and result["state"] == "COMPLETED")
        result.update(hard=hard, status="REVIEW" if hard else "BLOCK",
                      layout=after["layout"], fixed=fixed, rules_unchanged=rules,
                      opens=after["unconnected"], initial_opens=before["unconnected"],
                      geometry=bench.read(candidate / "metrics.json"))
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        result.update(failure=type(exc).__name__, reason=str(exc))
    result["elapsed_s"] = round(time.monotonic() - start, 2)
    bench.write(output / "result.json", result)
    return result


if __name__ == "__main__":
    if sys.argv[1:2] == ["--count"]:
        _native(Path(sys.argv[2]))
    else:
        parser = argparse.ArgumentParser(description=__doc__)
        parser.add_argument("source")
        parser.add_argument("output")
        parser.add_argument("--timeout", type=int, default=60)
        parser.add_argument("--heap-mb", type=int, default=1400)
        report = run(**vars(parser.parse_args()))
        print(report["status"], report.get("opens"), report.get("reason", ""))
        sys.exit(0 if report["hard"] else 1)
