"""Deterministic channel assignment and conservative ground budgeting."""
import itertools
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import numpy as np

from scripts.pcb_channels import plan,patterns
from scripts.pcb_ground_plan import budget_floor
from benchmark.evaluator.fresh_route.channels import build,inject
from benchmark.evaluator.fresh_route import pipeline


class ChannelTests(unittest.TestCase):
    def test_cost_avoids_blocked_turn(self):
        cap=[[3]*5 for _ in range(5)]
        cap[0][2]=0
        result=plan({'x':[(0,0),(4,4)]},cap)
        path,=result['paths']['x']
        self.assertEqual((path[0],path[-1]),((0,0),(4,4)))
        self.assertNotIn((2,0),path)
        self.assertEqual(len(path),9)
        self.assertTrue(all(abs(x-u)+abs(y-v)==1 for (x,y),(u,v) in zip(path,path[1:])))

    def test_multiport_renaming_and_shared_capacity(self):
        cap=[[1]*5 for _ in range(5)]
        groups={'left':[(0,0),(4,4)],'right':[(0,0),(4,4)],'third':[(0,0),(0,0),(4,0),(2,2)]}
        r=plan(groups,cap)
        self.assertEqual(r['branches'],4)
        self.assertNotEqual(r['paths']['left'],r['paths']['right'])
        other=plan({i:list(reversed(v)) for i,v in enumerate(groups.values())},cap)
        self.assertEqual(list(r['paths'].values()),list(other['paths'].values()))
        self.assertEqual(list(patterns((1,2),(1,0))),[((1,2),(1,1),(1,0))])

    def test_invalid_inputs_fail(self):
        for cap in [[],[[1],[1,1]],[[np.nan]], [[-1]]]:
            with self.assertRaises(ValueError):plan({},cap)
        with self.assertRaises(ValueError):plan({'a':[(-1,0)]},[[2]])
        with self.assertRaises(ValueError):inject('unknown router',dict(shape=[2,3,4],pitch=2))

    def test_field_excludes_inactive_wide_and_reference(self):
        grid=[f'P {i} {n} {x} {y} 0.5 0.5 0 {flag} part'
              for i,n,flag in [(1,'signal',1),(2,'ref',1),(3,'wide',1),(4,'pair',0)]
              for x,y in [(1,1),(9,9)]]
        r,field=build(grid,'ref',dict(signal=8,wide=32),pitch=20,shape=(101,101))
        self.assertEqual(set(r['paths']),{1})
        self.assertEqual(field[1,0,0],0)
        self.assertGreater(field[1].max(),0)
        self.assertEqual(field.dtype,np.uint8)
        self.assertEqual(field.nbytes,np.prod(r['shape']))

    def test_guidance_requires_both_inputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            profile=json.loads(pipeline.PROFILE.read_text(encoding='utf8'))
            files={}
            for name in ('grid.txt','pads-only.txt','route.c','local.c','computed-pairs.json'):
                (root/name).touch()
                files[name]=pipeline.digest(root/name)
            manifest=dict(blank=profile['blank'],files=files,unrouted=True,preexisting_routes=0,
                          guidance=True,channels=True)
            (root/'input.json').write_text(json.dumps(manifest),encoding='utf8')
            with self.assertRaisesRegex(ValueError,'missing channel guidance'):
                pipeline.evaluate(root,pipeline.PROFILE)

    def test_infeasible_budgets_never_skip_a_valid_cover(self):
        rng=np.random.default_rng(721)
        for n in (3,11,21):
            for _ in range(8):
                fixed=rng.integers(1,10,n)
                limits=rng.integers(4,9,n)
                costs=rng.integers(1,9,(n,6))
                lower=budget_floor(fixed,costs,limits,3,7)
                for count in range(min(7,lower)):
                    for indices in itertools.combinations(range(6),count):
                        best=np.minimum(fixed,costs[:,indices].min(axis=1)) if count else fixed
                        self.assertTrue((best>np.minimum(limits,7)).any() or (best>3).sum()>(n-1)//10)
        self.assertEqual(budget_floor(np.full(3,10),np.where(np.eye(3),1,9),np.full(3,5),2,5),3)


class NativeWorkflowTests(unittest.TestCase):
    def test_ready_retry_is_before_board_operations_only(self):
        from benchmark.evaluator.b10_ground import experiment as exp
        src="""const tab=await eda.dmt_EditorControl.openDocument(pcb.uuid);
const ready=await eda.dmt_EditorControl.waitForDocumentReady(tab || pcb.uuid, 60000);
if (!ready || ready.ok===false) throw Error("board not ready");
await eda.pcb_Document.save();
return await eda.pcb_Document.getRatlines();"""
        new=exp.native_script(src)
        self.assertLess(new.index('clawDocumentPending'),new.index('save()'))
        self.assertIn('getRatlines({limit:1000})',new)
        with self.assertRaises(ValueError):
            exp.native_script(src.replace('const ready','await change(); const ready'))
        pending={'clawDocumentPending':True}
        with patch.object(exp.time,'sleep'),patch.object(exp,'cli',side_effect=[pending,{'saved':True}]) as call:
            self.assertEqual(exp.invoke_ready('id','script'),{'saved':True})
            self.assertEqual(call.call_count,2)
        with patch.object(exp.time,'sleep'),patch.object(exp,'cli',side_effect=RuntimeError('unknown')) as call:
            with self.assertRaisesRegex(RuntimeError,'unknown'):exp.invoke_ready('id','script')
            self.assertEqual(call.call_count,1)
        with patch.object(exp.time,'sleep'),patch.object(exp,'cli',return_value=pending) as call:
            with self.assertRaisesRegex(RuntimeError,'did not become ready'):exp.invoke_ready('id','script')
            self.assertEqual(call.call_count,5)

    def test_recovery_copies_only_raw_input_and_checks_every_seed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            src=root/'fail'
            dst=root/'retry'
            (src/'K3L/pcb').mkdir(parents=True)
            profile=root/'profile.json'
            profile.write_text(json.dumps(dict(blank='known',rules='rules')),encoding='utf8')
            def put(path,value):
                (src/path).write_text(json.dumps(value),encoding='utf8')
            put('grid.txt',{})
            put('K3L/pcb/PCB.epcb2',{})
            put('K3L/test.eprj3',{})
            put('reopen.json',dict(invalid=True))
            put('K3L-quality.json',dict(board_sha256=pipeline.digest(src/'K3L/pcb/PCB.epcb2'),rules_sha256='rules'))
            put('input.json',dict(files={'grid.txt':pipeline.digest(src/'grid.txt')},blank='known',preexisting_routes=0))
            put('stop.json',dict(state='BLOCKED',profile_sha256='stamp',
                runs=[dict(batch='fail',seeds=[3],error='validate returned 1')]))
            with patch.object(pipeline,'PROFILE',profile):
                pipeline.restore_trials(src,dst,[3],'stamp')
                self.assertTrue((dst/'K3L/pcb/PCB.epcb2').exists())
                self.assertFalse((dst/'reopen.json').exists())
                (src/'strict').mkdir()
                put('strict/save.json',dict(invalid=True))
                put('stop.json',dict(state='BLOCKED',profile_sha256='stamp',
                    runs=[dict(batch='fail',seeds=[3],error='transfer returned 1')]))
                pipeline.restore_trials(src,root/'recheck',[3],'stamp')
                self.assertFalse((root/'recheck/strict').exists())
                self.assertEqual(pipeline.read(root/'recheck/input.json')['replayed_from']['stop'],
                                 pipeline.digest(src/'stop.json'))
                for seeds,stamp in [([2],'stamp'),([3],'other')]:
                    with self.assertRaises(ValueError):
                        pipeline.restore_trials(src,root/'bad',seeds,stamp)
                put('K3L/pcb/PCB.epcb2',{'changed':True})
                with self.assertRaisesRegex(ValueError,'changed trial'):
                    pipeline.restore_trials(src,root/'bad',[3],'stamp')
