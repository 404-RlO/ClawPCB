"""Infer fixed-board signal families and physical terminal trees from input pads.

Module and family labels are routing hints. They never override electrical
constraints or authorize coupling. Distances refer to grid access points.
"""

import re
from collections import Counter, defaultdict
from math import dist

_GROUND = re.compile(r"GND|GROUND|EARTH|SHIELD|VSS|(?:^|_)0V(?:_|$)")
_POWER = re.compile(
    r"VCC|VDD|VBAT|VBUS|VSYS|VCORE|VREG|VIN|VOUT|SUPPLY|POWER|PWR|"
    r"PHASE|CURRENT|(?:^|[^A-Z])\d+(?:\.\d+)?V\d*|^[+-]\d"
)
_CLOCK = re.compile(r"CLOCK|CLK|XTAL|CRYSTAL|OSC|XIN|XOUT|SCK|SCL|TCK|BCK")
_DIFF = re.compile(
    r"DIFF|LVDS|HDMI|PCIE|MIPI|CAN[_-]?[HL]|USB.*D[PM+-]|(?:^|\W)D[PM]\d*$|[+-]$"
)
_ANALOG = re.compile(r"ADC|DAC|SENSE|VREF|ANALOG|(?:^|_)REF(?:_|$)|NTC")
_CONTROL = re.compile(r"RESET|RST|ENABLE|BOOT|IRQ|PWM|TACH|(?:^|_)EN(?:_|$)")
_PRIORITY = {
    "clock": 0.98,
    "differential": 1.0,
    "power": 0.88,
    "ground": 0.86,
    "protected": 0.95,
    "analog": 0.90,
    "control": 0.6,
    "signal": 0.45,
}
_SIGNAL = {"signal", "control"}


def _kinds(data, names):
    explicit = {}
    for kind, key in (
        ("analog", "analog_nets"),
        ("clock", "clock_nets"),
        ("power", "power_nets"),
        ("ground", "ground_nets"),
    ):
        explicit.update(dict.fromkeys(data.get(key, ()), kind))
    for pair in data.get("differential_pairs", ()):
        explicit.update(dict.fromkeys(pair, "differential"))
    protected = set(data.get("protected_nets", ())) | set(
        data.get("sensitive_nets", ())
    )
    classes = defaultdict(set)
    for p in data["pads"]:
        classes[p["net"]].add(p.get("cls", "").upper())
    upper = {n.upper() for n in names}
    kinds = {}
    for n in names:
        label = n.upper().strip("/").split("/")[-1]
        cls = " ".join(sorted(classes[n]))
        match = re.search(r"([PN])(\d*)$", n.upper())
        paired = (
            match
            and n.upper()[: match.start()]
            + ("N" if match[1] == "P" else "P")
            + match[2]
            in upper
        )
        if n in explicit:
            kind = explicit[n]
        elif _GROUND.search(label) or _GROUND.search(cls):
            kind = "ground"
        elif _DIFF.search(label) or paired or _DIFF.search(cls):
            kind = "differential"
        elif _CLOCK.search(label) or _CLOCK.search(cls):
            kind = "clock"
        elif _ANALOG.search(label) or _ANALOG.search(cls):
            kind = "analog"
        elif _POWER.search(label) or _POWER.search(cls):
            kind = "power"
        elif n in protected or "USB" in label or "I2S" in label:
            kind = "protected"
        elif _CONTROL.search(label):
            kind = "control"
        else:
            kind = "signal"
        kinds[n] = kind
    return kinds


def _families(data, kinds):
    """Only one varying index per inferred family; never merge sheet prefixes."""
    result = dict.fromkeys(kinds, "")
    groups = data.get("alignment_groups", ())
    explicit = groups.items() if isinstance(groups, dict) else enumerate(groups)
    for key, nets in explicit:
        for name in nets:
            if kinds.get(name) in _SIGNAL:
                result[name] = f"group {key}"
    templates = defaultdict(list)
    for name, kind in kinds.items():
        if kind not in _SIGNAL or result[name]:
            continue
        norm = name.upper().strip("/")
        if norm.startswith(("NET-(", "UNCONNECTED", "$")):
            continue
        for token in reversed(list(re.finditer(r"\d+", norm))):
            pattern = norm[: token.start()] + "#" + norm[token.end() :]
            templates[pattern].append(name)
    # Prefer the most frequently repeated pattern and the terminal index.
    for template, members in sorted(
        templates.items(), key=lambda x: (-len(x[1]), -x[0].index("#"), x[0])
    ):
        eligible = [n for n in members if not result[n]]
        if len(eligible) > 1:
            for n in eligible:
                result[n] = template
    return result


def _modules(pads, kinds):
    """A controller or shared header is a boundary, never a transitive union."""
    neighbors = defaultdict(set)
    incident = defaultdict(set)
    metadata = {}
    endpoints = defaultdict(set)
    for p in pads:
        ref = p.get("ref", "")
        net = p["net"]
        if not ref or net not in kinds or net.lower().startswith("unconnected"):
            continue
        metadata[ref] = p
        if kinds[net] not in {"ground", "power"}:
            endpoints[net].add(ref)
            incident[ref].add(net)
    for refs in endpoints.values():
        if len(refs) <= 8:
            for ref in refs:
                neighbors[ref].update(refs - {ref})
    shared = set()
    anchors = set()
    labels = {}
    for ref, p in metadata.items():
        footprint = p.get("footprint", "")
        connector = bool(
            re.match(r"^(?:J|P|X|CN)\d", ref.upper())
            or "CONNECTOR" in footprint.upper()
        )
        if (
            len(incident[ref]) >= 6
            or (len(incident[ref]) >= 3 and len(neighbors[ref]) >= 3)
            or (connector and len(incident[ref]) >= 4 and len(neighbors[ref]) >= 2)
        ):
            shared.add(ref)
        if connector or re.match(r"^(?:U|IC|SW|Q|K|M)\d", ref.upper()):
            anchors.add(ref)
        value = p.get("value", "")
        labels[ref] = f"{ref} {value}" if value and value != "~" else ref
    # Assign passives to a single adjacent device, weighted by shared nets.
    # Never propagate through a common supply, ground, or high-fanout trunk.
    owner = {}
    for ref in sorted(metadata):
        if ref in anchors or ref in shared:
            owner[ref] = ref
            continue
        candidates = neighbors[ref] & anchors
        owner[ref] = min(
            candidates,
            key=lambda r: (r in shared, -len(incident[r] & incident[ref]), r),
            default=ref,
        )
    return owner, shared, labels, anchors


def _tree(points, groups, modules):
    """Dense Prim on physical components, using the best pair of real ports."""
    members = defaultdict(list)
    for i in sorted(points):
        members[groups[i]].append(i)
    pending = set(members)
    current = groups[min(points)]
    best = {}
    edges = []
    while len(pending) > 1:
        pending.remove(current)
        best.pop(current, None)
        for other in pending:
            for a in members[current]:
                for b in members[other]:
                    pair = (dist(points[a], points[b]), min(a, b), max(a, b))
                    if other not in best or pair < best[other]:
                        best[other] = pair
        current = min(best, key=best.get)
        length, a, b = best[current]
        cross = bool(modules[a] and modules[b] and modules[a] != modules[b])
        edges.append((cross, length, a, b))
    return sorted(edges, key=lambda e: (not e[0], -e[1], e[2], e[3]))


def analyze(data, frame, ports, components, *, contract=None):
    """Return records keyed by the numeric net ID, using only active ports.

    Ports are (net_id, packed_grid_position, plated, pad_index). A plated
    through pad or duplicate layer port counts only once. Missing physical
    membership defaults to an independent terminal.
    """
    pads = data["pads"]
    names = frame.get("names") or ["", *sorted({p["net"] for p in pads if p["net"]})]
    if contract is None:
        kinds = _kinds(data, [n for n in names if n])
        families = _families(data, kinds)
        owner, shared, labels, anchors = _modules(pads, kinds)
    else:
        owner = {ref: key for key, v in contract["modules"].items() for ref in v["members"]}
        kinds = {n: m["kind"] for n, m in contract["nets"].items()}
        families = {n: m["family"] for n, m in contract["nets"].items()}
        shared, anchors = set(), set()
    by_net = defaultdict(dict)
    groups = {}
    for z, pos, _, idx in sorted(ports):
        z, idx = int(z), int(idx)
        if not 0 <= idx < len(pads):
            raise ValueError("Invalid grid pad index")
        p = pads[idx]
        if z <= 0 or z >= len(names) or p["net"] != names[z]:
            raise ValueError("Grid port does not match its pad net")
        if frame.get("W") and frame.get("H") and "origin" in frame:
            y, x = divmod(int(pos) % (frame["W"] * frame["H"]), frame["W"])
            x0, y0 = frame["origin"]
            xy = x0 + x / 10, y0 + y / 10
        else:
            xy = tuple(p["xy"])
        by_net[z].setdefault(idx, xy)
        group = components.get(p.get("id", idx), p.get("physical"))
        groups[idx] = ("id", group) if group is not None else ("pad", idx)
    records = {}
    for z, points in by_net.items():
        name = names[z]
        kind = kinds[name]
        refs = {i: pads[i].get("ref", "") for i in points}
        roots = {i: owner.get(ref, ref) for i, ref in refs.items()}
        votes = Counter(ref for ref in roots.values() if ref)
        local = [r for r in votes if r not in shared and r in anchors]
        hubs = sorted(set(refs.values()) & shared)
        sheet = name.strip("/").rpartition("/")[0]
        if contract is not None:
            module = " + ".join(contract["nets"][name]["modules"])
        elif kind in {"ground", "power"}:
            module = f"{kind} {name}"
        elif sheet:
            module = sheet
        elif local and len(local) <= 2:
            module = " + ".join(labels[r] for r in sorted(local))
        elif hubs:
            module = " + ".join(hubs)
        elif votes:
            module = labels[min(votes, key=lambda r: (-votes[r], r))]
        else:
            module = families[name] or name
        edges = _tree(points, groups, roots)
        records[z] = {
            "name": name,
            "module": module,
            "family": families[name],
            "kind": kind,
            "critical": (_PRIORITY[kind] if contract is None
                         else contract["nets"][name]["priority"] / 100),
            "links": [[a, b] for _, _, a, b in edges],
            "lengths_mm": [round(length, 6) for _, length, _, _ in edges],
            "cross_links": [[a, b] for cross, _, a, b in edges if cross],
            "port_modules": {str(i): roots[i] for i in sorted(points)},
            "shared_refs": hubs,
            "ports": sorted(points),
        }
    return records


if __name__ == "__main__":
    import argparse

    argparse.ArgumentParser(description=__doc__).parse_args()
