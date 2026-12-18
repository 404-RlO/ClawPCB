"""Bind a layout-independent module contract to a pin map and electrical rules.

Input JSON has a pinmap {ref: {pin: net}} and optional build() keyword arguments.
Only declared roles impose constraints. Inferred module boundaries, names and
priorities are scheduling hints. No locations or routes are required.
"""

import argparse
import hashlib
import json
import sys
from collections import defaultdict
from pathlib import Path

if __package__:
    from .pcb_electrical import bind, parse, require
    from benchmark.evaluator.portable import functional
else:
    from pcb_electrical import bind, parse, require

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "benchmark/evaluator"))
    try:
        from portable import functional
    finally:
        sys.path.pop(0)


FORMAT = "claw5.modules/v1"
PRIORITY = {k: round(100 * v) for k, v in functional._PRIORITY.items()}
PRIORITY.update(crystal=100, differential=99)
RAILS = {"ground", "power"}


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _load(path):
    def unique(items):
        require(len(items) == len(dict(items)), "duplicate JSON field")
        return dict(items)

    return json.loads(path.read_bytes(), object_pairs_hook=unique)


def _name(value):
    return isinstance(value, str) and value and value == value.strip()


def _names(values):
    require(
        isinstance(values, (list, tuple, set, frozenset))
        and all(map(_name, values))
        and len(set(values)) == len(values),
        "expected distinct names",
    )
    return sorted(values)


def placement_groups(topology, role_groups=()):
    """Import rigid partners and repeated role blocks, never poses or patterns.

    A family of repeated components in pcb_autoplace.topology is not one block.
    Crystal bindings come separately from the validated electrical profile.
    """
    groups = {}
    seen = set()
    for kind, rows in (("pair", topology["pairs"]), ("block", role_groups)):
        for row in rows:
            refs = _names(list(row.values()) if kind == "block" else row)
            require(len(refs) >= 2 and seen.isdisjoint(refs), "invalid placement group")
            seen.update(refs)
            groups[kind + ":" + refs[0]] = refs
    return dict(sorted(groups.items()))


def _owners(pads, kinds, pinmap, groups, bindings):
    """Find local branches after cutting rails, large fan-outs and shared hubs.

    A single signal from a hub to several connected parts can represent a
    peripheral block. Never flood through another hub, an explicit block or
    an electrical anchor. For ambiguous attachments retain the portable
    single-neighbour assignments, including isolated rail-only devices.
    """
    local, shared, _, _ = functional._modules(pads, kinds)
    owner = {}
    for key, refs in groups.items():
        require(
            _name(key) and refs and set(refs) <= pinmap.keys() and not owner.keys() & set(refs),
            "unknown, empty or overlapping module",
        )
        owner.update(dict.fromkeys(refs, key))

    def assign(key, refs):
        require(key not in groups, "reserved module ID " + key)
        owner.update(dict.fromkeys(refs, key))

    fixed = set(owner)
    cores = set()
    for binding in bindings:
        anchor = binding["anchor"]
        refs = {anchor, *binding["parts"]}
        if refs & fixed:
            require(
                refs <= fixed and len({owner[r] for r in refs}) == 1,
                "electrical group split by placement",
            )
        else:
            assign("core:" + anchor, refs)
            cores.add(anchor)

    terminals = defaultdict(set)
    for pad in pads:
        if kinds[pad["net"]] not in RAILS:
            terminals[pad["net"]].add(pad["ref"])
    incident = defaultdict(set)
    for name, refs in terminals.items():
        if 2 <= len(refs) <= 8:
            for ref in refs:
                incident[ref].add(name)
    cut = owner.keys() | {r for r in shared if len(incident[r]) >= 5}
    pending = set(incident) - cut
    for first in sorted(pending):
        if first not in pending:
            continue
        stack, component, boundary = [first], set(), set()
        while stack:
            ref = stack.pop()
            if ref not in pending:
                continue
            pending.remove(ref)
            component.add(ref)
            for name in incident[ref]:
                if terminals[name] & cut:
                    boundary.add(name)
                stack.extend(terminals[name] & pending)
        if len(component) >= 2 and len(boundary) == 1:
            assign("branch:" + first, component)

    unassigned = pinmap.keys() - owner.keys()
    for ref in sorted(unassigned):
        neighbor = local.get(ref, ref)
        if neighbor in unassigned:
            assign("part:" + neighbor, [ref])
        elif neighbor in cores:
            # A controller may still have local passive terminations.
            owner[ref] = owner[neighbor]
        else:
            assign("part:" + ref, [ref])
    return owner


def build(pinmap, *, electrical=None, pairs=(), ground=(), supply=(), analog=(),
          clock=(), protected=(), groups=None, metadata=None, net_classes=None):
    """Compile before placement. Empty net labels are open pins, never a shared net."""
    require(isinstance(pinmap, dict) and pinmap, "empty pinmap")
    metadata = {} if metadata is None else metadata
    require(isinstance(metadata, dict) and metadata.keys() <= pinmap.keys(), "metadata")
    net_classes = {} if net_classes is None else net_classes
    require(isinstance(net_classes, dict) and all(isinstance(v, str) for v in net_classes.values()),
            "net classes")
    pads = []
    connections = defaultdict(list)
    for ref, pins in pinmap.items():
        require(_name(ref) and isinstance(pins, dict), "component pinmap")
        attrs = metadata.get(ref, {})
        require(isinstance(attrs, dict) and all(isinstance(attrs.get(k, ""), str)
                for k in ("footprint", "value")), "component metadata")
        for pin, name in pins.items():
            require(_name(pin) and (name == "" or _name(name)), "pin or net name")
            if name:
                connections[name].append([ref, pin])
                pads.append(dict(net=name, ref=ref, footprint=attrs.get("footprint", ""),
                                 value=attrs.get("value", ""), cls=net_classes.get(name, "")))
    require(connections, "no connected pins")
    require(net_classes.keys() <= connections.keys(), "unknown net class assignment")

    ground = set(_names(ground))
    bindings, crystals = [], {}
    if electrical is not None:
        electrical = parse(_canonical(electrical))
        bindings = bind(electrical, pinmap)
        crystals = {name: r for r in electrical["rules"] for name in r["nets"]}
        ground.add(electrical["ground"])
    require(isinstance(pairs, (list, tuple)), "differential pairs")
    require(all(isinstance(pair, (list, tuple)) and len(pair) == 2 and all(map(_name, pair))
                for pair in pairs), "differential pair size")
    pairs = sorted(list(pair) for pair in pairs)
    differential = [n for pair in pairs for n in pair]
    declared = {}
    for kind, values in (
        ("crystal", list(crystals)), ("differential", differential), ("ground", ground),
        ("power", supply), ("analog", analog), ("clock", clock),
    ):
        for name in _names(values):
            require(name in connections and name not in declared, "unknown or conflicting net " + name)
            declared[name] = kind
    for name in _names(protected):
        require(name in connections, "unknown protected net " + name)
        declared.setdefault(name, "protected")
    data = {"pads": pads}
    kinds = functional._kinds(data, sorted(connections))
    kinds.update(declared)
    families = functional._families(data, kinds)
    groups = {} if groups is None else groups
    require(isinstance(groups, dict) and all(map(_name, groups)), "module IDs")
    groups = {key: _names(groups[key]) for key in sorted(groups)}
    owner = _owners(pads, kinds, pinmap, groups, bindings)
    members = defaultdict(list)
    for ref in sorted(owner):
        members[owner[ref]].append(ref)
    modules = {
        key: dict(members=members[key], internal=[], interfaces=[], critical_pins=[],
                  priority=0, source="declared" if key in groups else "inferred",
                  electrical_rules=[])
        for key in sorted(members)
    }
    for rule in bindings:
        mod = modules[owner[rule["anchor"]]]
        mod["electrical_rules"].append(rule["id"])
        mod["source"] = "electrical"
    nets = {}
    for name, pins in sorted(connections.items()):
        ids = sorted({owner[ref] for ref, _ in pins})
        kind = kinds[name]
        src = "declared" if name in declared else "inferred"
        priority = PRIORITY[kind]
        scope = "cross" if len(ids) > 1 else "internal"
        record = dict(kind=kind, priority=priority, scope=scope, modules=ids,
                      family=families[name], pins=sorted(pins), source=src)
        if name in crystals:
            rule = crystals[name]
            record.update(rule_id=rule["id"], layer=rule["layer"],
                          max_signal_vias=rule["max_signal_vias"])
        nets[name] = record
        for key in ids:
            mod = modules[key]
            mod["internal" if scope == "internal" else "interfaces"].append(name)
            mod["priority"] = max(mod["priority"], priority)
        if priority >= PRIORITY["ground"]:
            for ref, pin in record["pins"]:
                modules[owner[ref]]["critical_pins"].append([ref, pin])
    return dict(format=FORMAT, pinmap_sha256=hashlib.sha256(_canonical(pinmap).encode()).hexdigest(),
                electrical=electrical, pairs=pairs, protected=_names(protected),
                modules=modules, nets=nets)


def verify(contract, pinmap, **settings):
    """Rebind using the caller's trusted netlist and rules, including open pins."""
    require(_canonical(contract) == _canonical(build(pinmap, **settings)), "stale module contract")
    return contract


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("spec", type=Path)
    mode = cli.add_mutually_exclusive_group(required=True)
    mode.add_argument("--out", type=Path)
    mode.add_argument("--verify", type=Path)
    args = cli.parse_args()
    spec = _load(args.spec)
    if args.verify:
        verify(_load(args.verify), **spec)
        print("Module contract verified")
    else:
        result = build(**spec)
        with args.out.open("x", encoding="utf8") as fp:
            json.dump(result, fp, indent=2)
