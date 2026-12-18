import unittest
from scripts.pcb_floorplan import search, closed_frame, crossing_pairs


def part(name,x):
    return dict(parts={name:[x,12,0]},pins={name:[x,12]},boxes=[[x-4,8,x+4,16]])


class FloorplanTests(unittest.TestCase):
    def test_crossing_cost_is_opt_in_and_charged_once(self):
        left = dict(parts={'U':[10,20,0]}, pins={'a':[10,10],'b':[10,30]},
                    boxes=[[5,5,15,35]])
        crossed = dict(parts={'J':[50,20,180]}, pins={'c':[50,30],'d':[50,10]},
                       boxes=[[45,5,55,35]])
        straight = dict(parts={'J':[50,20,0]}, pins={'c':[50,10],'d':[50,30]},
                        boxes=crossed['boxes'], penalty=50)
        spec = dict(domains=[[left],[crossed,straight],[part('z',75)]],
                    links=[('a','c',1),('b','d',1)],bounds=[0,0,90,40])
        old = search(**spec)['candidates']
        self.assertEqual(old[0]['crossing_pairs'], [[0,1]])
        new = search(**spec,crossing_penalty=25)['candidates']
        self.assertEqual(new[0]['indices'], [0,1,0])
        self.assertEqual((new[0]['crossing_count'],new[0]['span_mil'],new[0]['longest_span_mil']), (0,80,40))
        self.assertAlmostEqual(new[1]['cost']-old[0]['cost'],25)
        with self.assertRaises(ValueError):
            search(**spec,crossing_penalty=-1)

    def test_shared_endpoint_and_collinear_overlap_are_not_crossings(self):
        pins = dict(a=[0,0], b=[4,0], c=[2,0], d=[6,0], e=[2,3])
        self.assertEqual(crossing_pairs(pins,[('a','b',1),('c','d',1),('c','e',1)]),[])

    def test_reject_bad_alternatives_before_pruning(self):
        for change in (dict(pins={}),dict(parts={'c':[40,12,0]}),
                       dict(parts={'a':[40,12,float('nan')]}),dict(pins={'a':[2,12]})):
            other = dict(part('a',40),penalty=100,**change)
            with self.assertRaises(ValueError):
                search([[part('a',10),other],[part('b',70)]],[('a','b',1)],
                       [0,0,80,30],width=1)

    def test_competing_origins_resolve_after_next_stage(self):
        s=search([[part('a',10),part('a',40)],[part('b',15),part('b',52)]],
                 [('a','b',1)],[0,0,80,30],width=8,spacing=2)
        self.assertEqual(s['stages'][1]['legal'],3)
        self.assertEqual(s['candidates'][0]['indices'],[1,1])

    def test_collision_and_bounds(self):
        with self.assertRaises(ValueError):
            search([[part('a',2),part('a',12)]],[],[0,0,80,30],[[10,10,20,20]])

    def test_missing_and_repeated_terminal(self):
        with self.assertRaises(ValueError):
            search([[part('a',10)]],[('a','b',1)],[0,0,80,30])
        with self.assertRaises(ValueError):
            search([[part('a',10)],[part('a',44)]],[],[0,0,80,30])


    def test_invalid_input_and_determinism(self):
        domain=[[part('a',10),part('a',15)]]
        with self.assertRaises(ValueError):
            search(domain,[],[0,0,80,30],spacing=float('nan'))
        self.assertEqual(search(domain,[],[0,0,80,30],width=1)['candidates'][0]['indices'],[0])

    def test_reject_partial_rectangle(self):
        edges=closed_frame((0,0),[(8,5),(6,5)],lambda a,b:a[0]==8)
        self.assertEqual(len(edges),4)
        self.assertEqual(edges[0][0],edges[-1][1])
        self.assertTrue(all(abs(a[0])==6 for a,_ in edges))
        with self.assertRaisesRegex(ValueError,'complete frame'):
            closed_frame((0,0),[(8,5)],lambda a,b:a[0]==8)
