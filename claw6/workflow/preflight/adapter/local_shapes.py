"""Footprint-internal polygons and fixed mechanical parts. Extract each orientation directly to respect KiCad circle tessellation."""
from board import *
t=task()
def extract(rot):
 b=load()
 lib={};pads={}
 for name,f in labels(b):
  if name in t['permanent']:
   org=(0,0)
  else:
   f.SetOrientationDegrees(t['parts'][name]['base_deg']+rot)
   f.SetPosition(p.VECTOR2I())
   org=[(-1 if rot else 1)*v for v in t['parts'][name]['origin_shift']]
  if name not in t['permanent']:
   pads[name]={}
   for a in f.Pads():
    if not (a.IsOnLayer(p.F_Cu) or a.IsOnLayer(p.B_Cu) or a.GetDrillSize().x):continue
    n=a.GetNumber();k=n;i=1
    while k in pads[name]:
     i+=1;k=n+'_'+str(i)
    poly=a.GetEffectivePolygon(p.F_Cu if a.IsOnLayer(p.F_Cu) else p.B_Cu)
    pads[name][k]=[[clean([x-u for x,u in zip(vec(v),org)]) for v in poly.COutline(j).CPoints()] for j in range(poly.OutlineCount())]
    assert pads[name][k],(name,k)
   assert set(pads[name])==set(t['parts'][name]['pad_layers'])
  f.BuildCourtyardCaches()
  for label,layer in [('F',p.F_CrtYd),('B',p.B_CrtYd)]:
   cy=f.GetCourtyard(layer)
   def point(v):
    if name in t['permanent']:return xy(v)
    return clean([a-s for a,s in zip(vec(v),org)])
   if cy.OutlineCount():
    lib.setdefault(label,{})[name]=[[point(v) for v in cy.COutline(i).CPoints()] for i in range(cy.OutlineCount())]
 Path('pad-polys'+('-180' if rot else '')+'.json').write_text(json.dumps(pads,separators=(',',':')))
 return lib
for rot in [0,180]:
 Path('local-courts'+('-180' if rot else '')+'.json').write_text(json.dumps(extract(rot),indent=1))
