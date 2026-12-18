"""Independent reconstruction tests and optional text-size benchmark."""

import json
import tempfile
import unittest
from pathlib import Path
from uuid import uuid4

import brief as b
import pcb_geometry as geometry
import tokens as t


def reconstruct(v, original):
    if "raw" in v:
        return v["raw"]
    if "pads_by_ref" in v:
        return v["pads_by_ref"]
    if "part_columns" not in v:
        return dict(
            v["global"],
            pads=[dict(zip(v["pad_columns"], r, strict=True)) for r in v["pads"]],
        )
    keyed = v["part_columns"][0] == "ref_key"
    parts = {} if keyed else []
    for row in v["parts"]:
        item = dict(zip(v["part_columns"], row, strict=True))
        pads = item["pads"]
        if "pad_columns" in v:
            item["pads"] = [dict(zip(v["pad_columns"], r, strict=True)) for r in pads]
        elif "patterns" in v:
            i, nn = pads
            item["pads"] = [
                a[:1] + [n] + a[1:]
                for a, n in zip(v["patterns"][int(i)], nn, strict=True)
            ]
        if "footprint_by_index_0" in v and isinstance(item["footprint"], b.Number):
            item["footprint"] = v["footprint_by_index_0"][int(item["footprint"])]
        if keyed:
            ref = item.pop("ref_key")
            if v.get("other_fields_inline"):
                item = dict(item["other_fields"], pads=item["pads"])
            parts[ref] = item
        else:
            parts.append(item)
    return dict(v["global"], parts=parts) if "global" in v else parts


def canonical(x):
    if isinstance(x, dict):
        return {k: canonical(v) for k, v in sorted(x.items())}
    if isinstance(x, list):
        return [canonical(v) for v in x]
    return x


def verify_file(path):
    raw = path.read_bytes()
    text = raw.decode("utf-8-sig")
    small = b.view(path)
    if path.suffix == ".kicad_pcb":
        source = b.sexprs(text)
        for ids, encoded in ((True, b.view(path, ids=True)), (False, small)):
            header, body = encoded.split("\n", 1)
            chunks = b.sexprs("(kicad_pcb " + body + ")")
            if json.loads(header).get("format") == geometry.FORMAT:
                chunks = geometry.unpack(chunks, hidden=not ids)
            if len(chunks) != len(source):
                raise ValueError("PCB record count mismatch")
            for old, new in zip(source, chunks, strict=True):
                if len(old) != len(new):
                    raise ValueError("PCB token count mismatch")
                for i, (a, x) in enumerate(zip(old, new, strict=True)):
                    if a == x:
                        continue
                    if (
                        not ids
                        and old[1] in ("footprint", "module")
                        and x == "@id"
                        and old[i - 2 : i] == ["(", "uuid"]
                        and geometry.UUID.fullmatch(a)
                    ):
                        continue
                    raise ValueError("PCB token mismatch")
        expanded = b.view(path, expanded=True).split("\n", 1)[1]
        if b.sexprs("(kicad_pcb " + expanded + ")") != source:
            raise ValueError("Expanded PCB mismatch")
    else:
        orig = b.load(text)
        full = b.load(b.view(path, ids=True))
        if b.dump(canonical(reconstruct(full, orig))) != b.dump(canonical(orig)):
            raise ValueError("Record mismatch " + path.name)
        if orig.get("version") == "fullpcb-v1":
            for part in orig["parts"]:
                part.pop("uuid", None)
                for pad in part["pads"]:
                    pad.pop("uuid", None)
        if b.dump(canonical(reconstruct(b.load(small), orig))) != b.dump(
            canonical(orig)
        ):
            raise ValueError("Default view mismatch " + path.name)
    if raw != path.read_bytes():
        raise ValueError("Source changed during verification")
    return text, small


class Views(unittest.TestCase):
    def test_exact(self):
        data = b.load(
            '{"unit":"mil","parts":{"U1":{"pads":[["1","a",0.12345678901234567890],["1","",-0.0]]},"U2":{"pads":[["1","b",0.12345678901234567890],["1","",-0.0]]},"U3":{"pads":[]}}}'
        )
        view = b.compact(data)
        self.assertEqual(len(view["patterns"]), 2)
        self.assertEqual(b.dump(data), b.dump(reconstruct(view, data)))
        self.assertEqual(len(b.compact(data, nets=["a"])["parts"]), 1)
        with self.assertRaises(ValueError):
            b.compact(data, refs=["BAD"])
        with self.assertRaises(ValueError):
            b.load('{"U1":1,"U1":2}')

    def test_survey(self):
        d = {
            "layers": ["F", "B"],
            "pads": [
                {"key": "U.2.3#0", "net": "N", "drill": [1, 2]},
                {"key": "U.2.3#1", "net": "N", "drill": [1, 2]},
            ],
        }
        self.assertEqual(reconstruct(b.compact(d, refs=["U.2"]), d), d)

    def test_native(self):
        s = '(kicad_pcb (layers (0 "F.Cu" signal))(footprint "a(b)" (property "Reference" "C1")(pad "1" smd rect))(zone (keepout (tracks not_allowed))))'
        self.assertIn("a(b)", next(b.native(s, ["C1"], False)))
        self.assertIn("keepout", "".join(b.native(s, [], True)))
        with self.assertRaises(ValueError):
            list(b.native(s[:-1], [], True))

    def test_full(self):
        d = {
            "version": "fullpcb-v1",
            "parts": [
                {
                    "ref": "C" + str(i),
                    "footprint": "package-long0123456789",
                    "uuid": str(i),
                    "locked": "mechanical",
                    "pads": [{"pin": "1", "net": "A", "uuid": str(i)}],
                }
                for i in range(10)
            ],
        }
        with tempfile.TemporaryDirectory() as w:
            p = Path(w) / "task.json"
            p.write_text(json.dumps(d), encoding="utf8")
            verify_file(p)
            v = json.loads(b.view(p, refs=["C2"], ids=True))
            self.assertEqual(v["parts"][0][2], "2")
            self.assertEqual(v["global"]["version"], "fullpcb-v1")


class Usage(unittest.TestCase):
    def test_counts(self):
        with tempfile.TemporaryDirectory() as w:
            root = Path(w)
            parent = str(uuid4())
            uid = str(uuid4())

            def file(k, src):
                path = root / "2026/01/01" / ("rollout-example-" + k + ".jsonl")
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(
                    json.dumps(
                        {"type": "session_meta", "payload": {"id": k, "source": src}}
                    )
                    + "\n",
                    encoding="utf8",
                )
                return path

            file(parent, "cli")
            f = file(uid, {"subagent": {"thread_spawn": {"parent_thread_id": parent}}})

            def event(k, sec, **p):
                with f.open("a", encoding="utf8") as h:
                    print(
                        json.dumps(
                            {
                                "timestamp": f"2026-01-01T00:00:0{sec}Z",
                                "type": k,
                                "payload": p,
                            }
                        ),
                        file=h,
                    )

            def usage(sec, a, c, o):
                event(
                    "event_msg",
                    sec,
                    type="token_count",
                    info={"total_token_usage": dict(zip(t.KEYS, [a, c, o, a + o]))},
                )

            self.assertEqual(len(t.discover(root, [parent], True)), 2)
            event(
                "response_item",
                1,
                type="custom_tool_call",
                name="exec",
                call_id="x",
                input="view_image hidden_content",
            )
            event(
                "response_item",
                1,
                type="custom_tool_call_output",
                call_id="x",
                output=[{"type": "input_image", "image_url": "hidden_content"}],
            )
            usage(2, 100, 20, 10)
            usage(3, 100, 20, 10)
            usage(4, 260, 120, 23)
            summary, rows = t.report([f])
            self.assertNotIn("hidden_content", str((summary, rows)))
            self.assertEqual(len(rows), 2)
            self.assertEqual(rows[1]["context_delta"], 50)
            self.assertEqual(rows[1]["images"], 1)
            self.assertEqual(summary["totals"]["uncached_io"], 163)
            self.assertEqual(summary["totals"]["io_ex_first_input"], 83)
            self.assertEqual(t.scan(f, t.instant("2026-01-01T00:00:04Z"))[0], [rows[1]])
            usage(5, 80, 10, 3)
            with self.assertRaises(ValueError):
                t.scan(f)


if __name__ == "__main__":
    unittest.main()
