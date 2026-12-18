"""Non-scoring K19 regression. Run with KiCad Python from an initialized K19R directory."""
import json
import sys
import tempfile
import shutil
import subprocess
from pathlib import Path

sys.path.insert(0, str(Path('../../adapter').resolve()))
from board import by_id, cfg, fixed, labels, load, p, permanent, spec, task
from identity import footprint_ids


def snapshot(board):
    return {name: (f.m_Uuid.AsString(), f.GetReference(), f.GetValue(),
                   f.GetPosition().x, f.GetPosition().y, f.GetOrientationDegrees(),
                   f.GetLayer(), f.IsLocked(), f.GetPadCount())
            for name, f in labels(board)}


def roundtrip(board, path):
    before = snapshot(board)
    assert p.SaveBoard(str(path), board)
    after = snapshot(p.LoadBoard(str(path)))
    assert before == after
    return after


assert cfg['case'] == 'K19'
t = json.loads(Path('input/task.json').read_text(encoding='utf-8'))
assert t == json.loads(json.dumps(task()))
src = load()
all_parts = list(src.GetFootprints())
assert len(by_id) == len(all_parts) == spec['parts'] == 58
assert len(t['parts']) == 55 and len(t['fixed']) == 6
logos = [f for f in all_parts if f.GetReference() == 'REF**']
assert len(logos) == 3 and all(f.IsLocked() and not f.GetPadCount() for f in logos)
assert set(t['permanent']) == set(permanent) == {'LOGO_1', 'LOGO_2', 'LOGO_3'}
assert set(fixed) == set(permanent) | set(t['fixed'])
assert footprint_ids(all_parts[::-1], cfg)[0] == by_id
assert list(footprint_ids(logos[:1], cfg)[0].values()) == ['LOGO']
custom = dict(cfg, aliases={'LOGO': 'art'}, fixed=['art'], permanent=['art'])
assert footprint_ids(logos, custom)[1:] == (['art_1','art_2','art_3'],)*2
for items, config in [(logos + logos[:1], cfg), (all_parts, dict(cfg, aliases={'J1': 'LOGO_1'}))]:
    try:
        footprint_ids(items, config)
    except ValueError:
        continue
    raise AssertionError('ambiguous identity was accepted')

with tempfile.TemporaryDirectory() as temp:
    full = roundtrip(src, Path(temp)/'full.kicad_pcb')
    # Exercise the actual isolated @plan export without changing the run.
    sandbox = Path(temp)
    for name in ('case.json', 'frames.json'):
        shutil.copyfile(name, sandbox/name)
    shutil.copytree('input', sandbox/'input')
    (sandbox/'plan.json').write_text(json.dumps(dict(anchor=t['fixed'], roles={})), encoding='utf-8')
    adapter = Path('../../adapter/role_pcb.py').resolve()
    subprocess.run([sys.executable, '-B', str(adapter), '@plan', temp],
                   cwd=temp, check=True, stdout=subprocess.DEVNULL)
    subset = snapshot(p.LoadBoard(str(sandbox/'board.kicad_pcb')))
    assert subset == {k:full[k] for k in fixed}
    assert all(t['permanent'][k]['uuid'] == full[k][0] for k in permanent)
print(json.dumps(dict(parts=len(full), fixed_subset=len(subset), original=spec['inputs'],
                      permanent={k:full[k] for k in permanent}, roundtrip=True,
                      reversed_order=True, single=True, alias=True, conflicts_rejected=2)))
