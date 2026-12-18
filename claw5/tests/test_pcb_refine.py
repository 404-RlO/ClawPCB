import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.pcb_refine import bends, options, prepare, quality, search, signature
from scripts.pcb_stage import stage
from scripts.pcb_review import review, render


def part(x,y):
    pad=dict(padNumber='1',x=x,y=y,layer=1,rotation=0,net='S',pad=['RECT',12,12])
    return dict(x=x,y=y,pins=[pad])


def track(a,b,uid='t'):
    return dict(id=uid,net='S',l=1,w=5,a=a,b=b)


class RefineTests(unittest.TestCase):
    def setUp(self):
        self.board=dict(footprint={'A':part(0,0),'B':part(100,20)},vias=[],
                        tracks=[track([0,0],[20,20]),track([20,20],[100,20],'u')])
        self.spec=dict(moves={'B':[100,'y']},domains={'y':[0,20]},window=[-50,-50,190,110],
                       clearance_mm=.15,body_gap_mm=.2,text_gap_mm=.1,min_segment_mil=3,
                       bodies={'A':[16,16],'B':[16,16]},label_offsets={'B':[[0,0],[0,25]]},
                       remove_lines=['t','u'],remove_vias=[],vias={},signal_nets=['S'],
                       links=[dict(net='S',layer=1,width=5,points=['A.1','B.1'])],
                       align=[dict(id='row',refs=['A','B'],axis='y')],
                       weights=dict(bends=1,length_mm=1,row=2))

    def test_align_and_avoid_label_on_body(self):
        result=search(self.board,{},self.spec)
        self.assertEqual(result['metrics']['bends'],0)
        self.assertEqual(result['selected']['labels']['B'],[100,25])
        self.assertEqual(result['source'],signature(self.board))
        self.assertEqual(result['metrics']['board_mm'],2.54)

    def test_preserve_baseline(self):
        self.assertEqual(search(self.board,{},self.spec,['B'])['status'],'KEEP_BASELINE')
        self.spec['limits']={'board_mm':2}
        self.assertEqual(search(self.board,{},self.spec)['feasible'],0)

    def test_obstacles_and_protected_nets(self):
        self.spec['keepouts']=[[45,-5,60,30]]
        self.assertIsNone(search(self.board,{},self.spec)['selected'])
        self.spec['locked_nets']=['S']
        with self.assertRaisesRegex(ValueError,'locked nets'):
            search(self.board,{},self.spec)

    def test_disconnected_plan(self):
        self.spec['links'][0]['points']=['A.1','P']
        self.spec['links'].append(dict(net='S',points=['B.1','Q']))
        with self.assertRaisesRegex(ValueError,'endpoint'):
            prepare(self.board,self.spec)

    def test_straight_splits_and_diagonal(self):
        self.assertEqual(bends([track([0,0],[5,5]),track([5,5],[9,9])]),0)
        self.assertEqual(len(options([0,0],[10,10])),1)
        self.assertEqual(len(options([0,0],[-10,7])),2)
        self.spec['symmetry']=[dict(axis='x',refs=['A','B'],center=50,id='sym')]
        self.assertEqual(quality(self.board,self.spec)['sym'],0)

    def test_stage_protection(self):
        result=search(self.board,{},self.spec)
        def line(kind,uid,**b):
            return json.dumps(dict(type=kind,id=uid),separators=(',',':'))+'||'+json.dumps(b)+'|'
        rows=['{"type":"DOCHEAD"}||{"docType":"PCB"}|',
              line('COMPONENT','c',x=100,y=20),
              line('ATTR','d',key='Designator',value='B',parentId='c',origin='LEFT_BOTTOM',angle=0,valueVisible=True)]
        for t in self.board['tracks']:
            rows.append(line('LINE',t['id'],netName='S',layerId=1,width=5,startX=t['a'][0],
                             startY=t['a'][1],endX=t['b'][0],endY=t['b'][1],locked=False))
        source='\n'.join(rows)
        self.assertEqual(stage(source,self.board,result).count('"type":"LINE"'),1)
        pour='{"type":"POURED"}||{"pourFill":[]}'
        native=source.replace('\n','\r\n')+'\r\n'+pour
        self.assertTrue(stage(native,self.board,result).endswith('\r\n'+pour))
        self.assertTrue(stage(source+'\n',self.board,result).endswith('|\n'))
        with self.assertRaisesRegex(ValueError,'POURED'):
            stage(native+'\n',self.board,result)
        with self.assertRaisesRegex(ValueError,'Locked track'):
            stage(source.replace('false','true'),self.board,result)
        with self.assertRaisesRegex(ValueError,'inventory'):
            stage('\n'.join(rows[:-1]),self.board,result)
        with self.assertRaisesRegex(ValueError,'Stale'):
            stage(source,{},result)

    def test_missing_and_changed_evidence(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            self.assertEqual(review(root)['status'],'BLOCK')
            (root/'evidence').mkdir()
            (root/'evidence/review-binding.json').write_text('{"pcb":"original"}')
            with patch('scripts.pcb_review.snapshot',return_value={'pcb':'edit'}):
                report=review(root)
            self.assertEqual(report['status'],'BLOCK')
            self.assertIn('pcb',render(report))

