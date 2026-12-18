"""Export B10 silk and mask obstacles from an isolated, unlabelled placement."""

import argparse
import base64
import json
import math
import shutil
import sys
import zipfile
from pathlib import Path

from gerbonara import GerberFile
from gerbonara.utils import MM
from scipy.spatial import cKDTree

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
from b10_ground.experiment import PCB, check, cli, invoke_ready, load, save, sha
from electrical import pad_rows
from lq14_board import SPEC, documents, pinmap, table


def hide_labels(raw):
    """Only rewrite visibility of the PCB designators, never the footprint library."""
    i = raw.rindex('{"type":"DOCHEAD"')
    lines = []
    for line in raw[i:].splitlines(keepends=True):
        head, body = line.split("||", 1)
        if json.loads(head)["type"] == "ATTR":
            obj = json.loads(body.rstrip("|\r\n"))
            if obj["key"] == "Designator":
                obj.update(valueVisible=False, keyVisible=False)
                end = body[len(body.rstrip("|\r\n")) :]
                line = head + "||" + json.dumps(obj, separators=(",", ":")) + end
        lines.append(line)
    return raw[:i] + "".join(lines)


def _export(project, uid, work):
    script = work / "export.js"
    script.write_text(
        "const id="
        + json.dumps(uid)
        + """;
const tab=await eda.dmt_EditorControl.openDocument(id);
const ready=await eda.dmt_EditorControl.waitForDocumentReady(tab||id,15000);
if (!ready || ready.ok===false) return {clawDocumentPending:true};
const count=(await eda.pcb_PrimitiveComponent.getAll()).length;
const netlist=await eda.pcb_Net.getNetlist('JLCEDA');
const file=await eda.pcb_ManufactureData.getGerberFile("B10");
if(!file) throw Error("No Gerber file");
const bytes=new Uint8Array(await file.arrayBuffer());
let bin='';
for(let i=0;i<bytes.length;i+=8192) bin+=String.fromCharCode(...bytes.subarray(i,i+8192));
return {count,netlist,data:btoa(bin)};
""",
        encoding="utf8",
    )
    sid = cli("open", "--path", str(project), "--headless", "true")["sessionId"]
    try:
        response = invoke_ready(sid, script)
    finally:
        cli("session", "close", "--session", sid)
    with (work / "gerber.zip").open("xb") as f:
        f.write(base64.b64decode(response.pop("data"), validate=True))
    save(work / "native.json", response)


def _check_layers(docs, cam):
    def objects(ext):
        return GerberFile.open(cam / ("placement." + ext)).objects

    # B10 has four straight edges and four corner arcs, with no board cut-outs.
    width, height, r = SPEC["outline_mm"]
    outline = objects("GKO")
    corners = [
        (width - r, 0),
        (r, 0),
        (0, r),
        (0, height - r),
        (r, height),
        (width - r, height),
        (width, height - r),
        (width, r),
    ]
    edges = {
        (a, b, "Arc" if i % 2 else "Line")
        for i, (a, b) in enumerate(zip(corners, corners[1:] + corners[:1]))
    }
    check(
        len(outline) == 8
        and all(o.unit == MM and o.polarity_dark for o in outline)
        and {((o.x1, o.y1), (o.x2, o.y2), type(o).__name__) for o in outline} == edges
        and all(
            o.clockwise and abs(o.sweep_angle() - math.pi / 2) < 1e-6
            for o in outline
            if type(o).__name__ == "Arc"
        ),
        "B10 CAM outline mismatch",
    )
    check(objects("GTO"), "empty top silk")
    # Ignore the footprint's mechanical cut-outs. Every pad, including NC,
    # must correspond one-to-one with an opening in the exported mask.
    pad_docs = [
        (d, [(h, b) for h, b in rows if h["type"] != "FILL"]) for d, rows in docs
    ]
    centers = [(x, y) for _, _, x, y, *_ in pad_rows(pad_docs)]
    flashes = objects("GTS")
    check(
        len(flashes) == len(centers)
        and all(
            o.unit == MM and type(o).__name__ == "Flash" and o.polarity_dark
            for o in flashes
        ),
        "unexpected mask primitives",
    )
    delta, indices = cKDTree([(o.x, o.y) for o in flashes]).query(centers)
    check(
        len(set(indices)) == len(centers) and max(delta) < 0.0001,
        "mask placement mismatch",
    )
    return len(centers)


def _layers(archive):
    with zipfile.ZipFile(archive) as z:
        for ext in ("GTO", "GTS", "GKO"):
            (name,) = [n for n in z.namelist() if n.endswith("." + ext)]
            yield "placement." + ext, z.read(name)


def _receipt(out):
    source, work, cam = out / "Blank", out / "cam-source", out / "D-template-cam"
    (project,) = source.glob("*.eprj3")
    copy = work / "project" / project.name
    check(sha(project) == sha(copy), "CAM project changed")
    board = source / PCB
    shadow = work / "project" / PCB
    check(
        hide_labels(board.read_bytes().decode("utf8")).encode() == shadow.read_bytes(),
        "CAM copy changed beyond label visibility",
    )
    docs = documents(shadow.read_text(encoding="utf8"))
    head, rows = docs[-1]
    check(list(load(project)["profile"]["pcbs"]) == [head["uuid"]], "CAM UUID mismatch")
    native = load(work / "native.json")
    parts = json.loads(native["netlist"])["components"]
    nets = {
        v["props"]["Designator"]: {p: i["net"] for p, i in v["pinInfoMap"].items()}
        for v in parts.values()
    }
    check(
        native["count"] == len(parts) == len(nets) == 125 and nets == pinmap(rows),
        "CAM netlist mismatch",
    )
    layers = dict(_layers(work / "gerber.zip"))
    check({p.name for p in cam.iterdir()} == set(layers), "ambiguous CAM files")
    check(
        all((cam / name).read_bytes() == payload for name, payload in layers.items()),
        "CAM layers differ from the native export",
    )
    return {
        "blank": sha(board),
        "project": sha(project),
        "copy": sha(shadow),
        "gerber": sha(work / "gerber.zip"),
        "native": sha(work / "native.json"),
        "script": sha(work / "export.js"),
        "components": len(nets),
        "pads": _check_layers(docs, cam),
        "layers": {
            p.relative_to(out).as_posix(): sha(p) for p in sorted(cam.iterdir())
        },
    }


def verify_cam(out: Path):
    record = load(out / "placement-cam.json")
    check(_receipt(out) == record, "stale placement CAM")
    return record


def prepare_cam(out: Path):
    out = out.resolve()
    source, work, cam = out / "Blank", out / "cam-source", out / "D-template-cam"
    check(
        not any(p.exists() for p in (work, cam, out / "placement-cam.json")),
        "CAM batch exists",
    )
    (project,) = source.glob("*.eprj3")
    board = source / PCB
    before = sha(board), sha(project)
    raw = board.read_bytes().decode("utf8")
    head, rows = documents(raw)[-1]
    check(list(load(project)["profile"]["pcbs"]) == [head["uuid"]], "CAM UUID mismatch")
    check(
        not any(
            table(rows, k)
            for k in ("LINE", "ARC", "VIA", "POUR", "POURED", "FILL", "TEARDROP")
        ),
        "expected blank placement",
    )
    copy = work / "project"
    (copy / "pcb").mkdir(parents=True)
    shutil.copyfile(project, copy / project.name)
    (copy / PCB).write_bytes(hide_labels(raw).encode())
    _export(copy / project.name, head["uuid"], work)
    check(before == (sha(board), sha(project)), "CAM source changed")
    cam.mkdir()
    for name, payload in _layers(work / "gerber.zip"):
        (cam / name).write_bytes(payload)
    result = _receipt(out)
    save(out / "placement-cam.json", result)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path, help="new batch containing Blank/")
    parser.add_argument(
        "--verify", action="store_true", help="only verify the existing export"
    )
    args = parser.parse_args()
    print((verify_cam if args.verify else prepare_cam)(args.out))
