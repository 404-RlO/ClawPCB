"""B10 geometry gate for a native folder project. Native and CAM gates stay separate."""
import argparse
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path
import sys

from lq14_board import documents, table, designators, pinmap, ROOT, SPEC

sys.path.insert(0, str(ROOT.parent / "scripts"))
from pcb_route_quality import audit, MM
from pcb_direction import metrics
from pcb_stairs import measure_steps
sys.path.pop(0)

PROFILE = ROOT / "constraints/LQ14F-B10-routing.json"


def rules(rows, profile):
    pairs = defaultdict(set)
    for key, net in table(rows, "NET"):
        if net.get("differentialName"):
            pairs[net["differentialName"]].add(json.loads(key)[1])
        if net.get("equalLengthGroupName"):
            raise ValueError("Unexpected length group, review required")
    wanted = {frozenset(p) for p in SPEC["diff_pairs"]}
    groups = profile["match_groups"]
    if ({frozenset(p) for p in pairs.values()} != wanted
            or {frozenset(g["nets"]) for g in groups} != wanted or len(groups) != len(wanted)):
        raise ValueError("Profile, exam and native pair declarations disagree")
    tol, = [v["ruleContext"] for k, v in table(rows, "RULE")
            if "differPairLenTolerMax" in v["ruleContext"]]
    if (tol["unit"] != "mil" or tol["differPairLenTolerMax"] != SPEC["max_skew_mil"]
            or any(g["max_skew_mil"] != SPEC["max_skew_mil"] for g in groups)):
        raise ValueError("Length tolerance mismatch")
    pins = pinmap(rows)
    for g in groups:
        for n in g["nets"]:
            ends = sorted(ref+"."+k for ref, info in pins.items() for k, v in info.items() if v == n)
            if ends != sorted(g["terminals"][n]) or len(ends) != 2:
                raise ValueError(f"Wrong endpoints: {n}")


def analyze(path):
    payload = path.read_bytes()
    docs = documents(payload.decode("utf-8-sig"))
    rows = docs[-1][1]
    profile = json.loads(PROFILE.read_text(encoding="utf-8-sig"))
    rules(rows, profile)
    parts = dict(table(rows, "COMPONENT"))
    refs = designators(rows)
    pins = pinmap(rows)
    lib = {d["uuid"]: r for d, r in docs if d["docType"] == "FOOTPRINT"}
    footprints = {v["parentId"]: v["value"] for _, v in table(rows, "ATTR") if v["key"] == "Footprint"}
    canvas = table(rows, "CANVAS")[0][1]

    def point(x, y):
        return tuple(round((value - canvas[key]) * MM, 5)
                     for value, key in zip((x, y), ("originX", "originY")))

    def rotate(x, y, angle):
        if angle % 90:
            raise ValueError("Only orthogonal B10 parts supported")
        return [(x,y),(-y,x),(-x,-y),(y,-x)][int(angle % 360)//90]

    pads = defaultdict(list)
    for uid, part in parts.items():
        if part["layerId"] != 1:
            raise ValueError("Expected top-side placement")
        fp = lib[footprints[uid]]
        c = table(fp, "CANVAS")[0][1]
        for _, pad in table(fp, "PAD"):
            net = pins[refs[uid]].get(pad["num"])
            if not net:
                continue
            dx, dy = rotate(pad["centerX"]-c["originX"], pad["centerY"]-c["originY"], part["angle"])
            x, y = point(part["x"]+dx, part["y"]+dy)
            shape = pad["defaultPad"]
            w, h = rotate(shape["width"], shape["height"], part["angle"]+pad["padAngle"])
            for layer in ([1, 2] if pad["layerId"] == 12 else [1]):
                pads[net,layer].append((x,y,abs(w)*MM/2,abs(h)*MM/2,shape["padType"],refs[uid]+"."+pad["num"]))

    def on_pad(n, layer, p, target=None):
        for x,y,w,h,kind,pin in pads[n,layer]:
            if target and target != pin:
                continue
            dx, dy = abs(x-p[0]), abs(y-p[1])
            if kind == "RECT" and dx <= w and dy <= h:
                return True
            if kind == "ELLIPSE" and (dx/w)**2+(dy/h)**2 <= 1:
                return True
            r = min(w,h)
            if kind == "OVAL" and max(0,dx-w+r)**2+max(0,dy-h+r)**2 <= r*r:
                return True
        return False

    tracks = []
    for kind in ("LINE","ARC"):
        for _, b in table(rows, kind):
            if b["layerId"] not in (1,2):
                continue
            if kind == "ARC" and (b.get("arcType","DOT") != "DOT" or not b["angle"]):
                raise ValueError("Unsupported arc encoding")
            tracks.append(dict(net=b["netName"],layer=b["layerId"],width=b["width"],
                angle=b["angle"] if kind == "ARC" else 0,
                a=point(b["startX"],b["startY"]),b=point(b["endX"],b["endY"])))
    vias = [dict(net=v["netName"], at=point(v["centerX"],v["centerY"])) for _,v in table(rows,"VIA")]
    result = audit(tracks, vias, profile, on_pad)
    result["direction"] = metrics(tracks)
    result["stairs"] = measure_steps(tracks, vias, on_pad)
    for group in profile["match_groups"]:
        for n in group["nets"]:
            degrees = defaultdict(int)
            for track in tracks:
                if track["net"] == n:
                    for xy in ("a","b"):
                        degrees[track["layer"],track[xy]] += 1
            ends = [node for node,count in degrees.items() if count == 1]
            pins = group["terminals"][n]
            if not any(all(on_pad(n,layer,p,pin) for (layer,p),pin in zip(order,pins))
                       for order in (ends,ends[::-1])):
                raise ValueError(f"Matched path endpoints do not land on {pins}")
    result.update(board_sha256=sha256(payload).hexdigest(), rules_sha256=sha256(PROFILE.read_bytes()).hexdigest())
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pcb", type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    result = analyze(args.pcb)
    with args.out.open("x",encoding="utf8") as f:
        json.dump(result,f,ensure_ascii=False,indent=2)
    print(result["geometry"],result["counts"])
    raise SystemExit(int(result["geometry"] != "PASS"))

