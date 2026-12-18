import math
import unittest
from scripts.pcb_direction import direction_cost, metrics
from scripts.pcb_route_smooth import simplify


def segment(a,b,layer=1,net="n",angle=0):
    return dict(a=a,b=b,layer=layer,net=net,angle=angle)


class DirectionTests(unittest.TestCase):
    def test_thresholds_and_axis(self):
        for steps in (1,7,8,21,22):
            q = [(0,0),(steps/10,steps/10)]
            self.assertEqual(direction_cost(q,1,'A'),0)
            self.assertEqual(direction_cost(q,1,'B'),7*steps)
            self.assertEqual(direction_cost(q,1,'C'),7*steps+10*max(0,steps-7)+8*max(0,steps-21))
        for layer in (1,2):
            self.assertEqual(direction_cost([(0,0),(1,0)],layer,'B'),10*(layer-1))
            self.assertEqual(direction_cost([(0,0),(0,1)],layer,'C'),10*(2-layer))

    def test_merge_split_direction_only(self):
        tracks = [segment((0,0),(1,1)),segment((3,3),(1,1)),segment((3,3),(4,4),2),
                  segment((3,3),(4,4),1,'other'),segment((3,3),(4,2)),segment((4,4),(5,5))]
        d = metrics(tracks)
        self.assertEqual(d['long_count'],1)
        self.assertAlmostEqual(d['longest_mm'],3*math.sqrt(2),4)
        self.assertEqual(d['bottom']['long_count'],0)
        self.assertEqual(d['hv_pct'],0)

    def test_arc_in_denominator(self):
        d = metrics([segment((0,0),(1,0)),segment((1,0),(2,1),angle=90)])
        self.assertAlmostEqual(d['hv_pct'],100/(1+math.pi/2),3)
        self.assertEqual(d['longest_mm'],0)

    def test_clearance_and_bounded_length(self):
        q = [(0,0),(22,0),(24,2)]
        length = lambda p: sum(math.dist(a,b) for a,b in zip(p,p[1:]))
        for policy in 'ABCD':
            self.assertEqual(simplify(q,lambda _:False,policy=policy),q)
            out = simplify(q,lambda _:True,policy=policy)
            self.assertLessEqual(length(out),length(q)+(.800001 if policy=='D' else .000001))
            self.assertLessEqual(direction_cost(out,1,policy),direction_cost(q,1,policy))
        self.assertGreater(length(simplify(q,lambda _:True,policy='D')),length(q))
        short = [(0,0),(1,0),(3,2)]
        self.assertLessEqual(length(simplify(short,lambda _:True,policy='D')),1.05*length(short))

