"""Extract final perimeter after lead selected anchors with Edge.Cuts."""
from board import *
t=json.loads(Path('input/task.json').read_text(encoding='utf8'))
plan=json.loads(Path('plan.json').read_text(encoding='utf-8-sig'))
cuts=[r for r,v in t['parts'].items() if v['cuts']]
assert set(cuts)<=set(plan['anchor']),('assign cutting footprints to lead',cuts)
assert not Path('dispatch.json').exists()
profile=outline({r:(t['parts'][r],plan['anchor'][r]) for r in cuts})
Path('input/profile.json').write_text(json.dumps(profile))
