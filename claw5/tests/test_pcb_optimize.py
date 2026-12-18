import math
import unittest
from shapely.geometry import box

from scripts.pcb_refine import paths, signature, prepare
from scripts.pcb_optimize import optimize, straighten
from scripts.pcb_score import net_stats, scope


def wire(uid, net, a, b, layer=1):
    return dict(id=uid,net=net,w=5,l=layer,a=a,b=b)


def land(x,y,net):
    return dict(x=x,y=y,pins=[dict(padNumber='1',net=net,pad=['RECT',16,16],
                                   x=x,y=y,layer=1,rotation=0,hole=None)])


class BoardTests(unittest.TestCase):
    def setUp(self):
        self.board=dict(footprint={'A':land(0,0,'N'),'B':land(100,20,'N')},vias=[],
                        tracks=[wire('t','N',[0,0],[20,20]),wire('u','N',[20,20],[100,20])])
        zone=dict(moves={'B':[100,'y']},domains={'y':[0,20]},window=[-50,-50,190,110],
                  clearance_mm=.15,body_gap_mm=.2,text_gap_mm=.1,min_segment_mil=3,
                  bodies={'A':[16,16],'B':[16,16]},label_offsets={'B':[[0,25]]},
                  remove_lines=['t','u'],remove_vias=[],vias={},signal_nets=['N'],
                  links=[dict(net='N',layer=1,width=5,points=['A.1','B.1'])],
                  align=[],weights=dict(bends=1,length_mm=1))
        self.spec=dict(zone,labels={},zones={'first':zone},locked_nets=[],whole_board=True)

    def test_merge_replay_and_limits(self):
        source=signature(self.board)
        result=optimize(self.board,{},self.spec)
        self.assertEqual(result['status'],'NEEDS_EDA_CHECK')
        self.assertEqual(result['selected']['moves'],{'B':[100,0]})
        self.assertEqual(result['metrics']['board_bends'],0)
        self.assertEqual(signature(self.board),source)
        self.spec['limits']={'board_mm':1}
        self.assertIsNone(optimize(self.board,{},self.spec)['selected'])

    def test_lock_and_conflict(self):
        self.assertIsNone(optimize(self.board,{},self.spec,['B'])['selected'])
        self.spec['zones']['second']=self.spec['zones']['first']
        with self.assertRaisesRegex(ValueError,'Overlapping'):
            optimize(self.board,{},self.spec)

    def test_critical_net_and_unknown_junction(self):
        self.spec['locked_nets']=['N']
        with self.assertRaisesRegex(ValueError,'locked nets'):
            optimize(self.board,{},self.spec)
        z=self.spec['zones']['first']
        z['junctions']={'J':dict(net='N',xy=[2,3],layer=1)}
        with self.assertRaisesRegex(ValueError,'Orphan'):
            prepare(self.board,z)

    def test_slide_preserves_distance_and_angles(self):
        for end in [(100,40),(40,-100),(-100,-40),(-40,100)]:
            variants=list(paths((0,0),end,5))
            self.assertGreater(len(variants),2)
            for p in variants:
                self.assertAlmostEqual(sum(math.dist(a,b) for a,b in zip(p,p[1:])),60+40*math.sqrt(2))
                for a,b in zip(p,p[1:]):
                    dx,dy=abs(a[0]-b[0]),abs(a[1]-b[1])
                    self.assertTrue(dx==0 or dy==0 or dx==dy)

    def test_project_only_inside_land(self):
        self.board['tracks']=[wire('t','N',[0,0],[50,.5])]
        self.spec.update(square_ends=['t'],snap_mil=1)
        plan=dict(removeLines=[],lines=[])
        straighten(self.board,plan,self.spec)
        self.assertEqual(plan['lines'][0]['a'],[0,.5])
        self.board['tracks']=[wire('t','N',[20,0],[50,.5])]
        with self.assertRaisesRegex(ValueError,'detach'):
            straighten(self.board,plan,self.spec)

    def test_real_plane_gap_and_orientation(self):
        board={'tracks':[wire('a','N',[0,0],[100,0],2),wire('b','T',[0,0],[1,.1])]}
        data=net_stats(board,{1:box(-1,-1,3,1),2:box(-1,-1,1.27,1)},6)
        self.assertEqual(data['N']['adjacent_pct'],50)
        self.assertEqual(data['N']['bottom_mm'],2.54)
        self.assertEqual(data['T']['sloped'],1)
        self.assertEqual(data['T']['short'],1)

    def test_protected_layer_change_blocks_score(self):
        scope(self.board,self.board,['N'],{})
        changed=dict(self.board,tracks=[dict(t,l=2) for t in self.board['tracks']])
        with self.assertRaisesRegex(ValueError,'Protected'):
            scope(self.board,changed,['N'],{})

