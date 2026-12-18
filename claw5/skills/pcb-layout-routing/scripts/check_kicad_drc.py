"""Run KiCad 10 DRC on a working copy. Require a new output folder and matching schematic."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def inputs(board):
    if board.suffix != '.kicad_pcb':
        raise ValueError('Expected a .kicad_pcb file')
    paths = [board, board.with_suffix('.kicad_sch'), board.with_suffix('.kicad_pro')]
    rules = board.with_suffix('.kicad_dru')
    if rules.exists():
        paths.append(rules)
    return {p.name: digest(p) for p in paths}


def summarize(report, board):
    if report['source'] != board.name or not report['kicad_version'].startswith('10.'):
        raise ValueError('Unexpected board or KiCad version')
    for key in ('violations', 'unconnected_items', 'schematic_parity',
                'included_severities', 'ignored_checks'):
        if not isinstance(report[key], list):
            raise ValueError('Invalid DRC field '+key)
    if set(report['included_severities']) != {'error', 'warning', 'exclusion'}:
        raise ValueError('Incomplete severity coverage')
    ignored = [item['key'] for item in report['ignored_checks']]
    levels = [item['severity'] for item in report['violations']]
    if set(levels) - {'error', 'warning', 'exclusion'}:
        raise ValueError('Unrecognized DRC severity')
    opens = len(report['unconnected_items'])
    parity = len(report['schematic_parity'])
    blocked = (opens or parity or 'error' in levels or 'exclusion' in levels
               or 'unconnected_items' in ignored)
    return dict(status='BLOCK' if blocked else 'REVIEW', unrouted=opens, parity=parity,
                errors=levels.count('error'), warnings=levels.count('warning'),
                exclusions=levels.count('exclusion'), ignored=ignored, version=report['kicad_version'])


def verify(board, out):
    """Read only. Check consistency of a snapshot, not who created it."""
    stored = json.loads((out/'summary.json').read_bytes())
    data = (out/'drc.json').read_bytes()
    result = summarize(json.loads(data), board)
    result.update(inputs=inputs(board), report_sha256=hashlib.sha256(data).hexdigest())
    if stored != result:
        raise ValueError('Snapshot, report or input mismatch')
    return result


def check(board, out, cli):
    out.mkdir(parents=True, exist_ok=False)
    raw = out/'drc.json'
    try:
        initial = inputs(board)
        subprocess.run([cli, 'pcb', 'drc', '--refill-zones', '--schematic-parity',
                        '--severity-all', '--format', 'json', '-o', str(raw), str(board)],
                       check=True, timeout=300)
        data = raw.read_bytes()
        if inputs(board) != initial:
            raise ValueError('Inputs changed during DRC')
        result = summarize(json.loads(data), board)
        result.update(inputs=initial, report_sha256=hashlib.sha256(data).hexdigest())
    except subprocess.CalledProcessError as exc:
        result = dict(status='BLOCK', reason='KiCad DRC failed', exit_code=exc.returncode)
    except subprocess.TimeoutExpired:
        result = dict(status='BLOCK', reason='KiCad DRC timed out')
    except OSError as exc:
        result = dict(status='BLOCK', reason=type(exc).__name__, errno=exc.errno)
    except (TypeError, AttributeError, KeyError, ValueError) as exc:
        result = dict(status='BLOCK', reason=str(exc))
    with (out/'summary.json').open('x', encoding='utf-8') as stream:
        json.dump(result, stream, indent=2, ensure_ascii=False)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('board', type=Path)
    parser.add_argument('--out', required=True, type=Path, help='Report directory, must be new unless verifying')
    parser.add_argument('--verify', action='store_true', help='Read and check an existing snapshot only')
    parser.add_argument('--cli', default=os.environ.get('KICAD_CLI') or 'kicad-cli')
    args = parser.parse_args()
    try:
        board, out = args.board.resolve(), args.out.resolve()
        result = verify(board, out) if args.verify else check(board, out, args.cli)
    except (OSError, ValueError, TypeError, AttributeError, KeyError) as exc:
        print('BLOCK:', exc, file=sys.stderr)
        return 2
    print('SNAPSHOT' if args.verify else 'NEW', json.dumps(result, ensure_ascii=False))
    return int(result['status'] == 'BLOCK')


if __name__ == '__main__':
    raise SystemExit(main())
