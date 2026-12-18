"""Adapter/protocol negative cases; synthetic outputs are not PCB engine evidence."""
import asyncio
import copy
import json
import io
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import Mock, patch
import zipfile

from claw2.followup import Followup
from claw2.pcb import PCBService, ENTRY, OUTPUT, HELPERS, INTERFACES
from support import project_context, BOARD

ROOT = Path(__file__).resolve().parents[1]
SPEC = {'mode': 'module', 'reference_id': 's3-module-button-led-v1', 'input_voltage_V': 5,
        'output_voltage_V': 3.3, 'target_current_A': 0.5, 'board_width_mm': 70,
        'board_height_mm': 56, 'interfaces': INTERFACES, 'notes': ''}
PARTS = [{'id': 'button', 'type': 'wokwi-pushbutton', 'attrs': {}},
         {'id': 'led', 'type': 'wokwi-led', 'attrs': {'color': 'red'}},
         {'id': 'r', 'type': 'wokwi-resistor', 'attrs': {'value': '330'}}]
WIRES = [{'from': a, 'to': b, 'purpose': 'Synthetic fixture'} for a, b in
         [('button:2.l', 'mcu:4'), ('button:1.l', 'mcu:GND.1'), ('mcu:5', 'r:1'), ('r:2', 'led:A'), ('led:C', 'mcu:GND.2')]]


class PCBTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve() / 'p2';self.p3 = self.root.parent / 'p3'
        project = self.root / 'workspace/test';project.mkdir(parents=True)
        context = project_context(self.root, project);self.store = context.__enter__();self.addCleanup(context.__exit__, None, None, None)
        self.followup = Followup('test', root=self.root, design=self.store)
        self.reference = {'input_fingerprint': 'a' * 64, 'source_bindings_valid': True, 'status': 'candidate',
                          'constraints': {k: SPEC[k] for k in ['input_voltage_V', 'output_voltage_V', 'target_current_A', 'board_width_mm', 'board_height_mm']}}
        registry = Mock(catalog_sha256='b' * 64, registry_sha256='c' * 64)
        registry.reference.side_effect = lambda identifier: copy.deepcopy(self.reference)
        self.patcher = patch.object(self.followup, '_registry', return_value=registry);self.patcher.start();self.addCleanup(self.patcher.stop)
        self.service = PCBService('test', root=self.root, design=self.store, followup=self.followup, p3_root=self.p3, runner=self.runner)
        patcher = patch.object(self.service, '_registry', return_value=registry);patcher.start();self.addCleanup(patcher.stop)
        for name in [ENTRY, *['scripts/' + n for n in HELPERS], '.tools/bun/bun-windows-x64-baseline/bun.exe',
                     'node_modules/tscircuit/cli.mjs', 'node_modules/typescript/bin/tsc']:
            path = self.p3 / name;path.parent.mkdir(parents=True, exist_ok=True);path.write_text('synthetic fixture')
        for name, value in {'package.json': {'dependencies': {'tscircuit': 'fixture'}}, 'bun.lock': {},
                            'tsconfig.json': {'compilerOptions': {}}, 'node_modules/tscircuit/package.json': {'version': 'fixture'},
                            'references/module-board/provenance.json': {}, 'references/module-board-v2/provenance.json': {}}.items():
            path = self.p3 / name;path.parent.mkdir(parents=True, exist_ok=True);path.write_text(json.dumps(value))
        for name in ['gerbonara', 'shapely']:(self.p3 / '.local/pcb-review/python-deps' / name).mkdir(parents=True)
        path = self.root / 'component_database/reference_circuits/s3-module-button-led-v1.json';path.parent.mkdir(parents=True)
        path.write_text(json.dumps({'source_inputs': [{'path': ENTRY}]}))
        (self.root / 'scripts').mkdir();shutil.copy2(ROOT / 'scripts/pcb_s3_worker.py', self.root / 'scripts/pcb_s3_worker.py')
        self.failed_stage = None;self.pause_stage = None;self.output_width = 70;self.changed_draft = False;self.process_calls = []

    def ready(self, board=BOARD):
        state = self.store.propose_hardware(board, PARTS, 'Fixture only');self.store.confirm_hardware(state['revision'])
        state = self.store.propose_wiring(WIRES, 'Fixture only');return self.store.confirm_wiring(state['revision'])

    def product(self):
        self.ready();return self.followup.save_product(SPEC, revision=0, design_revision=self.store.load()['revision'])

    async def run_job(self, **kwargs):
        return await self.service.run(design_revision=self.store.load()['revision'], product_revision=self.followup.product()['revision'], **kwargs)

    async def runner(self, args, *, cwd, env, emit, timeout):
        args = [str(a) for a in args];self.process_calls.append(args)
        stage = args[2] if len(args) > 2 else ''
        if 'check' in args:stage = args[args.index('check') + 1]
        if self.pause_stage and self.pause_stage in args:
            await asyncio.Event().wait()
        emit('build_output', text='Synthetic process fixture')
        if self.failed_stage and self.failed_stage in args:return {'exit_code': 1, 'tail': ['Fixture failure']}
        if stage == 'build':
            out = cwd / OUTPUT;out.mkdir(parents=True, exist_ok=True)
            (out / 'circuit.json').write_text(json.dumps([{'type': 'pcb_board', 'width': self.output_width, 'height': 56, 'num_layers': 2},
                {'type': 'source_component', 'name': 'R_LED', 'resistance': 330}]))
            for name in ['pcb.png', 'schematic.png']:(out / name).write_bytes(b'\x89PNG\r\n\x1a\nfixture-only')
            if self.changed_draft:(self.service.draft / ENTRY).write_text('changed while running')
        if 'export' in args:
            fmt = args[args.index('--format') + 1];target = Path(args[args.index('--output') + 1])
            if fmt == 'readable-netlist':target.write_text('fixture netlist')
            else:
                with zipfile.ZipFile(target, 'w') as archive:
                    for name in (['bom.csv', 'pick_and_place.csv'] if fmt == 'gerbers' else ['circuit.kicad_pcb']):archive.writestr(name, 'fixture')
        if 'verify' in args:(cwd / 'verification.json').write_text(json.dumps({'passed': True, 'physical_port_count': 82}))
        if 'copper' in args:
            (cwd / 'review').mkdir();(cwd / 'review/gerber-copper-review.json').write_text(json.dumps({'connectivity_passed': True, 'physical_ports_checked': 82}))
        return {'exit_code': 0, 'tail': []}

    async def test_unconfirmed_or_missing_product_cannot_start_any_process(self):
        self.assertFalse(self.service.eligibility()['available'])
        with self.assertRaises(ValueError):await self.run_job()
        self.assertFalse(self.process_calls)

    async def test_wrong_hardware_extra_parts_and_wrong_gpio_are_unsupported(self):
        self.product()
        state = self.store.load();state['hardware']['board'] = 'board-arduino-nano'
        with self.assertRaises((ValueError, KeyError)):self.service._functional_map(state)
        state = self.store.load();state['hardware']['parts'][1]['attrs']['color'] = 'green'
        with self.assertRaises(ValueError):self.service._functional_map(state)
        state = self.store.load();state['wiring']['connections'][0]['to'] = 'mcu:6'
        with self.assertRaises(ValueError):self.service._functional_map(state)

    async def test_saved_constraints_and_old_revisions_are_checked(self):
        self.product()
        with self.assertRaises(ValueError):await self.service.run(design_revision=0, product_revision=1)
        with self.assertRaises(ValueError):await self.service.run(design_revision=self.store.load()['revision'], product_revision=0)
        changed = {**SPEC, 'board_width_mm': 80};self.followup.save_product(changed, revision=1, design_revision=self.store.load()['revision'])
        self.assertFalse(self.service.eligibility()['available'])
        with self.assertRaises(ValueError):await self.run_job()

    async def test_generation_isolated_and_confirmations_unchanged(self):
        self.product();state = self.store.path.read_bytes();original = (self.p3 / ENTRY).read_bytes()
        report = await self.run_job()
        self.assertEqual(report['status'], 'completed', report)
        self.assertFalse(report['whole_board_verified']);self.assertFalse(report['physical_verified'])
        self.assertEqual(state, self.store.path.read_bytes());self.assertEqual(original, (self.p3 / ENTRY).read_bytes())
        self.assertFalse((self.p3 / 'dist').exists());self.assertFalse((self.p3 / '.local/latest-module-run.json').exists())
        self.assertTrue(self.service.summary(report['run_id'])['current'])
        self.assertIn('gerbers', report['artifacts']);self.assertIn('bom', report['artifacts'])

    async def test_failed_command_preserves_outputs_and_stops_exports(self):
        self.product();self.failed_stage = 'shorts';report = await self.run_job()
        self.assertEqual(report['status'], 'failed');self.assertFalse(report['checks_passed'])
        self.assertIn('pcb_png', report['artifacts']);self.assertNotIn('gerbers', report['artifacts'])
        self.assertFalse(any('export' in a for a in self.process_calls))
        with self.assertRaises(ValueError):self.service.artifact(report['run_id'], 'pcb_png', 'download')

    async def test_output_dimensions_must_match_saved_product(self):
        self.product();self.output_width = 80;report = await self.run_job()
        self.assertEqual(report['status'], 'failed');self.assertIn('尺寸', report['error'])
        self.assertFalse(any('export' in a for a in self.process_calls))

    async def test_artifact_and_input_tampering_invalidate_old_result(self):
        self.product();report = await self.run_job();run = report['run_id']
        self.service.artifact(run, 'pcb_png', 'preview')
        png = self.service._run_dir(run) / report['artifacts']['pcb_png']['path'];png.write_bytes(b'changed')
        self.assertFalse(self.service.summary(run)['current'])
        with self.assertRaises(ValueError):self.service.artifact(run, 'pcb_png', 'preview')
        with self.assertRaises(ValueError):self.service.artifact(run, 'gerbers', 'download')
        self.assertTrue(self.service.artifact(run, 'report', 'open')['path'].endswith('summary.json'))

    async def test_draft_edit_and_product_change_make_old_batch_stale(self):
        self.product();report = await self.run_job();entry = self.service.draft / ENTRY;entry.write_text('new user layout')
        self.assertFalse(self.service.summary(report['run_id'])['current'])
        with self.assertRaises(ValueError):await self.run_job(kind='recheck', source_run_id=report['run_id'])
        self.assertEqual(entry.read_text(), 'new user layout')

    async def test_mid_run_changes_keep_checks_but_block_acceptance_and_download(self):
        self.product();self.changed_draft = True;report = await self.run_job()
        self.assertEqual(report['status'], 'stale');self.assertTrue(report['checks_passed'])
        with self.assertRaises(ValueError):self.service.artifact(report['run_id'], 'gerbers', 'download')

    async def test_recheck_creates_new_batch_with_lineage_without_routing_again(self):
        self.product();first = await self.run_job();self.process_calls.clear()
        second = await self.run_job(kind='recheck', source_run_id=first['run_id'])
        self.assertEqual(second['status'], 'completed', second);self.assertNotEqual(first['run_id'], second['run_id'])
        self.assertEqual(second['parent_run_id'], first['run_id']);self.assertFalse(any('build' in a for a in self.process_calls))
        self.assertTrue((self.service._run_dir(first['run_id']) / 'summary.json').exists())
        history = self.service.view(selected_run_id=first['run_id'])
        self.assertEqual(history['latest']['run_id'], first['run_id']);self.assertEqual(len(history['history']), 2)

    async def test_reset_keeps_previous_draft_history(self):
        self.product();self.service.prepare(design_revision=self.store.load()['revision'], product_revision=1)
        (self.service.draft / ENTRY).write_text('user layout')
        self.service.prepare(design_revision=self.store.load()['revision'], product_revision=1, reset=True)
        copies = list((self.service.draft / 'history').glob('*/' + ENTRY))
        self.assertEqual(copies[0].read_text(), 'user layout')

    async def test_cancel_retains_partial_batch_and_records_interrupted_stage(self):
        self.product();self.pause_stage = '--noEmit';task = asyncio.create_task(self.run_job())
        while len(self.process_calls) < 2:await asyncio.sleep(0)
        task.cancel();report = await task
        self.assertEqual(report['status'], 'cancelled');self.assertEqual(report['commands'][-1]['status'], 'cancelled')
        self.assertTrue((self.service._run_dir(report['run_id']) / 'summary.json').exists())

    async def test_foreign_run_ids_and_unknown_artifacts_are_rejected(self):
        self.product();report = await self.run_job()
        for identifier in ['../outside', 'C:/secret', 'x' * 32]:
            with self.assertRaises(ValueError):self.service.summary(identifier)
        with self.assertRaises(ValueError):self.service.artifact(report['run_id'], '../source', 'open')

    async def test_stdio_dispatches_pcb_state_source_and_hashed_artifact(self):
        from claw2 import server
        self.product();report = await self.run_job();events = []
        messages = [{'command': 'pcb_state', 'project': 'test', 'id': 'state'},
                    {'command': 'pcb_prepare', 'project': 'test', 'id': 'source', 'design_revision': self.store.load()['revision'], 'product_revision': 1},
                    {'command': 'pcb_artifact', 'project': 'test', 'id': 'artifact', 'run_id': report['run_id'], 'key': 'pcb_png', 'purpose': 'preview'}]
        with patch.object(server, 'PCBService', return_value=self.service), patch.object(server, 'send', events.append), \
             patch.object(server, 'list_projects', return_value=['test']), patch.object(server.sys, 'stdin', io.StringIO(''.join(json.dumps(m)+'\n' for m in messages))):
            await server.serve()
        artifact = next(e for e in events if e['event'] == 'pcb_artifact')
        self.assertEqual(artifact['id'], 'artifact');self.assertTrue(artifact['current']);self.assertIn('sha256', artifact)
        source = artifact['vector_source']
        self.assertEqual(source['key'], 'circuit');self.assertEqual(source['run_id'], report['run_id'])
        self.assertEqual(source['sha256'], report['artifacts']['circuit']['sha256'])
        self.assertEqual(source['purpose'], 'open')
        self.assertTrue(any(e['event'] == 'pcb_editable_source' for e in events))

    async def test_stdio_generation_can_be_cancelled_without_confirming_user_state(self):
        from claw2 import server
        import threading
        self.product();self.pause_stage = '--noEmit';events = [];started = threading.Event()
        payload = {'command': 'pcb_generate', 'id': 'job', 'project': 'test', 'design_revision': self.store.load()['revision'], 'product_revision': 1}
        class Input:
            index = 0
            def readline(inner):
                inner.index += 1
                if inner.index == 1:return json.dumps(payload)+'\n'
                if inner.index == 2:
                    if not started.wait(5):raise RuntimeError('PCB task did not start')
                    return json.dumps({'command': 'cancel', 'id': 'cancel'})+'\n'
                return ''
        def send(event):
            events.append(event)
            if event['event'] == 'started':started.set()
        state = self.store.path.read_bytes()
        with patch.object(server, 'PCBService', return_value=self.service), patch.object(server, 'send', send), \
             patch.object(server, 'list_projects', return_value=['test']), patch.object(server.sys, 'stdin', Input()), patch('claw2.followup.ROOT', self.root):
            await server.serve()
        self.assertTrue(any(e['event']=='finished' and e['status']=='cancelled' and e['id']=='job' for e in events))
        self.assertTrue(any(e['event']=='cancel_ack' for e in events));self.assertEqual(state, self.store.path.read_bytes())
