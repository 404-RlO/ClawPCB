import unittest
from math import sqrt
from scripts.pcb_bundle_diagonal import evaluate
from scripts.pcb_direction import metrics


def line(n, x, size=3, layer=1, slope=1, offset=0):
    return dict(net=n, a=(x + offset, offset*slope),
                b=(x + size + offset, (size + offset)*slope), layer=layer)


class BundleTest(unittest.TestCase):
    def setUp(self):
        self.family = [{"a", "b", "c"}]
        self.tracks = [line(n, i*.6) for i, n in enumerate("abc")]

    def test_threshold_and_ceiling(self):
        data = evaluate(self.tracks, self.family)
        self.assertEqual(data["grouped"], 3)
        self.assertEqual(data["over_limit"], 0)
        self.assertAlmostEqual(data["cost"], .15*3*(sqrt(18)-3), places=5)
        self.assertEqual(metrics(self.tracks)["long_count"], data["total"])
        long = [line(n, i*.6, size=4) for i,n in enumerate("abc")]
        data = evaluate(long, self.family)
        self.assertEqual(data["over_limit"], 3)
        self.assertAlmostEqual(data["cost"], 3*(sqrt(32)-5+.3), places=5)
        self.assertEqual(evaluate([line("a", 0, 2)], self.family)["total"], 0)

    def test_split_reversed(self):
        a = line("a", 0, size=1)
        b = dict(a, a=(3,3), b=(1,1))
        self.assertEqual(evaluate([a,b]+self.tracks[1:], self.family)["grouped"], 3)
        self.assertEqual(evaluate([line(n,i*.6,slope=-1) for i,n in enumerate("abc")], self.family)["grouped"], 3)

    def test_no_implicit_pair_or_cross_family(self):
        self.assertEqual(evaluate(self.tracks[:2], self.family)["isolated"], 2)
        self.assertEqual(evaluate(self.tracks, [{"a","b"},{"c"}])["grouped"], 0)
        with self.assertRaises(ValueError):
            evaluate(self.tracks, [{"a","b"},{"b","c"}])

    def test_no_false_support(self):
        for other in [line("a",1.2), line("c",1.2,layer=2), line("c",1.2,slope=-1),
                      line("c",1.2,offset=1), line("c",1.6), dict(self.tracks[-1],angle=45)]:
            self.assertEqual(evaluate(self.tracks[:2]+[other],self.family)["grouped"],0,other)
        self.assertEqual(evaluate([line(n,i*1.5) for i,n in enumerate("abc")],self.family)["grouped"],0)

    def test_no_transitive_overlap(self):
        rows = [line(n, i*.6, offset=i*.4) for i,n in enumerate("abc")]
        self.assertEqual(evaluate(rows,self.family)["isolated"],3)
