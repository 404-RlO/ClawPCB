"""Diagnostic on the frozen candidate. Export the real front and back courtyards for independent overlap checks."""
from board import *
root=Path('grade01')
pcb=root/'candidate/board.kicad_pcb'
assert sha(pcb)==json.loads((root/'verified.json').read_text())['pcb']
b=p.LoadBoard(str(pcb.resolve()))
t=json.loads(Path('first/input/task.json').read_text())
shapes={}
for name,f in labels(b):
 if name in t['permanent']:
  name=next(j for j,o in t['permanent'].items() if tuple(o['center'])==position(f))
 f.BuildCourtyardCaches()
 for label,layer in [('F',p.F_CrtYd),('B',p.B_CrtYd)]:
  cy=f.GetCourtyard(layer)
  if cy.OutlineCount():
   shapes.setdefault(label,{})[name]=[[xy(v) for v in cy.COutline(i).CPoints()] for i in range(cy.OutlineCount())]
print({k:len(v) for k,v in shapes.items()})
Path('courtyards.json').write_text(json.dumps(shapes,indent=1))
