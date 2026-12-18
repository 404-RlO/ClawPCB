"""Version-bound S3 reference adapter using the pinned project_claw3 CLI."""
import asyncio
from datetime import datetime, timezone
import csv
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import sys
import time
import uuid
import zipfile

from scripts.environment import ROOT
from .design import DesignStore, digest
from .validation import ValidationRegistry, read_json, sha256
from .validation_evidence import REFERENCE_ID
from .processes import child_environment, run_process, redact

ENTRY = 'circuits/05-claw2-button-led-module.circuit.tsx'
OUTPUT = 'dist/circuits/05-claw2-button-led-module/'
INTERFACES = 'GPIO4 按钮；GPIO5 LED；3.3V UART 烧录'
HELPERS = ['verify_module.py', 'verify_module_routing.py', 'verify_carrier.py',
           'prepare_existing_components.py', 'review_module_copper.py', 'verify_module_v1.py']
ARTIFACTS = {'pcb_png': OUTPUT + 'pcb.png', 'schematic_png': OUTPUT + 'schematic.png',
             'gerbers': OUTPUT + 'module-gerbers.zip', 'kicad': OUTPUT + 'module-kicad.zip',
             'netlist': OUTPUT + 'module-netlist.txt', 'circuit': OUTPUT + 'circuit.json',
             'bom': 'bom.csv', 'pnp': 'pick-and-place.csv', 'bom_notes': 'bom-supplement.csv',
             'verification': 'verification.json', 'copper': 'review/gerber-copper-review.json'}


def safe_path(base, relative):
    if not isinstance(relative, str) or '\\' in relative or ':' in relative:
        raise ValueError('PCB文件路径无效')
    parts = PurePosixPath(relative)
    if parts.is_absolute() or '..' in parts.parts or parts.as_posix() != relative:
        raise ValueError('PCB文件路径越界')
    path = base.joinpath(*parts.parts)
    if path.resolve() != path or not path.is_relative_to(base):
        raise ValueError('PCB文件不允许链接或越界')
    return path


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(uuid.uuid4().hex + '.tmp')
    try:
        temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


class PCBService:
    def __init__(self, project, *, root=None, design=None, followup=None, p3_root=None, runner=None):
        from .followup import Followup
        self.root = Path(root or ROOT).resolve()
        self.design = design or DesignStore(project)
        self.followup = followup or Followup(project, root=self.root, design=self.design)
        self.project = project
        if self.design.project != project or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,63}', project):
            raise ValueError('PCB工程标识不匹配')
        self.p3 = Path(p3_root or self.root.parent / 'project_claw3').resolve()
        self.directory = safe_path(self.root, '.local/pcb-runs/' + project)
        self.draft = safe_path(self.root, '.local/pcb-designs/' + project)
        self.runner = runner or run_process

    def _registry(self):
        return ValidationRegistry(self.root, {'claw2': self.root, 'claw3': self.p3})

    def _tooling(self):
        return {'bun': self.p3 / '.tools/bun/bun-windows-x64-baseline/bun.exe',
                'cli': self.p3 / 'node_modules/tscircuit/cli.mjs',
                'package': self.p3 / 'node_modules/tscircuit/package.json',
                'typescript': self.p3 / 'node_modules/typescript/bin/tsc',
                'copper_dependencies': self.p3 / '.local/pcb-review/python-deps'}

    def eligibility(self, product=None):
        issues = []
        state = self.design.load()
        try:
            self.design.assert_contract()
        except (OSError, ValueError, KeyError):
            issues.append('请先完成硬件与接线两次确认')
        product = product or self.followup.product()
        if product['state'] != 'candidate':
            issues.append('请先保存与当前设计绑定的产品主板候选')
        try:
            reference = self._registry().reference(REFERENCE_ID)
            if not reference['source_bindings_valid'] or reference['status'] == 'retired':
                issues.append('S3参考源文件已变化或缺失，请复核参考版本')
            spec = product.get('spec') or {}
            if (spec.get('mode') != 'module' or spec.get('reference_id') != REFERENCE_ID
                    or any(spec.get(k) != reference['constraints'][k] for k in ['input_voltage_V', 'output_voltage_V', 'target_current_A', 'board_width_mm', 'board_height_mm'])
                    or re.sub(r'[\s；;,，]', '', spec.get('interfaces', '')) != re.sub(r'[\s；;,，]', '', INTERFACES)):
                issues.append('当前适配器仅支持S3模组、5V→3.3V/0.5A、70×56mm及GPIO4按钮/GPIO5 LED/3.3V UART参考方案')
        except (OSError, ValueError, KeyError):
            issues.append('S3参考档案不可用')
        try:
            self._functional_map(state)
        except (ValueError, KeyError, TypeError):
            issues.append('固件方案需为S3开发板＋一个按钮、红色LED、330Ω电阻，接线必须匹配GPIO4输入和GPIO5输出')
        tools = self._tooling()
        if any(not tools[k].is_file() for k in ['bun', 'cli', 'package', 'typescript']):
            issues.append('p3固定Bun/tscircuit/TypeScript运行环境缺失，请准备project_claw3环境')
        if not (tools['copper_dependencies'] / 'gerbonara').is_dir() or not (tools['copper_dependencies'] / 'shapely').is_dir():
            issues.append('p3独立Gerber检查依赖缺失')
        if any(not (self.p3 / 'scripts' / name).is_file() for name in HELPERS):
            issues.append('p3检查脚本缺失')
        return {'available': not issues, 'issues': issues, 'adapter': REFERENCE_ID,
                'scope': 'S3 reference layout plus official routing and selected checks',
                'notes_require_manual_review': bool((product.get('spec') or {}).get('notes', '').strip())}

    def _functional_map(self, state):
        hardware = state['hardware']
        if hardware['board'] != 'board-esp32-s3-devkitc-1' or len(hardware['parts']) != 3:
            raise ValueError('Unsupported hardware')
        roles = {}
        for part in hardware['parts']:
            if part['type'] in roles:
                raise ValueError('Ambiguous component roles')
            roles[part['type']] = part
        button, led, resistor = (roles[k] for k in ['wokwi-pushbutton', 'wokwi-led', 'wokwi-resistor'])
        if led['attrs'].get('color', 'red') != 'red' or str(resistor['attrs'].get('value')).strip() not in {'330', '330.0'}:
            raise ValueError('Unsupported component parameters')
        def normalize(endpoint):
            device, pin = endpoint.split(':')
            if device == 'mcu':
                return 'mcu:' + ('GND' if re.fullmatch(r'GND(?:\.\d+)?', pin) else pin)
            if device == button['id']:
                pin = pin.split('.')[0]
            return device + ':' + pin
        expected = [('mcu:4', button['id'] + ':2'), ('mcu:GND', button['id'] + ':1'),
                    ('mcu:5', resistor['id'] + ':1'), (resistor['id'] + ':2', led['id'] + ':A'),
                    ('mcu:GND', led['id'] + ':C')]
        actual = [tuple(sorted([normalize(w['from']), normalize(w['to'])])) for w in state['wiring']['connections']]
        if sorted(actual) != sorted(tuple(sorted(edge)) for edge in expected):
            raise ValueError('Functional wiring does not match reference')
        return {'mcu:4': 'U1.4', 'mcu:5': 'U1.5', 'mcu:GND': 'U1.1',
                button['id'] + ':2': 'SW_USER.2', button['id'] + ':1': 'SW_USER.1',
                resistor['id'] + ':1': 'R_LED.1', resistor['id'] + ':2': 'R_LED.2',
                led['id'] + ':A': 'D_LED.1', led['id'] + ':C': 'D_LED.2'}

    def _context(self, design_revision=None, product_revision=None):
        state = self.design.assert_contract()
        product = self.followup.product()
        if design_revision is not None:
            self.design.check_revision(state, design_revision)
        if product_revision is not None and (type(product_revision) is not int or product_revision != product['revision']):
            raise ValueError('产品方案已变化，请刷新PCB阶段')
        eligibility = self.eligibility(product)
        if not eligibility['available']:
            raise ValueError('；'.join(eligibility['issues']))
        return state, product, self._registry().reference(REFERENCE_ID)

    def prepare(self, *, design_revision, product_revision, reset=False):
        state, product, reference = self._context(design_revision, product_revision)
        profile = safe_path(self.draft, 'profile.json')
        if profile.exists() and not reset:
            if read_json(profile)['reference_fingerprint'] != reference['input_fingerprint']:
                raise ValueError('PCB草稿参考版本已变化，请先恢复参考源码（会保留旧草稿）')
            return safe_path(self.draft, ENTRY)
        if profile.exists():
            history = safe_path(self.draft, 'history/' + uuid.uuid4().hex)
            for path in [profile, *[safe_path(self.draft, n) for n in read_json(profile)['files']]]:
                target = history / path.relative_to(self.draft)
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(path, target)
        definition = read_json(self.root / 'component_database/reference_circuits' / (REFERENCE_ID + '.json'))
        files = [asset['path'] for asset in definition['source_inputs'] if asset['path'].endswith('.tsx')]
        for name in files:
            target = safe_path(self.draft, name)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(safe_path(self.p3, name), target)
        write_json(profile, {'reference_fingerprint': reference['input_fingerprint'], 'files': files,
                             'initial_hashes': {n: sha256(safe_path(self.draft, n)) for n in files}})
        return safe_path(self.draft, ENTRY)

    def _draft_hashes(self):
        profile = read_json(safe_path(self.draft, 'profile.json'))
        return {name: sha256(safe_path(self.draft, name)) for name in profile['files']}

    def _run_dir(self, run_id):
        if not isinstance(run_id, str) or not re.fullmatch(r'[a-f0-9]{32}', run_id):
            raise ValueError('PCB运行编号无效')
        return safe_path(self.directory, run_id)

    def _fresh(self, report, product):
        try:
            binding = report['binding']
            return (self.design.plan_hash(self.design.require_ready()) == binding['source_plan_hash']
                    and product['state'] == 'candidate' and product['revision'] == binding['product_revision']
                    and product['product_fingerprint'] == binding['product_fingerprint']
                    and self._draft_hashes() == binding['draft_sha256']
                    and all(sha256(safe_path(self._run_dir(report['run_id']) / 'work', name)) == h for name, h in binding['draft_sha256'].items())
                    and sha256(self.root / 'scripts/pcb_s3_worker.py') == binding['adapter_sha256']
                    and sha256(Path(sys._base_executable)) == binding['worker_python_sha256']
                    and self._registry().reference(REFERENCE_ID)['input_fingerprint'] == binding['reference_fingerprint']
                    and self._registry().reference(REFERENCE_ID)['source_bindings_valid']
                    and all(sha256(safe_path(self.p3, name)) == h for name, h in binding['p3_sha256'].items())
                    and all(sha256(safe_path(self._run_dir(report['run_id']) / 'work', name)) == h for name, h in binding['p3_sha256'].items() if not name.startswith(('node_modules/', '.tools/')))
                    and all(safe_path(self._run_dir(report['run_id']), item['path']).stat().st_size <= 64 * 1024 * 1024 and
                            sha256(safe_path(self._run_dir(report['run_id']), item['path'])) == item['sha256'] for item in report['artifacts'].values()))
        except (OSError, ValueError, KeyError, TypeError):
            return False

    def summary(self, run_id, product=None):
        path = self._run_dir(run_id) / 'summary.json'
        data = read_json(path)
        if data['project'] != self.project or data['run_id'] != run_id:
            raise ValueError('PCB运行不属于当前工程')
        current = self._fresh(data, product or self.followup.product())
        return {**data, 'current': current, 'effective_status': data['status'] if current else 'stale'}

    def view(self, product=None, selected_run_id=None):
        product = product or self.followup.product()
        capability = self.eligibility(product)
        latest, issues = None, []
        pointer = safe_path(self.directory, 'latest.json')
        try:
            if selected_run_id or pointer.is_file():
                latest = self.summary(selected_run_id or read_json(pointer)['run_id'], product)
                latest = {k: v for k, v in latest.items() if k not in {'binding'}}
        except (OSError, ValueError, KeyError):
            issues.append('最近PCB运行记录不可用')
        history = []
        paths = sorted(self.directory.glob('*/summary.json'), key=lambda p: p.stat().st_mtime, reverse=True)[:20]
        for path in paths:
            try:
                record = read_json(safe_path(self._run_dir(path.parent.name), 'summary.json'))
                if record['project'] == self.project and record['run_id'] == path.parent.name:
                    history.append({k: record.get(k) for k in ['run_id', 'status', 'kind', 'started_at']})
            except (OSError, ValueError, KeyError):
                continue
        return {**capability, 'latest': latest, 'history': history, 'record_issues': issues,
                'draft_exists': safe_path(self.draft, ENTRY).is_file()}

    def artifact(self, run_id, key, purpose='open'):
        report = self.summary(run_id)
        if key not in {*ARTIFACTS, 'report'}:
            raise ValueError('未知PCB产物')
        spec = report['artifacts'].get(key) if key != 'report' else {'path': 'summary.json', 'sha256': sha256(self._run_dir(run_id) / 'summary.json')}
        if not spec:
            raise ValueError('本批次没有该产物')
        if spec['path'] != ('summary.json' if key == 'report' else 'work/' + ARTIFACTS[key]):
            raise ValueError('PCB产物登记路径不匹配')
        path = safe_path(self._run_dir(run_id), spec['path'])
        if not path.is_file() or path.stat().st_size > 64 * 1024 * 1024 or sha256(path) != spec['sha256']:
            raise ValueError('PCB产物已变化，拒绝沿用原记录')
        if purpose not in {'preview', 'open', 'download'}:
            raise ValueError('产物操作无效')
        if purpose == 'preview' and (not key.endswith('_png') or path.read_bytes()[:8] != b'\x89PNG\r\n\x1a\n'):
            raise ValueError('仅允许预览已核对的PNG')
        if purpose == 'download' and (report['status'] != 'completed' or not report['current'] or not report['checks_passed']):
            raise ValueError('仅能导出当前方案所选检查通过的产物；历史或失败批次可查看报告')
        if purpose == 'open' and path.suffix not in {'.json', '.csv', '.txt', '.tsx'}:
            raise ValueError('该文件不能作为文本打开')
        result = {'project': self.project, 'run_id': run_id, 'key': key, 'purpose': purpose,
                'path': str(path), 'sha256': spec['sha256'], 'bytes': path.stat().st_size,
                'current': report['current'], 'suggested_name': self.project + '-' + run_id[:8] + '-' + path.name}
        if purpose == 'preview' and report['artifacts'].get('circuit'):
            result['vector_source'] = self.artifact(run_id, 'circuit', 'open')
        return result

    async def run(self, *, design_revision, product_revision, kind='generate', source_run_id=None, sink=None):
        state, product, reference = self._context(design_revision, product_revision)
        if kind not in {'generate', 'recheck'}:
            raise ValueError('PCB任务类型无效')
        self.prepare(design_revision=design_revision, product_revision=product_revision)
        parent = self.summary(source_run_id, product) if kind == 'recheck' else None
        if parent and not parent['current']:
            raise ValueError('旧批次与当前草稿或方案不一致，请重新生成')
        run_id = uuid.uuid4().hex
        folder = self._run_dir(run_id)
        work = folder / 'work'
        work.mkdir(parents=True)
        binding = {'source_plan_hash': self.design.plan_hash(state), 'design_revision': state['revision'],
                   'product_revision': product['revision'], 'product_fingerprint': product['product_fingerprint'],
                   'reference_fingerprint': reference['input_fingerprint'], 'draft_sha256': self._draft_hashes(),
                   'functional_endpoint_map': self._functional_map(state), 'p3_sha256': {},
                   'adapter_sha256': sha256(self.root / 'scripts/pcb_s3_worker.py'),
                   'worker_python_sha256': sha256(Path(sys._base_executable))}
        report = {'project': self.project, 'run_id': run_id, 'kind': kind, 'parent_run_id': source_run_id if parent else None,
                  'status': 'running', 'binding': binding, 'commands': [], 'artifacts': {}, 'checks_passed': False,
                  'whole_board_verified': False, 'physical_verified': False, 'native_drc': 'not_executed',
                  'factory_dfm': 'not_executed', 'whole_board_analog': 'not_modelled',
                  'notes_require_manual_review': bool(product['spec']['notes'].strip()),
                  'started_at': datetime.now(timezone.utc).isoformat()}
        started = time.monotonic()
        def emit(event, **data):
            if sink:
                sink({'event': event, 'project': self.project, 'run_id': run_id,
                      'elapsed': round(time.monotonic() - started, 3), **data})
        def save():
            write_json(folder / 'summary.json', report)
        save()
        write_json(self.directory / 'latest.json', {'run_id': run_id})
        emit('started', task_type='pcb_' + kind)
        try:
            for name in binding['draft_sha256']:
                target = safe_path(work, name);target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(safe_path(self.draft, name), target)
            public_inputs = ['package.json', 'bun.lock', 'tsconfig.json'] + ['scripts/' + n for n in HELPERS]
            public_inputs += [p.relative_to(self.p3).as_posix() for p in (self.p3 / 'references/module-board').rglob('*') if p.is_file()]
            public_inputs += [p.relative_to(self.p3).as_posix() for p in (self.p3 / 'references/module-board-v2').rglob('*') if p.is_file()]
            for name in public_inputs:
                source = safe_path(self.p3, name);target = safe_path(work, name)
                target.parent.mkdir(parents=True, exist_ok=True);shutil.copy2(source, target)
                binding['p3_sha256'][name] = sha256(source)
            tools = self._tooling()
            for name in ['bun', 'cli', 'package', 'typescript']:
                path = tools[name];binding['p3_sha256'][path.relative_to(self.p3).as_posix()] = sha256(path)
            if read_json(tools['package'])['version'] != read_json(self.p3 / 'package.json')['dependencies']['tscircuit']:
                raise ValueError('p3实际tscircuit版本与固定依赖不匹配')
            if parent:
                for key in ['circuit', 'pcb_png', 'schematic_png']:
                    artifact = self.artifact(source_run_id, key, 'preview' if key.endswith('_png') else 'open')
                    target = safe_path(work, ARTIFACTS[key]);target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(artifact['path'], target)
            save()
            env = child_environment()
            env.update(NO_COLOR='1', NODE_PATH=str(self.p3 / 'node_modules'), PATH=str(tools['bun'].parent) + os.pathsep + env.get('PATH', ''))
            env.update(CLAW_PCB_NODE_LINK=str(work / 'node_modules'), CLAW_PCB_NODE_TARGET=str(self.p3 / 'node_modules'))
            async def command(label, args, timeout=660):
                log = folder / ('%02d-' % len(report['commands']) + label + '.log')
                begin = time.monotonic();diagnostics = [];diagnostic_bytes = 0
                emit('pcb_stage', stage=label)
                with log.open('w', encoding='utf-8') as handle:
                    def output(event, **data):
                        nonlocal diagnostic_bytes
                        text = redact(data.get('text', ''))
                        if diagnostic_bytes < 8 * 1024 * 1024:
                            diagnostics.append(text)
                            handle.write(text + '\n')
                        diagnostic_bytes += len(text.encode('utf-8'))
                        emit('pcb_output', stage=label, text=text)
                    try:
                        result = await self.runner(args, cwd=work, env=env, emit=output, timeout=timeout)
                    except BaseException as exc:
                        report['commands'].append({'stage': label, 'argv': [str(a) for a in args], 'exit_code': None,
                            'effective_exit_code': None, 'status': 'cancelled' if isinstance(exc, asyncio.CancelledError) else 'interrupted',
                            'seconds': round(time.monotonic() - begin, 3), 'log': log.name})
                        save()
                        raise
                issues = re.findall(r'<SchematicPlacementIssues>\s*(.*?)\s*</SchematicPlacementIssues>', '\n'.join(diagnostics), re.S)
                effective = result['exit_code'] or int(any(s.strip() for s in issues) or diagnostic_bytes >= 8 * 1024 * 1024)
                report['commands'].append({'stage': label, 'argv': [str(a) for a in args], 'exit_code': result['exit_code'],
                                           'effective_exit_code': effective, 'seconds': round(time.monotonic() - begin, 3), 'log': log.name})
                save()
                if effective:
                    raise ValueError(label + '检查失败，已保留日志和已有产物')
            cli = [tools['bun'], tools['cli']]
            worker = work / 'pcb_s3_worker.py'
            shutil.copy2(self.root / 'scripts/pcb_s3_worker.py', worker)
            await command('dependency-probe', [sys._base_executable, '-B', worker, str(work), 'dependencies', str(tools['copper_dependencies'])], timeout=30)
            # A single known dependency junction preserves the upstream module
            # resolver and unmodified tsconfig. Inputs/outputs never follow it.
            await command('dependency-link', ['powershell.exe', '-NoProfile', '-NonInteractive', '-Command',
                'New-Item -ItemType Junction -Path $env:CLAW_PCB_NODE_LINK -Target $env:CLAW_PCB_NODE_TARGET -ErrorAction Stop | Out-Null'], timeout=30)
            await command('typecheck', [tools['bun'], tools['typescript'], '--noEmit'])
            for name in ['source', 'pin_specification', 'netlist', 'schematic-placement', 'placement']:
                await command(name, [*cli, 'check', name, ENTRY])
            if not parent:
                await command('build', [*cli, 'build', ENTRY, '--pcb-png', '--schematic-png', '--svgs', '--autorouter-timeout', '5m'])
            circuit = safe_path(work, ARTIFACTS['circuit'])
            elements = read_json(circuit)
            boards = [e for e in elements if e['type'] == 'pcb_board']
            if len(boards) != 1 or boards[0].get('width') != product['spec']['board_width_mm'] or boards[0].get('height') != product['spec']['board_height_mm'] or boards[0].get('num_layers') != 2:
                raise ValueError('生成的板尺寸或层数与产品方案不一致')
            report['warnings'] = [{'type': e['type'], 'message': e.get('message', e['type'])} for e in elements if e['type'].endswith('_warning')]
            report['structured_errors'] = [{'type': e['type'], 'message': e.get('message', e['type'])} for e in elements if e['type'].endswith('_error')]
            if report['structured_errors']:
                raise ValueError('电路JSON存在结构化错误，停止导出')
            for name in ['shorts', 'pcb-style']:
                await command(name, [*cli, 'check', name, str(circuit)])
            await command('physical-contract', [sys._base_executable, '-B', worker, str(work), 'verify'])
            verification = read_json(work / 'verification.json')
            if verification.get('passed') is not True or verification.get('physical_port_count') != 82:
                raise ValueError('独立物理网表/封装核对未通过')
            for fmt, name in [('gerbers', 'module-gerbers.zip'), ('kicad_zip', 'module-kicad.zip'), ('readable-netlist', 'module-netlist.txt')]:
                await command('export-' + fmt, [*cli, 'export', str(circuit), '--format', fmt, '--output', str(circuit.parent / name)])
            for key in ['gerbers', 'kicad']:
                with zipfile.ZipFile(safe_path(work, ARTIFACTS[key])) as archive:
                    if archive.testzip() is not None:
                        raise ValueError('导出压缩包校验失败')
            with zipfile.ZipFile(safe_path(work, ARTIFACTS['gerbers'])) as archive:
                for name in ['bom.csv', 'pick_and_place.csv']:
                    if archive.getinfo(name).file_size > 4 * 1024 * 1024:
                        raise ValueError('制造表格超过限制')
                    (work / ('pick-and-place.csv' if name == 'pick_and_place.csv' else name)).write_bytes(archive.read(name))
            await command('gerber-review', [sys._base_executable, '-B', worker, str(work), 'copper', str(tools['copper_dependencies'])])
            copper = read_json(work / 'review/gerber-copper-review.json')
            if copper.get('connectivity_passed') is not True or copper.get('physical_ports_checked') != 82:
                raise ValueError('独立Gerber连通核对未通过')
            self._bom(work, read_json(circuit))
            report['checks_passed'] = True
            report['status'] = 'completed' if self._fresh(report, self.followup.product()) else 'stale'
        except asyncio.CancelledError:
            report.update(status='cancelled', error='PCB任务已取消；已保留本批次输入和日志')
        except Exception as exc:
            report.update(status='failed', error=redact(str(exc))[:600] if isinstance(exc, (OSError, ValueError, TimeoutError)) else type(exc).__name__)
        finally:
            for key, name in ARTIFACTS.items():
                path = safe_path(work, name)
                if path.is_file():
                    report['artifacts'][key] = {'path': path.relative_to(folder).as_posix(), 'sha256': sha256(path), 'bytes': path.stat().st_size}
            report['seconds'] = round(time.monotonic() - started, 3)
            report['finished_at'] = datetime.now(timezone.utc).isoformat()
            save()
            try:
                emit('pcb_state', pcb=self.view())
            except (OSError, ValueError, KeyError):
                emit('pcb_state', pcb={'available': False, 'issues': ['方案资料在运行期间变化，请刷新'], 'latest': report})
            emit('finished', status=report['status'], seconds=report['seconds'], model_calls=0,
                 usage={'input_tokens': 0, 'output_tokens': 0, 'total_tokens': 0}, usage_complete=True,
                 answer='PCB所选检查已完成；整板、制造与实物仍待验收。' if report['status'] == 'completed' else report.get('error', '方案或源码已变化，本批次已失效'),
                 report_path=str(folder / 'summary.json'), error=report.get('error'))
        return report

    @staticmethod
    def _bom(work, elements):
        def cell(value):
            text = str(value or '')
            return "'" + text if text.startswith(('=', '+', '-', '@')) else text
        with (work / 'bom-supplement.csv').open('w', encoding='utf-8-sig', newline='') as handle:
            writer = csv.writer(handle)
            writer.writerow(['Reference', 'MPN', 'Supplier parts', 'Value', 'Procurement verified'])
            for item in elements:
                if item.get('type') == 'source_component':
                    value = next((item[k] for k in ['resistance', 'capacitance', 'inductance'] if k in item), '')
                    writer.writerow([cell(item.get('name')), cell(item.get('manufacturer_part_number')),
                                     cell(json.dumps(item.get('supplier_part_numbers', {}))), cell(value), 'false'])
