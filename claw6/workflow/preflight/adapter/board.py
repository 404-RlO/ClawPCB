"""K development board I/O only: fixed physical references, local mil frames selected by lead, no design search."""
from read import *
import collections

pro=json.loads((case/'board.kicad_pro').read_text(encoding='utf-8-sig'))
rules=pro['board']['design_settings']['rules']
default=next((v for v in pro.get('net_settings',{}).get('classes',[]) if v['name']=='Default'),{})
def mil(n):return round(n/.0254,6)
via,drill=cfg.get('via_mil',[24,12])
trace=max(8,mil(rules.get('min_track_width',0)))
gap=max(8,mil(max(rules.get('min_clearance',0),default.get('clearance',0))))
assert via>drill>0 and via*.0254+1e-9>=rules.get('min_via_diameter',0) and drill*.0254+1e-9>=rules.get('min_through_hole_diameter',0),'check case.via_mil'
def u(q):return p.VECTOR2I(round(q[0]*25400),round(q[1]*25400))
def absolute(q):return origin+u(q)
def position(f):return xy(f.GetPosition())
def clean(q):return [round(v,4) for v in q]
def task():
 b=load(); angle=json.loads(Path('frames.json').read_text(encoding='utf-8-sig'))
 t=dict(name=cfg['name'],unit='mil',origin_mm=cfg['origin_mm'],size_mil=cfg['size_mil'],id=cfg['case']+'R',layers=2,mode='derived',parts={},fixed={},zones=[],permanent={},source=spec['inputs'],angles=angle,limits=dict(via=via,drill=drill,trace=trace,clearance=gap,edge=mil(rules.get('min_copper_edge_clearance',0))))
 for r,f in labels(b):
  if r not in fixed:
   assert not f.IsLocked()
   f.SetOrientationDegrees(angle.get(r,0));f.SetPosition(p.VECTOR2I())
  pads=list(f.Pads())
  if r in permanent:
   t['permanent'][r]=dict(uuid=f.m_Uuid.AsString(),center=position(f),value=f.GetValue(),net=pads[0].GetNetname() if pads else None,pad=vec(pads[0].GetSize()) if pads else None)
   continue
  if not pads:raise ValueError(f"{r}: padless footprint must be fixed and permanent")
  coords=[vec(a.GetPosition()-f.GetPosition()) for a in pads]
  shift=clean([(min(c[i] for c in coords)+max(c[i] for c in coords))/2 for i in range(2)])
  if r in fixed:t['fixed'][r]=clean([a+b for a,b in zip(position(f),shift)]+[0])
  d=t['parts'][r]=dict(paste_only=0,original=key(f),value=f.GetValue(),footprint=str(f.GetFPID().GetLibItemName()),origin_shift=shift,base_deg=f.GetOrientationDegrees(),back=f.IsFlipped(),pad_layers={},types={},cuts=any(x.GetLayer()==p.Edge_Cuts for x in f.GraphicalItems()),pads=[])
  keys=collections.Counter()
  for a,(x,y) in zip(pads,coords):
   if not a.IsOnLayer(p.F_Cu) and not a.IsOnLayer(p.B_Cu) and not a.GetDrillSize().x:
    assert not a.GetNetname();d['paste_only']+=1;continue
   k=a.GetNumber();keys[k]+=1
   pin=(k if keys[k]==1 else k+'_'+str(keys[k]))
   assert pin not in d['pad_layers'],(r,pin)
   front,back=a.IsOnLayer(p.F_Cu),a.IsOnLayer(p.B_Cu)
   assert front or back or not a.GetNetname()
   assert not (front and back and a.GetNetname() and a.GetAttribute()!=p.PAD_ATTRIB_PTH),'disjoint multilayer pad'
   d['pad_layers'][pin]=0 if front==back else 1 if front else 2
   d['types'][pin]=int(a.GetAttribute())
   d['pads'].append([pin,a.GetNetname(),*clean([x-shift[0],y-shift[1]]),int(a.GetOrientationDegrees())%180,vec(a.GetDrillSize())[0],['PAD',*vec(a.GetSize())]])
 assert len(t['parts'])+len(t['permanent'])==spec['parts'] and set(fixed)==set(t['permanent'])|set(t['fixed'])
 def zone(z,owner):
  return dict(owner=owner,layers=[i for i,l in enumerate([p.F_Cu,p.B_Cu],1) if z.IsOnLayer(l)],net=z.GetNetname(),keepout=z.GetIsRuleArea(),tracks=z.GetDoNotAllowTracks(),vias=z.GetDoNotAllowVias(),bodies=z.GetDoNotAllowFootprints(),polygon=[xy(v) for v in z.Outline().COutline(0).CPoints()])
 for z in b.Zones():t['zones'].append(zone(z,None))
 for r,f in labels(b):
  for z in f.Zones():
   assert r in fixed,'unsupported zone in movable footprint'
   t['zones'].append(zone(z,r))
 t['outline']=outline({})
 return t

def outline(anchors):
 # Exclude unplaced footprint cuts. Their source placement must not become a hint.
 b=load()
 for ref,f in list(labels(b)):
  if ref in fixed:continue
  if ref not in anchors:
   for item in f.GraphicalItems():
    if item.GetLayer()==p.Edge_Cuts:item.SetLayer(p.Dwgs_User)
   continue
  q,pose=anchors[ref]
  x,y,a=pose
  f.SetOrientationDegrees(q['base_deg']+a)
  f.SetPosition(absolute([z-(-1 if a else 1)*v for z,v in zip([x,y],q['origin_shift'])]))
 poly=p.SHAPE_POLY_SET()
 assert b.GetBoardPolygonOutlines(poly,False) and poly.OutlineCount(),'invalid board profile'
 ring=lambda c:[xy(v) for v in c.CPoints()]
 return [[ring(poly.COutline(i)),*[ring(poly.CHole(i,j)) for j in range(poly.HoleCount(i))]] for i in range(poly.OutlineCount())]

if __name__=='__main__':
 assert not Path('dispatch.json').exists()
 t=task()
 Path('input/task.json').write_text(json.dumps(t,indent=1,ensure_ascii=False),encoding='utf8')
 print(t['fixed'])
 print(len(t['parts']),sum(len(d['pads']) for d in t['parts'].values()))
