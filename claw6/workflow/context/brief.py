"""Read-only compact views for Claw6, preserving decimal literals and all pad rows."""

import argparse
import json
import re
import sys
from pathlib import Path

import brief_cache as cache
import pcb_geometry as geometry


class Number(str):
    """An unmodified JSON number literal."""


def dump(x):
    if isinstance(x, Number):
        return str(x)
    if isinstance(x, dict):
        return "{" + ",".join(dump(k) + ":" + dump(v) for k, v in x.items()) + "}"
    if isinstance(x, list):
        return "[" + ",".join(dump(v) for v in x) + "]"
    return json.dumps(x, ensure_ascii=False, allow_nan=False)


def obj(pairs):
    d = dict(pairs)
    if len(d) != len(pairs):
        raise ValueError("Duplicate JSON field")
    return d


def load(s):
    def bad(x):
        raise ValueError("Invalid number " + x)

    return json.loads(
        s,
        object_pairs_hook=obj,
        parse_float=Number,
        parse_int=Number,
        parse_constant=bad,
    )


def uniform(rows):
    if not rows or not isinstance(rows[0], dict):
        return []
    keys = list(rows[0])
    return keys if all(isinstance(r, dict) and list(r) == keys for r in rows) else []


def pack(data):
    """Store complete columns including UUIDs, independent of the next query."""
    if not isinstance(data, dict):
        raise TypeError("Expected a board object")
    out = {}
    if "parts" in data and isinstance(data["parts"], (list, dict)):
        out["global"] = {k: v for k, v in data.items() if k != "parts"}
        parts = data["parts"]
        keyed = isinstance(parts, dict)
        items = list(parts.items()) if keyed else [(p["ref"], p) for p in parts]
    elif (
        isinstance(data.get("pads"), list)
        and uniform(data["pads"])
        and "key" in data["pads"][0]
    ):
        out["global"] = {k: v for k, v in data.items() if k != "pads"}
        pads = data["pads"]
        keys = uniform(pads)
        out["pad_columns"] = keys
        out["pads"] = [[p[k] for k in keys] for p in pads]
        items = None
    elif data and all(
        isinstance(p, dict) and isinstance(p.get("pads"), list) for p in data.values()
    ):
        keyed = True
        items = list(data.items())
        out["note"] = (
            "parts.json: original positional pad arrays; consult board schema for units"
        )
    elif data and all(
        isinstance(v, list) and all(isinstance(a, list) and len(a) == 8 for a in v)
        for v in data.values()
    ):
        out["pad_columns"] = [
            "pin",
            "net",
            "x_mm",
            "y_mm",
            "w_mm",
            "h_mm",
            "deg",
            "layers_1based",
        ]
        out["pads_by_ref"] = {r: v for r, v in data.items()}
        items = None
    else:
        return {"raw": data}
    if items is not None:
        records = [p for _, p in items]
        fields = uniform(records)
        if (
            not fields
            and keyed
            and records
            and all(isinstance(p, dict) and "pads" in p for p in records)
        ):
            # Optional fields must be distinguishable from an explicit null.
            fields = ["other_fields", "pads"]
            items = [
                (
                    ref,
                    {
                        "other_fields": {k: v for k, v in p.items() if k != "pads"},
                        "pads": p["pads"],
                    },
                )
                for ref, p in items
            ]
            out["other_fields_inline"] = True
        if not fields or "pads" not in fields:
            return {"raw": data}
        allpads = [a for p in records for a in p["pads"]]
        pc = uniform(allpads)
        arrays = all(isinstance(a, list) and len(a) >= 2 for a in allpads)
        if not arrays and not (pc and "net" in pc):
            return {"raw": data}
        full = data.get("version") == "fullpcb-v1"
        if full:
            out["note"] = (
                "Position: nm, degrees, KiCad layer id. Unlocked input positions are staging only. Bbox is not outline. Read native geometry, rule areas, project rules and schematics separately."
            )
        rows = []
        out["part_columns"] = (["ref_key"] if keyed else []) + fields
        if pc:
            out["pad_columns"] = pc
        patterns = {}
        geometry = []
        # In positional schemas only column 1 is the net. Keep pin, order and all geometry.
        use_patterns = arrays and len(items) > 2 and bool(allpads)
        aliases = {}
        if "footprint" in fields and len(items) > 8:
            for _, p in items:
                fp = p["footprint"]
                if type(fp) is str and len(fp) > 12 and fp not in aliases:
                    aliases[fp] = len(aliases)
            if (
                aliases
                and all(type(p["footprint"]) is str for p in records)
                and len(aliases) * 2 <= len(items)
            ):
                out["footprint_by_index_0"] = list(aliases)
            else:
                aliases = {}
        for ref, p in items:
            pads = p["pads"]
            nn = [a[1] if arrays else a["net"] for a in pads]
            if use_patterns:
                shape = [a[:1] + a[2:] for a in pads]
                key = dump(shape)
                if key not in patterns:
                    patterns[key] = len(geometry)
                    geometry.append(shape)
                values = [patterns[key], nn]
            elif arrays:
                values = pads
            else:
                values = [[a[k] for k in pc] for a in pads]
            row = [ref] if keyed else []
            for k in fields:
                if k == "pads":
                    row.append(values)
                elif k == "footprint" and isinstance(p[k], str) and p[k] in aliases:
                    row.append(aliases[p[k]])
                else:
                    row.append(p[k])
            rows.append(row)
        if use_patterns:
            out["pads_encoding"] = (
                "[pattern index from 0, nets in order]. Insert each net at index 1 in corresponding pattern pad."
            )
            out["patterns"] = geometry
        out["parts"] = rows
    return out


def project(out, ids, refs, nets):
    """Filter packed rows, retaining local pattern indices and original order."""
    if (
        not refs
        and not nets
        and (ids or out.get("global", {}).get("version") != "fullpcb-v1")
    ):
        return out
    refs = set(refs)
    nets = set(nets)
    hit_refs, hit_nets = set(), set()

    def select(ref, ns):
        matches = nets.intersection(ns)
        if ref in refs:
            hit_refs.add(ref)
        hit_nets.update(matches)
        return not (refs or nets) or ref in refs or bool(matches)

    if "parts" in out:
        cols = out["part_columns"]
        pc = out.get("pad_columns", [])
        ri = cols.index("ref_key" if cols[0] == "ref_key" else "ref")
        pi = cols.index("pads")
        hide = not ids and out.get("global", {}).get("version") == "fullpcb-v1"
        if hide:
            # Preserve header order so previously frozen views stay byte-identical.
            out = {"global": out["global"], "note": out["note"], "ids": "", **out}
            out["ids"] = (
                "UUIDs by original part/pad order, query with --ids. Never merge duplicate pins."
            )
            out["part_columns"] = [k for k in cols if k != "uuid"]
            if pc:
                out["pad_columns"] = [k for k in pc if k != "uuid"]
        alias = out.pop("footprint_by_index_0", None) if refs or nets else None
        indices = {}
        rows = []
        for row in out["parts"]:
            pads = row[pi]
            if "patterns" in out:
                index, nn = pads
            else:
                ni = pc.index("net") if pc else 1
                nn = [p[ni] for p in pads]
            if not select(row[ri], nn):
                continue
            row = row.copy()
            if alias:
                fi = cols.index("footprint")
                if isinstance(row[fi], (Number, int)):
                    row[fi] = alias[int(row[fi])]
            if "patterns" in out:
                row[pi] = [indices.setdefault(int(index), len(indices)), nn]
            if hide:
                if "uuid" in pc:
                    row[pi] = [
                        [v for k, v in zip(pc, p, strict=True) if k != "uuid"]
                        for p in pads
                    ]
                row = [v for k, v in zip(cols, row, strict=True) if k != "uuid"]
            rows.append(row)
        out["parts"] = rows
        if "patterns" in out:
            out["patterns"] = [out["patterns"][i] for i in indices]
    elif "pads" in out:
        keys = out["pad_columns"]
        out["pads"] = [
            p
            for p in out["pads"]
            if select(
                p[keys.index("key")].split("#")[0].rsplit(".", 1)[0],
                [p[keys.index("net")]],
            )
        ]
    elif "pads_by_ref" in out:
        out["pads_by_ref"] = {
            r: v for r, v in out["pads_by_ref"].items() if select(r, [a[1] for a in v])
        }
    elif refs or nets:
        raise ValueError("Unknown schema, cannot safely filter")
    if refs - hit_refs or nets - hit_nets:
        raise ValueError("Unknown ref or net. Use exact case and name.")
    return out


def compact(data, ids=False, refs=(), nets=()):
    return project(pack(data), ids, refs, nets)


def sexprs(text):
    """Split top-level objects of KiCad PCB without changing quoted strings."""
    tok = geometry.TOKEN
    stack = 0
    chunks = []
    curr = []
    prev = 0
    for m in tok.finditer(text):
        if text[prev : m.start()].strip():
            raise ValueError("Invalid KiCad quoting")
        prev = m.end()
        w = m[0]
        if w == "(":
            stack += 1
        if stack < 1 or (stack == 1 and w not in ("(", "kicad_pcb", ")")):
            raise ValueError("Expected one KiCad PCB")
        if stack >= 2:
            curr.append(w)
        if w == ")":
            if stack == 2:
                chunks.append(curr)
                curr = []
            stack -= 1
    if (
        stack
        or text[prev:].strip()
        or not chunks
        or not re.match(r"^\s*\(\s*kicad_pcb\b", text)
    ):
        raise ValueError("Incomplete PCB")
    return chunks


def native(text, refs, board):
    return geometry.expanded(geometry.pack(sexprs(text)), refs, board)


def view(path, ids=False, refs=(), nets=(), board=False, *, stats=None, expanded=False):
    raw = path.read_bytes()
    pcb = path.suffix == ".kicad_pcb"

    def build(text):
        if not pcb:
            return dump(pack(load(text)))
        source = sexprs(text)
        packed = geometry.pack(source)
        # Never publish a new cache entry if even one atom changes on expansion.
        restored = "(kicad_pcb " + "\n".join(geometry.expanded(packed)) + ")"
        if source != sexprs(restored):
            raise ValueError("PCB geometry round trip failed")
        return dump(packed)

    fmt = geometry.FORMAT if pcb else cache.FORMAT
    data, digest, state = cache.fetch(
        raw, "pcb" if pcb else "json", build, load, version=fmt
    )
    if stats is not None:
        stats.update(cache=state, format=fmt, sha256=digest)
    head = {
        "source": path.name,
        "sha256": digest,
        "scope": {"refs": list(refs), "nets": list(nets), "non_footprint_only": board}
        if refs or nets or board
        else "all records in this file",
    }
    if path.suffix == ".kicad_pcb":
        if nets:
            raise ValueError("Use task.json or pads.json for net lookup")
        if stats is not None:
            stats.update(
                geometry_groups=len(data.get("geometry", [])),
                footprint_types=len(data.get("types", [])),
                instances=sum(isinstance(r, list) for r in data.get("records", [])),
            )
        if refs or board or expanded or "plain" in data or not data["types"]:
            lines = geometry.expanded(data, refs, board)
        else:
            head.update(
                format=fmt,
                legend="@use T instantiates @type T; (@G I) inserts @geometry I. Insert @sN from @style, then replace each @slot by its next atom in that instance's (slot ...) list, left to right. Quoted strings are literal.",
                ids="inline"
                if ids
                else "unreferenced footprint UUIDs @id available via --ids or --ref",
            )
            lines = geometry.definitions(data, ids)
        return dump(head) + "\n" + "\n".join(lines)
    if expanded:
        raise ValueError("--expanded is for .kicad_pcb only")
    if board:
        raise ValueError("--board is for .kicad_pcb only")
    body = project(data, ids, refs, nets)
    for key in ("parts", "pads", "pads_by_ref"):
        if key in body:
            table = body.pop(key)
            prefix = dump(dict(head, **body))[:-1] + "," + dump(key) + ":"
            if isinstance(table, dict):
                return (
                    prefix
                    + "{\n"
                    + ",\n".join(dump(k) + ":" + dump(v) for k, v in table.items())
                    + "}}"
                )
            return prefix + "[\n" + ",\n".join(map(dump, table)) + "]}"
    return dump(dict(head, **body))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("file", type=Path)
    p.add_argument("--ids", action="store_true", help="include instance UUIDs inline")
    p.add_argument(
        "--expanded",
        action="store_true",
        help="KiCad objects without factoring, including UUIDs",
    )
    p.add_argument("--ref", action="append", default=[])
    p.add_argument("--net", action="append", default=[])
    p.add_argument(
        "--board", action="store_true", help="all KiCad non-footprint records"
    )
    p.add_argument("--stats", action="store_true", help="show size only")
    p.add_argument(
        "--tokens",
        action="store_true",
        help="estimate with optional tiktoken o200k_base",
    )
    a = p.parse_args()
    info = {}
    s = view(a.file, a.ids, a.ref, a.net, a.board, stats=info, expanded=a.expanded)
    if a.stats or a.tokens:
        snapshot = a.file.read_bytes()
        if cache.sha(snapshot) != info["sha256"]:
            raise RuntimeError("Source changed while computing statistics")
        original = snapshot.decode("utf-8-sig")
        report = {
            **info,
            "file": a.file.name,
            "partial": bool(a.ref or a.net or a.board),
            "original_bytes": len(original.encode()),
            "view_bytes": len(s.encode()),
        }
        if a.tokens:
            import tiktoken

            enc = tiktoken.get_encoding("o200k_base")
            report["o200k_base_estimate"] = [
                len(enc.encode_ordinary(x)) for x in (original, s)
            ]
        print(dump(report))
    else:
        sys.stdout.buffer.write(s.encode("utf8") + b"\n")


if __name__ == "__main__":
    main()
