"""Bind the pre-placement graph to a fixed blank, then plan resources before search."""

import argparse
import hashlib
import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path[:0] = [str(HERE.parent), str(ROOT / "scripts")]
from lq14_board import documents, pinmap
from pcb_electrical import require


def read(path):
    return json.loads(path.read_bytes())


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save(path, value):
    with path.open("x", encoding="utf8") as stream:
        json.dump(value, stream, indent=1, allow_nan=False)


def grouping(blank, rules, cfg):
    import b10_autoplace as layout
    import pcb_modules

    # Use the placement adapter only for roles, local pads and board dimensions.
    # No placement search and no coordinates or tracks from another board.
    docs = documents(blank.read_text(encoding="utf8"))
    model, _, pins = layout.build(docs, read(layout.CONF))
    topology = layout.ap.topology(model["parts"])
    groups = pcb_modules.placement_groups(topology)
    options = dict(
        electrical=rules,
        pairs=[g["nets"] for g in cfg["match_groups"]],
        ground=[rules["ground"]],
        groups=groups,
    )
    return pcb_modules.build(pins, **options), model["size"]


def corridors(out, contract, size, *, slabs=False):
    import pcb_corridors

    pads, ids = [], {}
    joint = read(out / "channels.json")["joint"]
    shift = joint.get("shift_mm", 0.025)
    for row in (out / "pads-only.txt").read_text().splitlines():
        tag, idx, net, x, y, w, h, via, _, ref = row.split()
        require(tag == "P", "unexpected pre-routes")
        if int(idx) > 0:
            ids[int(idx)] = net
        pads.append(
            dict(
                ref=ref,
                net=net if int(idx) > 0 else "",
                x=float(x) + shift,
                y=float(y),
                w=float(w),
                h=float(h),
                layers=[1, 2] if int(via) else [1],
            )
        )
    widths = {
        ids[int(i)]: float(w) * 0.0254
        for i, w in map(str.split, (out / "width.txt").read_text().splitlines())
    }
    require(
        set(widths) == set(contract["nets"]), "port inventory differs from module graph"
    )
    bundles = []
    for b in joint["bundles"]:
        ax = b["axis"]
        bundles.append(
            dict(
                nets=[ids[t["id"]] for t in b["lanes"]],
                axis="xy"[ax],
                pitch=joint["spacing"] / 10,
                start=b["start"] / 10 + shift * (1 - ax),
                end=b["end"] / 10 + shift * (1 - ax),
                positions=[t["position"] / 10 + shift * ax for t in b["lanes"]],
            )
        )
    obstacles = []
    for z in read(out / "electrical-plan.json")["zones"]:
        if slabs:
            from pcb_zone_tiles import tiles

            boxes = tiles(z["area"])
        else:
            x, y = zip(*z["area"])
            boxes = [[min(x), min(y), max(x), max(y)]]
        obstacles.extend(dict(box=box, layers=[1, 2]) for box in boxes)
    plan = pcb_corridors.plan(
        contract,
        pads,
        widths,
        bounds=(0, 0, *size),
        layers=[1, 2],
        clearance=0.2,
        bundles=bundles,
        obstacles=obstacles,
    )
    return ids, plan


def field(ids, plan, shape=(2, 601, 1001), step=0.1, origin=(0.025, 0), tile=4):
    """Soft congestion penalty, maximum across overlapping claims; no hard obstacles."""
    layers, h, w = shape
    result = np.zeros(
        (max(ids) + 1, layers, (h + tile - 1) // tile, (w + tile - 1) // tile), "uint8"
    )
    for row in plan["reservations"]:
        l = row["layer"] - 1
        require(0 <= l < layers, "invalid layer")
        x, y, u, v = [
            int((a - origin[j % 2]) // (step * tile)) for j, a in enumerate(row["box"])
        ]
        if u < 0 or v < 0 or x * tile >= w or y * tile >= h:
            continue
        weight = {"ground": 3, "supply": 2, "critical": 4, "bus": 3}[row["kind"]]
        foreign = [k for k, name in ids.items() if name not in row["nets"]]
        sl = (foreign, l, slice(max(0, y), v + 1), slice(max(0, x), u + 1))
        result[sl] = np.maximum(result[sl], weight)
    return result


def with_intent(folder, hashes, plan, contract):
    import pcb_intent
    require(set(hashes)=={"brief.json","design_plan.json","intent.json"}, "incomplete design plan")
    for name, expected in hashes.items():
        require(sha(folder / name) == expected, "design intent drift: "+name)
    facts = read(folder / "brief.json")
    compiled = pcb_intent.compile_plan(read(folder / "design_plan.json"), facts)
    stored = read(folder / "intent.json")
    require(all(stored[k] == v for k,v in compiled.items()), "compiled design mismatch")
    for net, link in compiled["links"].items():
        require(net in contract["nets"] and net in plan["nets"], "unknown planned net")
        row = plan["nets"][net]
        row["intent"] = pcb_intent.bonus(compiled, net)
        row["priority"] += row["intent"]


def prepare(out, blank, cfg, mode, existing=None, *, intent_dir=None, intent_hashes=None):
    contract, size = grouping(blank, read(out / "rules.electrical.json"), cfg)
    if existing:
        source = read(existing)
        supplied = source.get("module_contract", source)
        require(
            json.dumps(supplied, sort_keys=True)
            == json.dumps(contract, sort_keys=True),
            "module contract is stale or refers to another design",
        )
        contract = supplied
    save(out / "modules.json", contract)
    ids, plan = corridors(out, contract, size, slabs=True)
    if intent_hashes is not None:
        require(mode=="early", "intent requires initial dispatch")
        with_intent(intent_dir, intent_hashes, plan, contract)
        for name in intent_hashes:
            with (out/name).open("xb") as f:
                f.write((intent_dir/name).read_bytes())
    save(out / "corridors.json", plan)
    shift = read(out / "channels.json")["joint"].get("shift_mm", 0.025)
    weights = field(ids, plan, origin=(shift, 0))
    (out / "reserved.bin").write_bytes(weights.tobytes())
    return (
        dict(
            mode=mode,
            contract=sha(out / "modules.json"),
            plan=sha(out / "corridors.json"),
            imported=bool(existing),
            **({"intent": intent_hashes} if intent_hashes else {}),
            shape=list(weights.shape),
            obstacles="slabs",
        ),
        ids,
        plan,
    )


def inject(code, options, ids, plan, *, initial):
    def patch(old, new):
        nonlocal code
        require(code.count(old) == 1, "unsupported search kernel: " + old[:30])
        code = code.replace(old, new)

    rows = plan["nets"]
    groups = sorted({r["group"] for r in rows.values()})
    values = ",".join(
        "[%d]={%d,%d}"
        % (i, int(round(rows[n]["priority"] * 10)), 1 + groups.index(rows[n]["group"]))
        for i, n in sorted(ids.items())
    )
    count, layers, h, w = options["shape"]
    header = f"""
static const struct {{int score,group;}} module[MAX]={{{values}}};
static unsigned char reserved[{count}][{layers}][{h}][{w}];
_Static_assert((W+3)/4=={w} && (H+3)/4=={h} && MAX>={count},"resource shape");
static inline int claim(int n,int p){{return reserved[n][p/A][p%A/W/4][p%W/4];}}
"""
    patch("void route(int n){", header + "void route(int n){")
    patch(
        "fclose(field);",
        """fclose(field);
 FILE *claims=fopen("reserved.bin","rb");
 if(!claims || fread(reserved,1,sizeof reserved,claims)!=sizeof reserved || fgetc(claims)!=EOF)return 17;
 fclose(claims);""",
    )
    anchor = "int v=g+10+(k%2)*4+extra+fee+plane;"
    if initial:
        patch(anchor, anchor + "\n    if(turn<=12 && !clock_owner[n])v+=claim(n,q);")
        patch(
            "for(int pass=1;pass>=0;pass--)",
            """
  /* Give a blocked module a new turn before less constrained neighbours.
     The original shuffle remains the tie breaker. Late passes are unrestricted. */
  if(turn<=12){
   int debt[MAX]={0};
   for(int i=0;i<tot;i++){
    int a=ord[i],g=module[a].group;
    if(T[a].bad>debt[g])debt[g]=T[a].bad;
   }
   for(int i=1;i<tot;i++){
    int a=ord[i],j=i;
    while(j>0){
     int b=ord[j-1];
     if(module[b].score+debt[module[b].group]>=module[a].score+debt[module[a].group])break;
     ord[j]=b;j--;
    }
    ord[j]=a;
   }
  }
  for(int pass=1;pass>=0;pass--)""",
        )
    else:
        patch(anchor, anchor + "\n    v+=claim(n,q);")
        start = code.index(" /* With the rest of the board frozen")
        end = code.index("   int conflicts=0", start)
        code = code[:start] + " negotiate_modules();\n {\n" + code[end:]
        patch(
            "int main(int argc,char** argv){",
            (HERE / "negotiate.h").read_text(encoding="utf8")
            + "\nint main(int argc,char** argv){",
        )
    return code


def tracks(path):
    from itertools import pairwise

    for row in path.read_text().splitlines():
        if not row.strip():
            continue
        net, *points = row.split()
        for (x, y, l), (u, v, k) in pairwise(
            tuple(map(int, p.split(","))) for p in points
        ):
            if l == k:
                yield net, l, (x / 10, y / 10), (u / 10, v / 10)


def negotiate(root, seed, tag):
    import shutil
    import subprocess
    from pcb_channels import alignment, lost_pairs
    from return_map import screen, regressions

    base = root / f"rY{seed}.txt"
    alt = root / (tag + "-dispatch.txt")
    plan = read(root / "channels.json")["joint"]
    # Expand only the just-selected, conflict-free solve inside this fresh batch.
    chosen = read(root / (tag + "-selection.json"))
    require(
        sha(base) == chosen["chosen"] and chosen["seed"] == seed,
        "unexpected warm start",
    )
    subprocess.run(
        [
            sys.executable,
            "-B",
            "-c",
            f"from expand import convert;convert('m{seed}',{seed})",
        ],
        cwd=root,
        check=True,
    )
    with alt.with_suffix(".log").open("x") as log:
        subprocess.run(
            [
                root / "dispatch.exe",
                "grid.txt",
                alt.name,
                str(seed),
                "width.txt",
                "C",
                f"warmm{seed}.txt",
            ],
            stdout=log,
            stderr=subprocess.STDOUT,
            cwd=root,
            timeout=900,
            check=True,
        )
    actual = [alignment(plan, tracks(path)) for path in (base, alt)]
    grounds = screen(
        root, [base, alt], (601, 1001), read(root / "rules.electrical.json")["ground"]
    )
    drop = lost_pairs(*actual)
    issues = regressions(*grounds)
    keep = not (drop or issues) and sha(base) != sha(alt)
    save(
        root / (tag + "-negotiation.json"),
        dict(
            original=sha(base),
            proposed=sha(alt),
            alignment=actual,
            plane=grounds,
            regressions=drop,
            plane_issues=issues,
            accepted=keep,
        ),
    )
    if keep:
        base.rename(root / (tag + "-original.txt"))
        shutil.copyfile(alt, base)


def verify(root, board):
    """Check the actual native board against the same graph and planned resources."""
    manifest = read(root / "input.json")
    info = manifest.get("co_plan")
    if not info:
        require(not (root / "modules.json").exists(), "missing planning manifest")
        return
    for name in (
        "modules.json",
        "corridors.json",
        "reserved.bin",
        "channels.json",
        "width.txt",
        "pads-only.txt",
        "rules.electrical.json",
        "electrical-plan.json",
        "dispatch.c",
        "route.c",
    ):
        require(sha(root / name) == manifest["files"][name], "modified " + name)
    require(
        info["contract"] == sha(root / "modules.json")
        and info["plan"] == sha(root / "corridors.json"),
        "module digest mismatch",
    )
    blank = ROOT / "benchmark/results/LQ14F/phase3/Blank/pcb/PCB.epcb2"
    if "placement" in manifest:
        from pcb_accept import verify_placement
        blank = verify_placement(root, manifest, board)
    require(
        sha(blank) == manifest["blank"] and manifest["preexisting_routes"] == 0,
        "blank changed",
    )
    cfg = read(ROOT / "benchmark/constraints/LQ14F-B10-routing.json")
    contract, size = grouping(blank, read(root / "rules.electrical.json"), cfg)
    require(contract == read(root / "modules.json"), "placement graph changed")
    pins = pinmap(documents(board.read_text(encoding="utf8"))[-1][1])
    require(
        pins == pinmap(documents(blank.read_text(encoding="utf8"))[-1][1]), "pin drift"
    )
    ids, plan = corridors(root, contract, size, slabs=info.get("obstacles") == "slabs")
    if "intent" in info:
        with_intent(root, info["intent"], plan, contract)
    require(
        json.loads(json.dumps(plan)) == read(root / "corridors.json"), "corridor drift"
    )
    require(
        field(ids, plan, origin=(manifest.get("shift_mm", 0.025), 0)).tobytes()
        == (root / "reserved.bin").read_bytes(),
        "reservation drift",
    )
    return dict(
        contract=info["contract"],
        plan=info["plan"],
        board=sha(board),
        modules=len(contract["modules"]),
        nets=len(ids),
        parts=len(pins),
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("batch", type=Path)
    p.add_argument("board", type=Path)
    a = p.parse_args()
    print(verify(a.batch, a.board))
