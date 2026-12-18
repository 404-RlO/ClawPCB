import unittest

import shapely as sh
from scripts.pcb_sweep import (
    center, chains, cost, ease, face_entries, line, nudge, optimize,
    reverse, span, supported, windows
)


def edge(key,a,b,sweep=0,layer=3,net='rail'):
    return key,net,layer,a,b,.2,sweep


def dogleg(layer=3,net='rail',move=lambda x,y:(x,y)):
    pts=[move(0,0),move(1,0),move(1.5,.5),move(2.5,.5)]
    return [edge(str(i),p,q,layer=layer,net=net) for i,(p,q) in enumerate(zip(pts,pts[1:]))]


class SweepTests(unittest.TestCase):
    def test_rotation_layer_and_rename(self):
        for fn in (lambda x,y:(x,y),lambda x,y:(-y+6,x-7),lambda x,y:(-x,9+y)):
            t=dogleg(7,'alt',fn)
            self.assertAlmostEqual(cost(t)[0],2)
            self.assertEqual(cost(reverse(t)),cost(t))
            self.assertEqual(span(t),0)
            self.assertEqual(len(list(chains(t,[]))),1)
            self.assertAlmostEqual(center(t).length,cost(t)[1])

    def test_fractional_curvature_counts_both_arcs(self):
        t=[edge('a',(0,0),(1,0)),edge('b',(1,0),(1.5,.5),90),
           edge('c',(1.5,.5),(2,1),-90),edge('d',(2,1),(4,1))]
        self.assertAlmostEqual(cost(t)[0],4)
        alternatives=list(ease(t))
        self.assertTrue(alternatives)
        for v in alternatives:
            self.assertEqual(v[0][3],t[0][3])
            self.assertEqual(v[-1][4],t[-1][4])
            self.assertLess(cost(v)[0],cost(t)[0])

    def test_guard_layer_transition_does_not_create_false_line(self):
        guard=windows([dict(pins={'p':dict(path=[[0,1,1],[0,2,1],[1,2,1],[0,3,1]])})])
        self.assertEqual(len(guard[1].geometries),2)
        self.assertEqual(len(guard[2].geometries),1)
        self.assertFalse(len(guard[1].query(sh.Point(2.5,1),predicate='intersects')))

    def test_drop_only_on_control_pour(self):
        t=dogleg()
        g=sh.box(-1,-1,4,2)
        self.assertTrue(supported(t,[],{3:g},{3:sh.STRtree([])},'rail'))
        self.assertFalse(supported(t,[],{3:sh.Polygon()},{3:sh.STRtree([])},'rail'))
        self.assertFalse(supported(t,[],{3:g},{3:sh.STRtree([])},'unrelated'))
        self.assertFalse(optimize(t,[],{'rail'},{3:g},{3:sh.STRtree([])},'rail')[0])

    def test_keep_unsupported_bridge(self):
        t=dogleg()
        g=sh.box(-1,-1,4,2).difference(sh.box(.98,-1,1.52,2))
        self.assertFalse(supported(t,[],{3:g},{3:sh.STRtree([center(t)])},'rail'))

    def test_face_entry_tangent_and_veto(self):
        t=[edge('a',(0,3),(0,0)),edge('b',(0,0),(.267949,-1),30)]
        pad=sh.box(.16,-2,.96,0)
        objects=[('rail',3,'pad',pad)]
        def plan(guard=None,fixed=()):
            return face_entries(t,objects,fixed,guard or {},'ref',{'names':{}})
        change,=plan().values()
        arc=change['route'][0]
        self.assertAlmostEqual(arc[3][0],pad.centroid.x)
        self.assertAlmostEqual(cost(change['route'])[0],30/45)
        self.assertTrue(line(arc).is_simple)
        self.assertFalse(plan({3:sh.STRtree([sh.Point(0,1)])}))
        self.assertFalse(plan(fixed=['rail']))

    def test_nudge_requires_unlocked_exit_and_preserves_other_pin(self):
        holes=[('k','earth',1,1,.25)]
        path=[[0,2,1],[0,1.5,1],[0,1,1]]
        m=dict(p90=.9,step=.05,pins={'a':dict(path=path,mm=1,via=[[1,1]])})
        def plan(allowed):
            return nudge(holes,[],[],'earth',[m],allowed,pitch=.05)
        self.assertFalse(plan([]))
        self.assertGreater(plan(['k'])['k'][0],1)
        m['pins']['b']=dict(path=[[0,0,1],[0,.5,1],[0,1,1]],mm=1,via=[[1,1]])
        self.assertFalse(plan(['k']))

    def test_keep_lane_when_single_trace_would_destroy_parallel_run(self):
        t=dogleg()
        endpoints=[('rail',3,'pad',sh.Point(x,y).buffer(.7)) for x,y in ((0,0),(2.5,.5))]
        self.assertTrue(optimize(t,endpoints,{}, {},{},'ref')[0])
        neighbor=[edge('u',(0,.85),(1,.85),net='next'),
                  edge('v',(1.5,1.35),(2.5,1.35),net='next')]
        bundle=dict(names={'1':'rail','2':'next'},spacing=6,
                    bundles=[dict(axis=0,start=0,end=25,lanes=[{'id':1},{'id':2}])])
        self.assertFalse(optimize(t+neighbor,endpoints,{}, {},{},'ref',bundle)[0])

    def test_return_guard_forbids_new_copper(self):
        t=dogleg()
        endpoints=[('rail',3,'pad',sh.Point(x,y).buffer(.7)) for x,y in ((0,0),(2.5,.5))]
        keep={3:sh.STRtree([sh.box(-1,-1,4,2)])}
        changes,_=optimize(t,endpoints,{}, {},keep,'ref')
        for record in changes.values():
            self.assertTrue(center(t).buffer(.1001).covers(center(record['route']).buffer(.1)))

