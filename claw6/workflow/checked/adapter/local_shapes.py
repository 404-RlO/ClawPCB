"""Footprint-internal polygons and fixed mechanical parts. Extract each orientation directly to respect KiCad circle tessellation."""
from board import *
t=task()
def extract(rot):
 b=load()
 lib={}
 for name,f in labels(b):
  if name in t['permanent']:
   org=(0,0)
  else:
   f.SetOrientationDegrees(t['parts'][name]['base_deg']+rot)
   f.SetPosition(p.VECTOR2I())
   org=[(-1 if rot else 1)*v for v in t['parts'][name]['origin_shift']]
  f.BuildCourtyardCaches()
  for label,layer in [('F',p.F_CrtYd),('B',p.B_CrtYd)]:
   cy=f.GetCourtyard(layer)
   def point(v):
    if name in t['permanent']:return xy(v)
    return clean([a-s for a,s in zip(vec(v),org)])
   if cy.OutlineCount():
    lib.setdefault(label,{})[name]=[[point(v) for v in cy.COutline(i).CPoints()] for i in range(cy.OutlineCount())]
 return lib
for rot in [0,180]:
 Path('local-courts'+('-180' if rot else '')+'.json').write_text(json.dumps(extract(rot),indent=1))

