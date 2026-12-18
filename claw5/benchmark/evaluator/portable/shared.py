"""Adapt the shared module contract and global corridors to the KiCad grid."""

import argparse
import sys
from collections import Counter, defaultdict
from math import ceil, floor
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[3] / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))


def module_inputs(data):
    """Keep physical pad identities even for split pads and anonymous holes."""
    pads = data["pads"]
    ids = Counter((p["ref"], p["pin"]) for p in pads)
    pins = defaultdict(dict)
    metadata = {}
    aliases = []
    for p in pads:
        ref, pin = p["ref"], p["pin"]
        if not ref and p["net"]:
            raise ValueError("Net on a pad without a reference")
        if not pin or not ref or ids[ref, pin] > 1:
            ref = ref or "@" + p["id"]
            pin = pin + "@" + p["id"]
            aliases.append(dict(ref=ref, pin=pin, original=[p["ref"], p["pin"]]))
        if pin in pins[ref]:
            raise ValueError("Duplicate physical terminal")
        pins[ref][pin] = p["net"]
        metadata[ref] = {key: p.get(key, "") for key in ("footprint", "value")}
    spec = dict(
        pinmap=dict(pins),
        metadata=metadata,
        net_classes={p["net"]: p.get("cls", "") for p in pads if p["net"]},
        pairs=data.get("differential_pairs", ()),
        ground=data.get("ground_nets", ()),
        supply=data.get("power_nets", ()),
        analog=data.get("analog_nets", ()),
        clock=data.get("clock_nets", ()),
        protected=sorted(set(data.get("protected_nets", ())) | set(data.get("sensitive_nets", ()))),
        groups=data.get("module_groups"),
    )
    return spec, aliases


class ContractMismatch(ValueError):
    """A user-supplied contract is stale. Falling back would hide a bad input."""


def identity(data):
    from pcb_modules import build, verify

    spec, aliases = module_inputs(data)
    if "module_contract" in data:
        try:
            contract = verify(data["module_contract"], **spec)
        except ValueError as exc:
            raise ContractMismatch("Contract does not match the blank input") from exc
    else:
        contract = build(**spec)
    if set(contract["nets"]) != {p["net"] for p in data["pads"] if p["net"]}:
        raise ValueError("Incomplete module contract")
    return contract, aliases


def _bounds(polys):
    points = [pt for outer, *holes in polys for pt in outer]
    if not points:
        raise ValueError("Missing KiCad geometry")
    x, y = zip(*points)
    return min(x), min(y), max(x), max(y)


def corridors(data, frame, contract, bundles):
    from pcb_corridors import plan

    pads = []
    for p in data["pads"]:
        x, y, u, v = _bounds(p["shapes"])
        a, b = p["xy"]
        pads.append(dict(
            net=p["net"], ref=p["ref"], x=a, y=b, layers=p["layers"],
            w=2 * max(a - x, u - a), h=2 * max(b - y, v - b),
        ))
    blocks = [
        dict(box=_bounds([poly]), layers=z["layers"])
        for z in data.get("keepouts", ()) if z["tracks"]
        for poly in z["polys"]
    ]
    names = frame["names"]
    return plan(
        contract, pads, frame.get("net_widths", dict.fromkeys(names[1:], frame["width"])),
        layers=[0, 1], bounds=_bounds(data["outline"]),
        clearance=frame["clearance"], obstacles=blocks,
        bundles=[dict(nets=[names[n] for n in row["nets"]], axis=row["axis"],
                      pitch=row["spacing"]) for row in bundles],
    )


def price_boxes(plan, frame):
    """Resolve millimetre strips to closed grid ranges and individual bus lanes.

    Inactive plane owners remain valid net IDs. They still keep their channels.
    These costs are independent of the hard pad, stencil and drill masks.
    """
    ids = {n: i for i, n in enumerate(frame["names"])}
    origin = frame["origin"]
    result = []
    for row in plan["reservations"]:
        side = 1 if row["axis"] == "x" else 0
        for lane, name in enumerate(row["nets"]):
            box = list(row["box"])
            if row["kind"] == "bus":
                center = row["positions"][lane]
                width = frame.get("net_widths", {}).get(name, frame["width"])
                box[side] = center - width / 2
                box[side + 2] = center + width / 2
            lo = [max(0, ceil((box[k] - origin[k]) * 10 - 1e-8)) for k in (0, 1)]
            hi = [min(frame[dim] - 1, floor((box[k + 2] - origin[k]) * 10 + 1e-8))
                  for k, dim in enumerate(("W", "H"))]
            if lo[0] <= hi[0] and lo[1] <= hi[1]:
                result.append([row["layer"], *lo, *hi, ids[name]])
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("dest", type=Path)
    parser.add_argument("--multi-width", action="store_true")
    args = parser.parse_args()
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from portable.route import preview, read, write

    plan = preview(args.source, args.dest, shared=True, multi_width=args.multi_width)
    write(args.dest / "modules.json", plan["contract"])
    write(args.dest / "module-inputs.json", module_inputs(read(args.dest / "input.json"))[0])
