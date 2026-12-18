"""Local geometric invariants, independent of the B10 board data."""
import unittest
from pathlib import Path
import sys
from itertools import pairwise
import numpy as np
import shapely as sh

sys.path[:0]=[str(Path(__file__).resolve().parents[1]/name)
              for name in ('scripts','benchmark/evaluator/b10_ground')]
from pcb_branch import chains,parallel,simplify,quality,options,optimize
from pcb_supply import routes
from allocate import exchange


class BranchTests(unittest.TestCase):
    def test_anchor(self):
        parts=[('a',(0,0),(1,0)),('b',(1,0),(2,1)),('c',(2,1),(3,1)),('d',(2,1),(3,2))]
        self.assertEqual([items[0] for items in chains(parts,lambda _:False)],[['a','b']])

    def test_turn_guard(self):
        self.assertIsNone(simplify([(0,0),(0,1),(1,1)]))
        self.assertIsNone(simplify([(0,0),(1,2)]))
        self.assertEqual(simplify([(0,0),(1,1),(2,2)]),[(0,0),(2,2)])

    def test_parallel(self):
        same=[('N',(3,.4),(1,.4)),('B',(0,2),(4,2))]
        self.assertEqual(dict(parallel([(0,0),(2,0)],same)),{'N':1.})

    def test_obstacle(self):
        old=[(0,0),(1,0),(2,1),(3,1)]
        tracks=[(str(i),'a',1,a,b,.2) for i,(a,b) in enumerate(pairwise(old))]
        self.assertEqual(optimize(tracks,[],set()),[])
        self.assertTrue(optimize(tracks,[],{'a'}))
        block=[('b',1,'pad',sh.Point(p).buffer(.18)) for p in ((1,1),(2,0))]
        self.assertEqual(optimize(tracks,block,{'a'}),[])

    def test_offset_around_plated_land(self):
        a,b=(1,15),(1,1)
        paths=[simplify(p) for p in routes(a,b)]
        self.assertTrue(any(p and quality(p)[1]==2 and sh.LineString(p).distance(sh.Point(1,8))>1 for p in paths))

    def test_budget(self):
        pts=np.array([[2.,2.],[4.,4.],[6.,6.],[10.,10.]])
        costs=np.array([[4.,6.,2.,5.],[3.,2.,6.,1.]])
        indices,before,after=exchange(pts,costs,2,1.)
        self.assertEqual(len(set(indices)),2)
        self.assertTrue(np.all(after<=before))
        self.assertTrue(np.any(after<before))
        with self.assertRaises(ValueError):
            exchange(pts,costs,0,1.)
