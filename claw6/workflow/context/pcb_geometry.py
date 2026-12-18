"""Exact KiCad template factoring. Atoms remain quoted/raw as originally spelled."""

import json
import re
from collections import Counter, defaultdict

FORMAT = "claw6-pcb-v2"
TOKEN = re.compile(r'"(?:[^"\\]|\\.)*"|[()]|[^\s()"]+')
UUID = re.compile(r'"?[a-fA-F0-9]{8}(?:-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12}"?')


def join(tokens):
    return "".join(
        (" " if i and t not in ("(", ")") and tokens[i - 1] != "(" else "") + t
        for i, t in enumerate(tokens)
    )


def pieces(expr):
    """Yield single atoms or entire child lists, retaining duplicates and order."""
    depth = 0
    for i, x in enumerate(expr[1:-1], 1):
        if not depth:
            start = i
        depth += (x == "(") - (x == ")")
        if not depth:
            yield expr[start : i + 1]


def clean_id(tokens, i, counts):
    # Never hide a referenced identifier (e.g. group member) or unusual value.
    return (
        i >= 2
        and tokens[i - 2] == "("
        and tokens[i - 1] == "uuid"
        and UUID.fullmatch(tokens[i])
        and counts[tokens[i].strip('"')] == 1
    )


def styles(groups):
    # Fold only whole adjacent child expressions with exactly identical tokens.
    allowed = {
        "size",
        "drill",
        "layers",
        "roundrect_rratio",
        "solder_mask_margin",
        "solder_paste_margin",
        "stroke",
        "layer",
        "fill",
        "uuid",
    }
    fragments = []
    freq = Counter()
    for line in groups:
        row = []
        for item in pieces(["(", *TOKEN.findall(line), ")"]):
            row.append("(")
            pending = []
            for node in pieces(item):
                if len(node) > 1 and node[1] in allowed:
                    pending.extend(node)
                else:
                    if pending:
                        row.append(tuple(pending))
                        freq[tuple(pending)] += 1
                        pending = []
                    row.extend(node)
            if pending:
                row.append(tuple(pending))
                freq[tuple(pending)] += 1
            row.append(")")
        fragments.append(row)
    codes = {
        k: "@s" + str(i)
        for i, k in enumerate(k for k, n in freq.items() if n >= 3 and len(k) >= 9)
    }
    rows = []
    for row in fragments:
        out = []
        for x in row:
            if isinstance(x, str):
                out.append(x)
            elif x in codes:
                out.append(codes[x])
            else:
                out.extend(x)
        rows.append(join(out))
    return {code: join(tokens) for tokens, code in codes.items()}, rows


def insert_styles(atoms, styles):
    result = []
    for x in atoms:
        if x in styles:
            result.extend(styles[x])
        else:
            result.append(x)
    return result


def pack(chunks):
    counts = Counter(
        x.strip('"') for chunk in chunks for x in chunk if UUID.fullmatch(x)
    )
    if any(x.startswith("@") for chunk in chunks for x in chunk):
        # Future grammar with unquoted reserved markers. Leave the entire board intact.
        return {"plain": [join(x) for x in chunks]}
    geom = {}
    types = {}
    records = []
    for chunk in chunks:
        if chunk[1] not in ("footprint", "module"):
            records.append(join(chunk))
            continue
        bindings = defaultdict(list)
        names = []
        template = ["("]
        run = []

        def flush(run=run, template=template):
            if run:
                key = join(run)
                template.extend(["(", "@G", str(geom.setdefault(key, len(geom))), ")"])
                run.clear()

        for node in pieces(chunk):
            tag = node[1] if len(node) > 1 else ""
            is_geometry = tag == "pad" or tag.startswith("fp_")
            if not is_geometry:
                flush()
            slots = {}
            if tag == "at":
                # Only a direct child is the component pose. Pad transforms stay literal.
                slots.update(zip(range(2, len(node) - 1), ("x", "y", "deg")))
            if tag == "path" and len(node) == 4:
                slots[2] = "path"
            if tag == "property" and len(node) > 4:
                slots[3] = {'"Reference"': "ref", '"Value"': "value"}.get(
                    node[2], "prop"
                )
            if tag == "fp_text" and len(node) > 4 and node[2] in ("reference", "value"):
                slots[3] = "ref" if node[2] == "reference" else "value"
            if slots.get(3) == "ref":
                names.append(
                    json.loads(node[3]) if node[3].startswith('"') else node[3]
                )
            target = run if is_geometry else template
            for i, atom in enumerate(node):
                slot = slots.get(i)
                if clean_id(node, i, counts):
                    slot = "id"
                elif tag == "pad" and i >= 2 and node[i - 2 : i] == ["(", "net"]:
                    slot = "net"
                if slot and atom not in ("(", ")"):
                    bindings[slot].append(atom)
                    atom = "@" + slot
                target.append(atom)
        flush()
        template.append(")")
        key = join(template)
        records.append([names, types.setdefault(key, len(types)), dict(bindings)])
    codes, groups = styles(geom)
    return {
        "styles": codes,
        "geometry": groups,
        "types": list(types),
        "records": records,
    }


def definitions(data, ids):
    for k, line in data["styles"].items():
        yield "(@style " + k + line + ")"
    for i, line in enumerate(data["geometry"]):
        yield "(@geometry " + str(i) + line + ")"
    for i, line in enumerate(data["types"]):
        yield "(@type " + str(i) + line + ")"
    for record in data["records"]:
        if isinstance(record, str):
            yield record
            continue
        _, index, values = record
        slots = "".join(
            "(" + k + " " + " ".join(v) + ")"
            for k, v in values.items()
            if ids or k != "id"
        )
        yield "(@use " + str(index) + slots + ")"


def expand(template, geometry, values, hidden=False):
    """Substitute occurrences per slot in original order, never by pad number."""
    offsets = Counter()
    result = []

    def emit(atoms):
        for x in atoms:
            if not x.startswith("@") or (hidden and x == "@id"):
                result.append(x)
                continue
            key = x[1:]
            result.append(values[key][offsets[key]])
            offsets[key] += 1

    for node in pieces(template):
        if len(node) == 4 and node[1] == "@G":
            emit(geometry[int(node[2])])
        else:
            emit(node)
    if offsets != {k: len(v) for k, v in values.items()}:
        raise ValueError("PCB slot mismatch")
    return ["(", *result, ")"]


def expanded(data, refs=(), board=False):
    if refs and board:
        raise ValueError("Use --board or --ref separately")
    if "plain" in data:
        if refs or board:
            raise ValueError("Unrecognized marker, use the full board")
        yield from data["plain"]
        return
    codes = {k: TOKEN.findall(v) for k, v in data["styles"].items()}
    geometry = (
        [insert_styles(TOKEN.findall(line), codes) for line in data["geometry"]]
        if not board
        else []
    )
    types = [TOKEN.findall(line) for line in data["types"]] if not board else []
    found = set()
    for record in data["records"]:
        if isinstance(record, str):
            if not refs:
                yield record
        elif not board:
            names, index, values = record
            if refs and not set(names).intersection(refs):
                continue
            found.update(names)
            yield join(expand(types[int(index)], geometry, values))
    if set(refs) - found:
        raise ValueError("Unknown footprint ref")


def unpack(chunks, hidden=False):
    """Decode the actual model-facing text, independently of the cache."""
    geometry = []
    types = []
    result = []
    codes = {}
    for node in chunks:
        if node[1] == "@style":
            codes[node[2]] = node[3:-1]
        elif node[1] in ("@geometry", "@type"):
            table = geometry if node[1] == "@geometry" else types
            if int(node[2]) != len(table):
                raise ValueError("Nonsequential template id")
            table.append(insert_styles(node[3:-1], codes))
        elif node[1] == "@use":
            blocks = list(pieces(node))[2:]
            values = {x[1]: x[2:-1] for x in blocks}
            if len(values) != len(blocks):
                raise ValueError("Duplicate slot list")
            result.append(expand(types[int(node[2])], geometry, values, hidden))
        else:
            result.append(node)
    return result
