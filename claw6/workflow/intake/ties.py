"""Annotate CAM mixed-net groups with exact two-terminal KiCad net-tie candidates.
Do not waive or alter any result. Run under KiCad Python in the case work directory."""
import sys,json,hashlib,os
from pathlib import Path
sys.path.insert(0,str(Path('../../adapter').resolve()))
os.environ.setdefault('CLAW5_HOME',str(Path.cwd().parents[4]/'claw5'))
from board import load,labels,p,sha
def get(f):return json.loads(Path(f).read_text(encoding='utf-8-sig'))
score=get('score.json');dest=Path(score['tag'])
path=dest/'candidate/board.kicad_pcb'
assert score['pcb']==sha(path)
assert score['cam']['sha256']==sha(dest/'cam/cam.json')
assert score['cam']['shorts']==get(dest/'cam/cam.json')['shorts']
def inventory(b):
 out={}
 for ref,f in labels(b):
  if not f.IsNetTie():continue
  pads=[a for a in f.Pads() if a.GetNetname()]
  nets=sorted({a.GetNetname() for a in pads})
  layers=sorted([b.GetLayerName(d.GetLayer()) for d in f.GraphicalItems() if d.GetLayer() in (p.F_Cu,p.B_Cu)])
  out[ref]=dict(footprint=str(f.GetFPID().GetLibItemName()),nets=nets,pads=len(pads),copper_drawings=layers)
 return out
original=inventory(load());actual=inventory(p.LoadBoard(str(path.resolve())))
assert original==actual
tags=[dict(nets=n,candidates=[r for r,q in original.items() if q['pads']==2 and q['nets']==sorted(n) and q['copper_drawings']]) for n in score['cam']['shorts']]
print(json.dumps(dict(pcb=score['pcb'],ties=actual,groups=tags,waived=False),indent=2))
