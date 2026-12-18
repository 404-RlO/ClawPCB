import unittest
from scripts.pcb_stairs import measure_steps, straighten, quality, direction


def line(a,b,layer=1,net="V",angle=0):
    return dict(a=a,b=b,angle=angle,layer=layer,net=net)


class StairsTests(unittest.TestCase):
    def setUp(self):
        self.q=[(0,0),(1,0),(1.5,.5),(3,.5)]
        self.traces=[line(a,b) for a,b in zip(self.q,self.q[1:])]

    def test_definition(self):
        self.assertEqual(measure_steps(self.traces,[])["count"],1)
        self.assertEqual(measure_steps(self.traces[::-1],[])["count"],1)
        self.assertEqual(measure_steps(self.traces,[],lambda n,l,p:p==(1,0))["count"],0)
        self.assertEqual(measure_steps(self.traces,[dict(net='V',at=(1,0))])["count"],0)
        for end in [line((1.5,.5),(1.5,2)),line((1.5,.5),(3,.5),net="W"),
                    line((1.5,.5),(3,.5),layer=2),line((1.5,.5),(3,.5),angle=45)]:
            self.assertEqual(measure_steps(self.traces[:2]+[end],[])["count"],0)
        self.assertEqual(measure_steps(self.traces+[line((1,0),(1,-1))],[])["count"],0)

    def test_split_and_long(self):
        tr=[self.traces[0],line((1,0),(1.2,.2)),line((1.2,.2),(1.5,.5)),self.traces[-1]]
        self.assertEqual(measure_steps(tr,[])["count"],1)
        tr=[self.traces[0],line((1,0),(2,1)),line((2,1),(3,1))]
        self.assertEqual(measure_steps(tr,[])["count"],0)

    def test_preserve_anchors(self):
        self.assertEqual(straighten(self.q,lambda _:False),self.q)
        new=straighten(self.q,lambda _:True)
        self.assertLess(quality(new)[0],quality(self.q)[0])
        self.assertEqual(new[0],self.q[0])
        self.assertEqual(new[-1],self.q[-1])
        protected=straighten(self.q,lambda _:True,True,True)
        self.assertEqual(direction(*protected[:2]),0)
        self.assertEqual(direction(*protected[-2:]),0)

