"""Regression checks for native connectivity and report freshness."""
import importlib.util
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.pcb_review import check_native, evidence

gate_path = Path(__file__).resolve().parents[1]/'skills/pcb-layout-routing/scripts/check_kicad_drc.py'
spec = importlib.util.spec_from_file_location('check_kicad_drc', gate_path)
gate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gate)


def capture(timestamp):
    return dict(sync=dict(ok=True, timeout=False), schematic='schematic A', board='board A',
                ratlines=dict(items=[], hasMore=False, total=0),
                drc=dict(state='passed', totalCount=0, failedItems=0, violations=[],
                         groups=[dict(count=0)], checkedAt=timestamp))


class NativeReview(unittest.TestCase):
    def setUp(self):
        self.independent = dict(pcbAndSchematicMatch=True, pcbDrcCount=0, ratlineCount=0)

    def test_both_captures_and_independent_count(self):
        check_native(capture(10), capture(20), self.independent)
        for change in (dict(total=1), dict(total=False), dict(hasMore=True), dict(items=[{}])):
            for target in (0,1):
                pair = [capture(10), capture(20)]
                pair[target]['ratlines'].update(change)
                with self.assertRaisesRegex(ValueError, '飛線'):
                    check_native(*pair, self.independent)
        for count in (None, False, 1, '0'):
            self.independent['ratlineCount'] = count
            with self.assertRaises(ValueError):
                check_native(capture(10),capture(20),self.independent)

    def test_stale_drc_inconsistent_details_and_changed_nets(self):
        for change in (dict(checkedAt=10), dict(checkedAt=9), dict(failedItems=1),
                       dict(violations=[{}]), dict(groups=[dict(count=1)])):
            after = capture(20)
            after['drc'].update(change)
            with self.assertRaises(ValueError):
                check_native(capture(10),after,self.independent)
        for change in (dict(board='B'), dict(schematic='B'), dict(sync=dict(ok=True,timeout=True))):
            with self.assertRaises(ValueError):
                check_native(capture(10),dict(capture(20),**change),self.independent)

    def test_failed_wrapper_cannot_carry_a_previous_result(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'report.json'
            path.write_text(json.dumps(dict(ok=False,value=capture(20))))
            with self.assertRaises(ValueError):
                evidence(path)


class KicadReview(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name)/'run'
        self.pcb = Path(tmp.name)/'test.kicad_pcb'
        for suffix in ('.kicad_pcb','.kicad_sch','.kicad_pro'):
            self.pcb.with_suffix(suffix).write_text('initial')
        self.report = dict(source=self.pcb.name,kicad_version='10.0.8',
                           included_severities=['error','warning','exclusion'],
                           violations=[],unconnected_items=[],schematic_parity=[],ignored_checks=[])

    def emit(self, args, **kwargs):
        self.assertTrue(kwargs['check'])
        self.assertIn('--refill-zones', args)
        self.assertIn('--schematic-parity', args)
        self.assertNotIn('--save-board', args)
        Path(args[args.index('-o')+1]).write_text(json.dumps(self.report))

    def run_gate(self, action):
        with patch.object(gate.subprocess,'run',side_effect=action):
            return gate.check(self.pcb,self.out,'kicad-cli')

    def test_unconnected_even_without_regular_errors(self):
        self.report['unconnected_items'] = [dict(severity='error')]
        result = self.run_gate(self.emit)
        self.assertEqual((result['errors'],result['unrouted'],result['status']),(0,1,'BLOCK'))

    def test_incomplete_or_ignored_checks(self):
        for delta in (dict(schematic_parity=[{}]),dict(ignored_checks=[dict(key='unconnected_items')]),
                      dict(violations=[dict(severity='exclusion')])):
            self.assertEqual(gate.summarize(dict(self.report,**delta),self.pcb)['status'],'BLOCK')
        del self.report['unconnected_items']
        self.assertEqual(self.run_gate(self.emit)['status'],'BLOCK')

    def test_fresh_directory_and_snapshot(self):
        result = self.run_gate(self.emit)
        self.assertEqual(result['status'],'REVIEW')
        self.assertEqual(gate.verify(self.pcb,self.out), result)
        with self.assertRaises(FileExistsError):
            self.run_gate(self.emit)
        self.pcb.write_text('changed')
        with self.assertRaises(ValueError):
            gate.verify(self.pcb,self.out)
        self.pcb.write_text('initial')
        with (self.out/'drc.json').open('a') as f:
            f.write(' ')
        with self.assertRaises(ValueError):
            gate.verify(self.pcb,self.out)

    def test_failed_cli_cannot_pass_even_with_clean_output(self):
        def failed(args, **kw):
            self.emit(args, **kw)
            raise subprocess.CalledProcessError(3,args)
        self.assertEqual(self.run_gate(failed)['status'],'BLOCK')

    def test_input_changed_during_drc(self):
        def changed(args, **kw):
            self.emit(args, **kw)
            self.pcb.with_suffix('.kicad_dru').write_text('late')
        self.assertEqual(self.run_gate(changed)['status'],'BLOCK')
