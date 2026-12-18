import unittest

import shapely as sh

from scripts.pcb_cleanup import simplify


def edge(k, p, q, n="rail", l=7, w=0.2, arc=0):
    return (k, n, l, p, q, w, arc)


def run(edges, lands=(), fixed=(), layers=(7,), guard=None):
    return simplify(
        edges,
        list(lands),
        set(fixed),
        "return",
        guard or {},
        gap=0.18,
        via_gap=0.21,
        margin=0.32,
        pour_layers=set(layers),
    )


def feed(transform=lambda x, y: (x, y)):
    f = transform
    rows = [
        edge("bus", f(-2, 0), f(2, 0)),
        edge("stub", f(0, 0), f(0, 3)),
        edge("feed", f(0.3, 0), f(0.3, 5)),
        edge("turn", f(0.3, 5), f(0.5, 5.2), arc=-90),
        edge("tail", f(0.5, 5.2), f(4, 5.2)),
    ]
    return rows, [
        ("rail", 7, "pad", sh.Polygon([f(-0.45, 2.5), f(0.45, 2.5), f(0.45, 3.5), f(-0.45, 3.5)]))
    ]


class CleanupTests(unittest.TestCase):
    def test_recenter_and_rotate(self):
        for transform in (lambda x, y: (x, y), lambda x, y: (3 - y, x - 10), lambda x, y: (-x, -y)):
            e, o = feed(transform)
            edit = run(e, o)["stub"]
            self.assertEqual(edit["reason"], "shared_pad_feed")
            self.assertEqual(edit["route"][0][3:5], (transform(0, 0), transform(0, 5)))
            self.assertEqual(edit["route"][-1][4], transform(4, 5.2))
            self.assertEqual(sum(x[-1] for x in edit["route"]), -90)

    def test_keep_protected_and_unequal_width(self):
        e, o = feed()
        self.assertFalse(run(e, o, ["rail"]))
        e[2] = edge("feed", (0.3, 0), (0.3, 5), w=0.3)
        self.assertFalse(run(e, o))

    def test_keep_intermediate_taps_and_vias(self):
        e, o = feed()
        self.assertFalse(run(e + [edge("tap", (0.3, 2), (2, 2))], o))
        self.assertFalse(run(e, o + [("rail", 7, "via", sh.Point(0.3, 2).buffer(0.3))]))
        self.assertFalse(run(e, o + [("foreign", 7, "pad", sh.box(-0.4, 4, -0.2, 4.4))]))
        self.assertFalse(run(e, o, guard={7: sh.STRtree([sh.Point(0, 4)])}))

    def test_delete_only_full_copper_coverage(self):
        e = [
            edge("long", (0, 0), (9, 0)),
            edge("short", (0, 0), (3, 0)),
            edge("foreign", (0, 0), (3, 0), "another"),
            edge("wide", (6, 0), (8, 0), w=0.25),
            edge("other", (1, 0), (2, 0), l=8),
        ]
        self.assertEqual(set(run(e)), {"short"})
        pair = [e[0], edge("reverse", (9, 0), (0, 0))]
        self.assertEqual(len(run(pair)), 1)

    def test_new_tip_after_removing_its_parent(self):
        e = [edge("a", (0, 0), (6, 0), "return"), edge("b", (2, 0), (2, 4), "return")]
        o = [("return", 7, "via", sh.Point(2, 4).buffer(0.35))]
        self.assertEqual(set(run(e, o)), {"a", "b"})
        self.assertFalse(run(e, o, layers=(1,)))
        self.assertFalse(run(e, o, fixed=["return"]))

    def test_keep_real_bridge_and_junction(self):
        o = [("return", 7, "pad", sh.Point(x, y).buffer(0.3)) for x, y in ((0, 0), (2, 0), (1, 1))]
        e = [edge(str(i), p, (1, 0), "return") for i, p in enumerate([(0, 0), (2, 0), (1, 1)])]
        self.assertFalse(run(e, o))
        self.assertFalse(run(e[:2], o))

    def test_copper_inside_land(self):
        e = [edge("covered", (0, 0), (0.15, 0)), edge("extends", (0, 0), (0.28, 0))]
        for kind in ("pad", "via"):
            edits = run(e, [("rail", 7, kind, sh.Point(0, 0).buffer(0.32))])
            self.assertEqual(edits["covered"]["reason"], "inside_" + kind)
            self.assertNotIn("extends", edits)

    def test_ids_must_be_unique(self):
        t = edge("dup", (0, 0), (2, 0))
        with self.assertRaises(ValueError):
            run([t, t])
