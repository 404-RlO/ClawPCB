"""B10 crystal rules. Plan from an unrouted PCB or audit a routed PCB without modifying it."""

import argparse
import hashlib
import json
import re
import sys
from itertools import pairwise
from pathlib import Path

import numpy as np
import shapely as sh

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE.parents[2] / "scripts")]
from lq14_board import designators, documents, pinmap, table
from pcb_electrical import parse, plan, require, verify
from pcb_fillet import curve

MM = 0.0254
PROFILE = HERE.parents[1] / "constraints/LQ14F-B10.electrical.json"


def digest(payload):
    return hashlib.sha256(payload).hexdigest()


def identify(docs):
    """B10 GD32F103RCT6 oscillator pin pairs. Do not rely on X/Y/U designators."""
    rows = docs[-1][1]
    pins = pinmap(rows)
    refs = designators(rows)
    titles = {
        h["uuid"]: table(r, "META")[0][1]["title"]
        for h, r in docs
        if h["docType"] in ("FOOTPRINT", "DEVICE") and table(r, "META")
    }

    def library(field):
        return {
            refs[b["parentId"]]: titles[b["value"]]
            for _, b in table(rows, "ATTR")
            if b["key"] == field and b["parentId"] in refs and b["value"] in titles
        }

    devices = library("Device")
    footprints = library("Footprint")
    controllers = [ref for ref, v in devices.items() if v == "GD32F103RCT6"]
    require(len(controllers) == 1, "expected one GD32F103RCT6")
    anchor = controllers[0]

    def match(pair, pattern, optional=False):
        refs = [
            ref
            for ref, v in pins.items()
            if sorted(v.values()) == sorted(pair)
            and re.match(pattern, footprints.get(ref, ""))
        ]
        if optional and not refs:
            return None
        require(len(refs) == 1, "ambiguous or missing component " + str(pair))
        return refs[0]

    found = []
    for name, ports in (("LXTAL", ["3", "4"]), ("HXTAL", ["5", "6"])):
        nets = [pins[anchor][k] for k in ports]
        found.append(
            {
                "id": name,
                "anchor": anchor,
                "pins": ports,
                "nets": nets,
                "crystal": match(nets, r"^(CRYSTAL-|FC-135)"),
                "loads": [match([net, "GND"], r"^C[0-9]") for net in nets],
                "feedback": match(nets, r"^R[0-9]", True),
            }
        )
    return found


def pad_rows(docs):
    rows = docs[-1][1]
    refs = designators(rows)
    pins = pinmap(rows)
    libs = {h["uuid"]: r for h, r in docs if h["docType"] == "FOOTPRINT"}
    links = {
        v["parentId"]: v["value"]
        for _, v in table(rows, "ATTR")
        if v["key"] == "Footprint"
    }
    canvas = table(rows, "CANVAS")[0][1]

    def rot(x, y, a):
        require(not a % 90, "non-orthogonal footprint")
        return ((x, y), (-y, x), (-x, -y), (y, -x))[int(a % 360) // 90]

    for uid, obj in table(rows, "COMPONENT"):
        require(obj["layerId"] == 1, "top placement only")
        ref = refs[uid]
        fp = libs[links[uid]]
        c = table(fp, "CANVAS")[0][1]
        for _, p in table(fp, "PAD"):
            u, v = rot(
                p["centerX"] - c["originX"], p["centerY"] - c["originY"], obj["angle"]
            )
            pad = p["defaultPad"]
            w, h = rot(pad["width"], pad["height"], obj["angle"] + p["padAngle"])
            yield (
                ref,
                pins[ref].get(p["num"], ""),
                round((obj["x"] + u - canvas["originX"]) * MM, 5),
                round((obj["y"] + v - canvas["originY"]) * MM, 5),
                abs(w) * MM,
                abs(h) * MM,
            )
        for _, fill in table(fp, "FILL"):
            if fill["layerId"] != 12:
                continue
            kind, x, y, radius = fill["path"][0]
            require(kind == "CIRCLE", "unrecognized mechanical opening")
            u, v = rot(x, y, obj["angle"])
            yield (
                ref,
                "",
                (obj["x"] + u - canvas["originX"]) * MM,
                (obj["y"] + v - canvas["originY"]) * MM,
                2 * radius * MM,
                2 * radius * MM,
            )


def shapes(rows):
    c = table(rows, "CANVAS")[0][1]

    def xy(x, y):
        return ((x - c["originX"]) * MM, (y - c["originY"]) * MM)

    for kind in ("LINE", "ARC", "VIA", "TEARDROP"):
        for key, b in table(rows, kind):
            l = 0 if kind == "VIA" else b["layerId"]
            if kind != "VIA" and l not in (1, 2):
                continue
            if kind == "VIA":
                g = sh.Point(xy(b["centerX"], b["centerY"])).buffer(
                    b["viaDiameter"] * MM / 2
                )
            elif kind == "TEARDROP":
                x, y, *cmd = b["path"]
                pts = [xy(x, y)]
                while cmd:
                    op = cmd.pop(0)
                    require(op in ("L", "ARC"), "unsupported teardrop path")
                    if op == "ARC":
                        angle, x, y, *cmd = cmd
                        pts.extend(list(curve(pts[-1], xy(x, y), angle).coords)[1:])
                    else:
                        x, y, *cmd = cmd
                        pts.append(xy(x, y))
                g = sh.Polygon(pts)
            else:
                a = xy(b["startX"], b["startY"])
                end = xy(b["endX"], b["endY"])
                require(
                    kind == "LINE" or b.get("arcType", "DOT") == "DOT", "arc encoding"
                )
                line = (
                    curve(a, end, b["angle"])
                    if kind == "ARC"
                    else sh.LineString([a, end])
                )
                g = line.buffer(b["width"] * MM / 2)
            require(g.is_valid and not g.is_empty, "invalid copper " + key)
            yield key, b["netName"], l, kind, g


def inspect(board, profile, planning=False):
    raw = board.read_bytes()
    rules = profile.read_bytes()
    spec = parse(rules)
    require(spec["ground"] == "GND", "unexpected B10 ground")
    docs = documents(raw.decode("utf-8-sig"))
    rows = docs[-1][1]
    identified = identify(docs)
    require(len(spec["rules"]) == len(identified), "both B10 oscillators required")
    for group in identified:
        require(
            any(all(rule[k] == v for k, v in group.items()) for rule in spec["rules"]),
            group["id"] + " declared roles disagree with device library and netlist",
        )
    zones = plan(spec, pinmap(rows), list(pad_rows(docs)))
    require(
        all(
            sh.box(0.65, 0.65, 99.35, 59.35).covers(sh.Polygon(z["area"]))
            for z in zones
        ),
        "off board",
    )
    report = {
        "board": digest(raw),
        "profile": digest(rules),
        "zones": zones,
        "status": "PLANNED",
        "production_approved": False,
    }
    if not planning:
        report.update(verify(zones, list(shapes(rows))))
    return report


def save(path, report):
    with path.open("x", encoding="utf8") as f:
        json.dump(report, f, indent=2, allow_nan=False)


def prepare(out, board, profile, ids, widths, *, shift=0.025):
    profile_copy = out / "rules.electrical.json"
    profile_copy.write_bytes(profile.read_bytes())
    result = inspect(board, profile_copy, True)
    zones = result["zones"]
    save(out / "electrical-plan.json", result)
    mask(out, zones, ids, widths, shift=shift)
    return zones


def mask(out, zones, ids, widths, *, shift=0.025):
    """One obstacle map per router width, independent via clearance, and owner maps."""
    require(0 < len(zones) <= 32 and max(ids.values()) < 180, "grid capacity")
    y, x = np.ogrid[:601, :1001]
    x = x * 0.1 + shift
    y = y * 0.1
    fields = []

    def image(g):
        sh.prepare(g)
        return sh.intersects_xy(g, x, y)

    protected = sh.union_all([sh.Polygon(z["area"]) for z in zones])
    # Include half of the diagonal grid step so a segment cannot cut a corner.
    for diameter in (8, 9, 12, 20, 32, 25):
        fields.append(image(protected.buffer(diameter * 0.0127 + 0.071)))
    fields.append(
        image(sh.union_all([sh.Polygon(z["area"]).buffer(z["buffer"]) for z in zones]))
    )
    for z in zones:
        require(all(widths[n] == 8 for n in z["nets"]), "expected 8 mil clock tracks")
        fields.append(image(sh.Polygon(z["area"]).buffer(-0.173)))
    (out / "electrical.bin").write_bytes(np.stack(fields).astype("uint8").tobytes())


def guards(zones, ids, *, shift=0.025):
    for z in zones:
        for (x, y), (a, b) in pairwise(z["guard"]):
            yield f"L {ids[z['ground']]} {x - shift:.6f} {y} {a - shift:.6f} {b}"


def protect_polish(name, code):
    """Inject the same physical exclusion in shortcut and chamfer proposals."""
    if name == "chamfer.py":
        hook = "region=sh.Polygon([x,p,y])"
        extra = "if not permitted(n,region,width[n]*.0127):continue"
    else:
        hook = "wire=" + ("s" if name == "tidy.py" else "sh") + ".LineString(path)"
        extra = "if not permitted(n,wire,width[n]*.0127):return False"
    require(code.count(hook) == 1, "postprocessor interface changed " + name)
    header = """from pathlib import Path
import json
import shapely as geometry
regions=json.loads(Path(__file__).with_name('electrical-plan.json').read_bytes())['zones']
reserved={(z['ground'],1,tuple(a),tuple(b)) for z in regions for a,b in zip(z['guard'],z['guard'][1:])}
def protected_run(n,l,path):
    return any((n,l,a,b) in reserved or (n,l,b,a) in reserved for a,b in zip(path,path[1:]))
def permitted(net,geom,radius):
    for zone in regions:
        if net==zone['ground']:continue
        area=geometry.Polygon(zone['area'])
        if net in zone['nets']:
            if not area.covers(geom.buffer(radius)):return False
        elif area.distance(geom)<=radius:return False
    return True
"""
    if name == "chamfer.py":
        at = "        if out[i]!=lines[i] or out[u]!=lines[u]:continue"
        patch = "        if protected_run(n,l,[a,p,b]):continue"
    elif name == "protected.py":
        at = "            q=optimize("
        patch = "            q=p if protected_run(n,l,p) else optimize("
    else:
        at = "            q=simplify("
        patch = "            q=path if protected_run(n,l,path) else simplify("
    require(code.count(at) == 1, "missing guard interface " + name)
    code = code.replace(at, patch + "\n" + at if name == "chamfer.py" else patch)
    indent = " " * 12
    return header + code.replace(hook, hook + "\n" + indent + extra)


def reference_lane(out, zones, lands, config, shift):
    from pcb_crystal_lane import reserve,bypasses
    cfg = json.loads(config.read_bytes())
    require(cfg["format"] == "claw5.crystal-fence/v1" and cfg["units"] == "mm", "fence rules")
    require(cfg["clearance"] >= .2032 and cfg["via_diameter"] == .635 and cfg["drill"] == .381,
            "unsupported B10 fence process")
    fixed = [sh.box(x-w/2,y-h/2,x+w/2,y+h/2) for _,n,x,y,w,h,t,_ in lands if t and n!="GND"]
    lanes = reserve(zones, (0,0,100,60), cfg["lane_width"], cfg["clearance"], fixed, cfg["lane_rank"])
    save(out/"reference-lanes.json",lanes)
    if cfg.get("reserve_rails"):
        from validate import artwork
        pads = [sh.box(x-w/2,y-h/2,x+w/2,y+h/2) for _,n,x,y,w,h,t,_ in lands]
        rails = bypasses(zones,artwork(out/"D-template-cam/placement.GTO"),pads,cfg)
        save(out/"crystal-rails.json",rails)
        rail = sh.union_all([sh.LineString(r["points"][1:3]) for r in rails])
        y,x = np.ogrid[:601,:1001]
        fields = []
        for width in (8,9,12,20,32,25):
            block = rail.buffer(cfg["via_diameter"]/2+cfg["clearance"]+width*.0127+.02)
            fields.append(sh.intersects_xy(block, x*.1+shift,y*.1))
        (out/"fence-keep.bin").write_bytes(np.stack(fields).astype("uint8").tobytes())
    (out/"fence-rules.json").write_bytes(config.read_bytes())
    area = sh.union_all([sh.LineString(a["points"]).buffer(cfg["lane_width"]/2) for a in lanes]
                        + [sh.Polygon(z["area"]) for z in zones])
    y,x = np.ogrid[:601,:1001]
    masks = []
    for width in (8,9,12,20,32,25):
        block = area.buffer(cfg["clearance"] + width*.0127 + .071)
        sh.prepare(block)
        masks.append(sh.intersects_xy(block, x*.1 + shift, y*.1))
    (out/"reference-lane.bin").write_bytes(np.stack(masks).astype("uint8").tobytes())
    return digest(config.read_bytes())


def inject(code, zones, ids, *, fence=False, rails=False):
    """Apply to negotiation and local refinement. Warm starts come from negotiation."""

    def patch(a, b):
        nonlocal code
        require(code.count(a) == 1, "unexpected router source " + a)
        code = code.replace(a, b)

    clocks = "".join(
        f"[{ids[n]}]={i + 7}," for i, z in enumerate(zones) for n in z["nets"]
    )
    patch(
        "static int price,cap,via_cost;",
        f"""static int price,cap,via_cost;
static unsigned char efield[{7 + len(zones)}][A];
static const int clock_owner[MAX]={{{clocks}}};
static const int earth_id={ids["GND"]};
static inline int forbidden(int n,int p){{
 int own=clock_owner[n];
 if(own)return p>=A || !efield[own][p];
 return n!=earth_id && efield[T[n].cls][p%A];
}}""",
    )
    patch(
        "fclose(silk);",
        """fclose(silk);
 FILE *em=fopen("electrical.bin","rb");
 if(!em||fread(efield,1,sizeof efield,em)!=sizeof efield||fgetc(em)!=EOF)return 15;
 fclose(em);
 for(int i=1;i<=nn;i++)for(int k=0;k<T[i].count;k++)
   if(forbidden(i,T[i].pads[k].p))return 16;""",
    )
    patch(
        "Space *pt=&area[z->cls][q];",
        "Space *pt=&area[z->cls][q];if(forbidden(n,q))continue;",
    )
    patch("!b->hard", "!b->hard&&!clock_owner[n]&&(n==earth_id||!efield[5][a])")
    cost = "int v=g+10+(k%2)*4+extra+fee" + (
        "+plane;" if "+fee+plane;" in code else ";"
    )
    patch(cost, cost + "\n    if(n!=earth_id&&!clock_owner[n]&&efield[6][q%A])v+=8;")
    if "static Net old;" not in code:
        # Removing through lanes can leave buses shuttling between equivalent
        # crossings. Raise occupancy cost after the normal negotiation plateau.
        patch(
            "if(level>190)level=190;", "if(level>190)level=190+(turn>25?(turn-25)*4:0);"
        )
        patch(
            "for(int i=0;i<tot;i++){\n   int n=ord[i];Net *z=&T[n];",
            "for(int pass=1;pass>=0;pass--)for(int i=0;i<tot;i++){\n   int n=ord[i];if(!!clock_owner[n]!=pass)continue;Net *z=&T[n];",
        )
    if fence:
        patch("static const int earth_id=", "static unsigned char refkeep[6][A];\nstatic const int earth_id=")
        patch("return n!=earth_id && efield[T[n].cls][p%A];",
              "return n!=earth_id && (efield[T[n].cls][p%A] || (p>=A && refkeep[T[n].cls][p%A]));")
        patch("n==earth_id||!efield[5][a]", "n==earth_id||(!efield[5][a]&&!refkeep[5][a])")
        patch("fclose(em);", '''fclose(em);
 em=fopen("reference-lane.bin","rb");
 if(!em||fread(refkeep,1,sizeof refkeep,em)!=sizeof refkeep||fgetc(em)!=EOF)return 17;
 fclose(em);''')
        if rails:
            patch("static const int earth_id=", "static unsigned char rails[6][A];\nstatic const int earth_id=")
            patch("return n!=earth_id && (efield", "return rails[T[n].cls][p%A] || (n!=earth_id && (efield")
            patch("refkeep[T[n].cls][p%A]));", "refkeep[T[n].cls][p%A])));")
            patch("!clock_owner[n]&&(n==earth_id", "!clock_owner[n]&&!rails[5][a]&&(n==earth_id")
            patch("return 17;\n fclose(em);", '''return 17;
 fclose(em);
 em=fopen("fence-keep.bin","rb");
 if(!em||fread(rails,1,sizeof rails,em)!=sizeof rails||fgetc(em)!=EOF)return 18;
 fclose(em);''')
    return code


def gate(root, board, output=None):
    manifest = json.loads((root / "input.json").read_bytes())
    rules = root / "rules.electrical.json"
    if not (
        "electrical" in manifest
        or rules.exists()
        or rules.name in manifest.get("files", {})
    ):
        return
    require(
        digest(rules.read_bytes())
        == manifest["electrical"]
        == manifest["files"][rules.name],
        "stale electrical rules",
    )
    report = inspect(board, rules)
    if output:
        save(output, report)
    require(
        report["status"] == "GEOMETRY_PASS",
        "electrical constraints " + str(report["issues"][:4]),
    )
    return report


def cam_gate(folder, copper):
    """The guard centreline must survive export on the actual connected GND component."""
    board = folder / "project/pcb/PCB.epcb2"
    report = gate(folder.parent, board)
    if not report:
        return
    info, plane, _ = copper
    require(
        info["ground_components"] == 1
        and info["gerber"] == digest((folder / "gerber.zip").read_bytes()),
        "unverified GND",
    )
    for z in report["zones"]:
        if z["guard"]:
            require(
                plane[0][0].covers(sh.LineString(z["guard"])),
                z["id"] + " missing guard in Gerber GND",
            )
    report.update(gerber=info["gerber"], status="CAM_PASS")
    save(folder / "electrical.json", report)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=["identify", "plan", "audit"])
    cli.add_argument("board", type=Path)
    cli.add_argument("--rules", type=Path, default=PROFILE)
    cli.add_argument("--out", type=Path, required=True)
    args = cli.parse_args()
    if args.action == "identify":
        raw = args.board.read_bytes()
        save(
            args.out,
            {
                "board": digest(raw),
                "groups": identify(documents(raw.decode("utf-8-sig"))),
            },
        )
        sys.exit(0)
    result = inspect(args.board, args.rules, args.action == "plan")
    save(args.out, result)
    print(result["status"], result.get("metrics", {}))
    sys.exit(int(result["status"] == "BLOCK"))
