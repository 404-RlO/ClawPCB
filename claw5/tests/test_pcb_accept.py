"""Independent stopping policy checks. No CAD installation or historic PCB required."""
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock,patch
from benchmark.evaluator.fresh_route import pipeline,guide
from scripts import pcb_accept
from scripts.pcb_accept import checklist,summary,GOALS,GUARD,metrics,digest,verify_placement

ROOT=Path(__file__).resolve().parents[1]


class PlacementEvidenceTests(unittest.TestCase):
    """Tiny synthetic B10-format records, without a local archive or a CAD process."""
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root=Path(folder.name)/'route'
        self.src=self.root.parent/'layout'
        self.blank=self.root/'Blank/pcb/PCB.epcb2'
        self.board=self.root/'trial.epcb2'
        self.masks=self.root/'D-template-cam'
        self.masks.mkdir(parents=True)
        for ext in ('GTO','GTS'):
            (self.masks/('test.'+ext)).write_text(ext)
        self.parts={f'R{i}':[i*.0254,0,0] for i in range(125)}
        self.locks=sorted(list(self.parts)[:10])
        self.pinned=self.root.parent/'case.epcb2'
        self.write_board(self.pinned,shift=50)
        source=patch.multiple(pcb_accept,B10_SOURCE=self.pinned,B10_SOURCE_SHA=digest(self.pinned))
        source.start()
        self.addCleanup(source.stop)
        self.write_board(self.board,copper=True)
        self.prepare()

    def write_board(self,path,*,shift=0,copper=False,rule=8,unlock=False,pin='N0'):
        rows=[]
        def add(kind,uid,**fields):
            rows.append(json.dumps(dict(type=kind,id=uid))+'||'+json.dumps(fields))
        add('DOCHEAD','head',uuid='A',docType='PCB')
        add('CANVAS','canvas',originX=0,originY=0)
        add('RULE','width',width=rule)
        for i,ref in enumerate(self.parts):
            locked=ref in self.locks and not unlock
            add('COMPONENT',ref,x=i+(0 if locked else shift),y=0,angle=0,layerId=1,locked=locked)
            add('ATTR',ref,parentId=ref,key='Designator',value=ref)
            add('PAD_NET',json.dumps(['',ref,'1','']),padNet=pin if not i else f'N{i%108}')
        if copper:
            add('LINE','trace',netName='N0')
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_text('|\n'.join(rows),encoding='utf8')

    def prepare(self,**options):
        for folder in (self.src/'project',self.root/'Blank'):
            self.write_board(folder/'pcb/PCB.epcb2',**options)
            project=folder/'board.eprj3'
            project.write_text('{}')
        sha=digest(self.blank)
        receipt=dict(sha256=sha,count=125,drc=1,state='failed',ratlines=1,by_type={'No Connection':1})
        native=dict(save=receipt,reopen=receipt)
        report=dict(format='claw5.placement/v1',units='mm',status='UNROUTED',source=digest(self.pinned),
                    board=sha,native=native,candidates=[dict(parts=self.parts)],selected=0,locks=self.locks)
        path=self.src/'placement.json'
        path.write_text(json.dumps(report))
        components={r:dict(props=dict(Designator=r),pinInfoMap={'1':dict(net=f'N{i%108}')})
                    for i,r in enumerate(self.parts)}
        raw=dict(count=125,ratlines=dict(total=1,hasMore=False,items=[{}]),
                 drc=dict(state='failed',totalCount=1,failedItems=0,violations=[dict(errorType='No Connection')]),
                 netlist=json.dumps(dict(components=components)))
        for phase in native:
            (self.src/(phase+'.json')).write_text(json.dumps(raw))
        binding=dict(batch=self.src.name,report=digest(path),project=digest(project),
                     cam={p.name:digest(p) for p in self.masks.iterdir()})
        self.manifest=dict(unrouted=True,preexisting_routes=0,blank=sha,placement=binding)

    def test_source_and_routed_placement_are_bound(self):
        self.assertEqual(verify_placement(self.root,self.manifest,self.board),self.blank)
        for change in [dict(shift=1),dict(unlock=True),dict(rule=9),dict(pin='changed')]:
            with self.subTest(change=change):
                self.write_board(self.board,copper=True,**change)
                with self.assertRaisesRegex(ValueError,'routed placement drift'):
                    verify_placement(self.root,self.manifest,self.board)

    def test_rehashed_input_cannot_override_original_constraints(self):
        for change in [dict(copper=True),dict(rule=9),dict(unlock=True),dict(shift=1),dict(pin='changed')]:
            with self.subTest(change=change):
                self.prepare(**change)
                with self.assertRaises(ValueError):
                    verify_placement(self.root,self.manifest)

    def test_stale_placement_evidence_is_rejected(self):
        for path in (self.src/'placement.json',self.src/'project/board.eprj3',self.blank,
                     self.masks/'test.GTO',self.masks/'test.GTS',self.src/'project/pcb/PCB.epcb2'):
            with self.subTest(name=path.name):
                before=path.read_bytes()
                path.write_bytes(before+b' ')
                with self.assertRaises(ValueError):
                    verify_placement(self.root,self.manifest)
                path.write_bytes(before)
        path=self.src/'reopen.json'
        record=json.loads(path.read_bytes())
        record['ratlines']['hasMore']=True
        path.write_text(json.dumps(record))
        with self.assertRaisesRegex(ValueError,'native placement receipt'):
            verify_placement(self.root,self.manifest)

    def test_new_layout_cannot_replace_profile_or_escape_batch(self):
        (self.root/'input.json').write_text(json.dumps(self.manifest))
        changed=self.root/'profile.json'
        profile=json.loads(pipeline.PROFILE.read_bytes())
        profile['guard']['vias']+=1
        changed.write_text(json.dumps(profile))
        with self.assertRaisesRegex(ValueError,'frozen B10 profile'):
            pcb_accept.evaluate(self.root,changed)
        self.manifest['placement']['batch']='../layout'
        with self.assertRaisesRegex(ValueError,'placement source'):
            verify_placement(self.root,self.manifest)
        del self.manifest['placement']
        (self.root/'input.json').write_text(json.dumps(self.manifest))
        with self.assertRaisesRegex(ValueError,'wrong blank'):
            pcb_accept.evaluate(self.root,pipeline.PROFILE)

    def test_mask_export_and_router_coordinates_are_rechecked(self):
        placement=pcb_accept._layout(self.blank,blank=True)
        report=self.src/'placement.json'
        electrical=dict(board=digest(self.blank),profile='rules',zones=[])
        report.write_text(json.dumps(dict(json.loads(report.read_bytes()),electrical=electrical)))
        self.manifest['placement']['report']=digest(report)
        self.manifest['electrical']=electrical['profile']
        self.manifest['files']=dict.fromkeys(('placement-cam.json','poses.json','pos9.json',
                                               'electrical-plan.json','rules.electrical.json',
                                               'grid-origin.json','pads-only.txt','grid.txt','computed-pairs.json'))
        rules=json.loads((pipeline.PROFILE.parent/'LQ14F-B10-routing.json').read_bytes())
        nets=sorted({n for group in rules['match_groups'] for n in group['nets']})
        self.manifest.update(shift_mm=0,pads=len(nets))
        origin=dict(shift_mm=0,phases=[dict(shift_mm=0,blocked=[])])
        (self.root/'grid-origin.json').write_text(json.dumps(origin))
        pairs={name:[[1,i],[2,i]] for i,name in enumerate(nets,1)}
        (self.root/'computed-pairs.json').write_text(json.dumps(pairs))
        pads=''.join(f'P {i} {name} 1 {i} 1 1 0 0 ref\n' for i,name in enumerate(nets,1))
        lines=''.join(f'L {i} 1 {i} 2 {i}\n' for i in range(1,len(nets)+1))
        (self.root/'pads-only.txt').write_text(pads)
        (self.root/'grid.txt').write_text(pads+lines)
        (self.root/'electrical-plan.json').write_text(json.dumps(electrical))
        (self.root/'poses.json').write_text(json.dumps({k:p[:4] for k,p in placement[1].items()}))
        positions=self.root/'pos9.json'
        positions.write_text(json.dumps(self.parts))
        export=Mock()
        export.verify_cam.return_value=dict(blank=digest(self.blank),project=self.manifest['placement']['project'])
        with patch.dict(sys.modules,{'placement_cam':export}):
            pcb_accept._placement_inputs(self.root,self.manifest,placement)
            export.verify_cam.assert_called_once_with(self.root)
            self.manifest['shift_mm']=.02
            with self.assertRaisesRegex(ValueError,'grid origin mismatch'):
                pcb_accept._placement_inputs(self.root,self.manifest,placement)
            self.manifest['shift_mm']=0
            positions.write_text('{}')
            with self.assertRaisesRegex(ValueError,'router placement mismatch'):
                pcb_accept._placement_inputs(self.root,self.manifest,placement)
            export.verify_cam.return_value['blank']='wrong'
            with self.assertRaisesRegex(ValueError,'wrong CAM source'):
                pcb_accept._placement_inputs(self.root,self.manifest,placement)


class AcceptanceTests(unittest.TestCase):
    def setUp(self):
        self.profile=json.loads(pipeline.PROFILE.read_text(encoding='utf8'))
        self.exact={**self.profile['guard'],**self.profile['goals']}

    def test_each_threshold_is_independent(self):
        self.assertTrue(all(a['passed'] for a in checklist(self.exact,self.profile)))
        for name in GOALS|GUARD:
            values=dict(self.exact)
            values[name]+= -.01 if name.endswith('hv_pct') else .01
            self.assertEqual([a['metric'] for a in checklist(values,self.profile) if not a['passed']],[name])

    def test_invalid_measurements(self):
        for value in (math.nan,math.inf,-1,False):
            with self.assertRaises(ValueError):
                checklist(dict(self.exact,bends=value),self.profile)
        self.profile['guard'].pop('bottom.longest_mm')
        with self.assertRaises(ValueError):
            checklist(self.exact,self.profile)

    def test_recompute_p90_and_worst(self):
        self.profile['pins']=2
        p=dict(step=.05,erosion=.04,pins={'X':{'mm':1},'Y':{'mm':11}},p90=10,worst=11)
        self.assertEqual(summary(p,self.profile,'normal')['p90_mm'],10)
        with self.assertRaises(ValueError):
            summary(dict(p,worst=2),self.profile,'normal')
        with self.assertRaises(ValueError):
            summary(p,self.profile,'fine')

    def test_plan_has_no_repeated_seeds(self):
        plan=pipeline.schedule('trial',[11,14],3)
        self.assertEqual(len({s for _,seeds in plan for s in seeds}),6)
        for args in (('../oops',[1],2),('bad',[1,1],1),('bad',[5],0),('bad',[2**31-1],2)):
            with self.assertRaises(ValueError):pipeline.schedule(*args)

    def test_continue_stops_on_success_before_budget(self):
        runner=Mock(side_effect=[
            dict(state='CONTINUE',failed=['vias'],ink='PASS'),
            dict(state='TARGET_MET',failed=[],ink='BLOCK')])
        r=pipeline.run_search(pipeline.schedule('try',[5,8],4),runner)
        self.assertEqual((runner.call_count,r['state']),(2,'TARGET_MET'))
        self.assertEqual(r['runs'][-1]['seeds'],[9,12])
        self.assertFalse(r['production_approved'])

    def test_budget_never_means_success(self):
        runner=Mock(return_value=dict(state='CONTINUE',failed=['stairs'],ink='PASS'))
        r=pipeline.run_search(pipeline.schedule('try',[1],2),runner)
        self.assertEqual((runner.call_count,r['state']),(2,'PAUSED_BUDGET'))
        self.assertFalse(r['production_approved'])

    def test_first_success_ends_routing_only(self):
        runner=Mock(return_value=dict(state='TARGET_MET',failed=[],ink='BLOCK'))
        r=pipeline.run_search(pipeline.schedule('try',[1],3),runner)
        self.assertEqual((runner.call_count,r['state']),(1,'TARGET_MET'))
        self.assertFalse(r['production_approved'])

    def test_failed_native_check_stops(self):
        runner=Mock(side_effect=ValueError('missing reopen data'))
        r=pipeline.run_search(pipeline.schedule('try',[1],3),runner)
        self.assertEqual((runner.call_count,r['state']),(1,'BLOCKED'))

    def test_no_evidence_cli(self):
        with tempfile.TemporaryDirectory() as folder:
            p=subprocess.run([sys.executable,'-B',ROOT/'scripts/pcb_accept.py',folder,pipeline.PROFILE],
                             capture_output=True)
            self.assertEqual(p.returncode,2)
            self.assertEqual(json.loads(p.stdout)['state'],'BLOCKED')

    def test_pressure_follows_terminals(self):
        a=guide.pressure((23,27),.5,[(5,5)],radius=3)
        b=guide.pressure((23,27),.5,[(6,5)],radius=3)
        self.assertEqual(int(a[10,10]),4)
        self.assertEqual(int(a[10,16]),0)
        self.assertTrue((a[:,:-2]==b[:,2:]).all())
        with self.assertRaises(ValueError):guide.pressure((2,2),1,[(-1,1)])
        with self.assertRaises(ValueError):guide.guided('unknown router',5)

    def test_keep_last_direct_exit_and_all_observed_stitches(self):
        from scripts.pcb_plane import spare_stitches
        import shapely as sh
        first=sh.box(0,0,4,2)
        other=sh.box(6,0,9,2)
        exits=[(1,1),(2,1),(3,1),(7,1)]
        evidence=[dict(pins={'A':{'via':[(3,1)]}})]
        plane=sh.box(0,0,9,2)
        free=set(exits)
        self.assertEqual(spare_stitches(first.union(other),plane,exits,[],evidence,free),exits[:2])
        self.assertFalse(spare_stitches(first.union(other),plane,exits,[],evidence,set()))

    def test_guard_covers_direction_on_both_layers(self):
        a={'hv_pct':92,'long_count':0}
        b=metrics(dict(counts={'vias':3},stairs={'count':2,'via_short':1},
                       direction=dict(a,top=a,bottom=dict(a,hv_pct=90))))
        self.assertEqual((b['bottom.hv_pct'],b['top.hv_pct']),(90,92))

