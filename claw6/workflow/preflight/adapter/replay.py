"""Native conversion and exact comparison only. The frozen geometry contains every pose and path."""
from board import *
import shutil
from collections import Counter
src=Path('first').resolve()
def get(name):return json.loads((src/name).read_text(encoding='utf-8-sig'))
meta=get('submission.json');t=get('input/task.json');g=get('geometry.json')
assert sha(src/'geometry.json')==meta['geometry'] and t==json.loads(json.dumps(task()))
def check(b):
 orig=load()
 assert b.GetCopperLayerCount()==2
 def zones(b):
  all_zones=list(b.Zones())+[z for f in b.GetFootprints() for z in f.Zones()]
  return sorted((z.GetNetname(),z.IsOnLayer(p.F_Cu),z.IsOnLayer(p.B_Cu),int(z.GetIsRuleArea()),z.GetDoNotAllowTracks(),z.GetDoNotAllowVias(),[xy(v) for v in z.Outline().COutline(0).CPoints()]) for z in all_zones)
 assert zones(orig)==zones(b)
 def outline(b):return sorted((vec(d.GetStart()),vec(d.GetEnd())) for d in b.GetDrawings() if d.GetLayer()==p.Edge_Cuts)
 assert outline(orig)==outline(b)
 def inv(b):
  return Counter((key(f),str(f.GetFPID().GetLibItemName()),f.GetValue(),f.GetLayer(),a.GetNumber(),a.GetNetname(),vec(a.GetSize()),vec(a.GetDrillSize()),a.GetShape(),int(a.GetAttribute()),a.IsOnLayer(p.F_Cu),a.IsOnLayer(p.B_Cu)) for f in b.GetFootprints() for a in f.Pads())
 assert inv(b)==inv(orig)
 assert len(list(b.GetFootprints()))==len(list(orig.GetFootprints()))==spec['parts']
 def locked(b):
  return sorted((k,f.m_Uuid.AsString(),f.GetValue(),key(f),f.GetLayer(),f.IsLocked(),position(f),f.GetOrientationDegrees()) for k,f in labels(b) if k in fixed)
 assert locked(orig)==locked(b)
 probes=[];poses={};count=0
 for r,f in labels(b):
  if r in t['permanent'] and not list(f.Pads()):continue
  if r in t['permanent']:
   a=next(iter(f.Pads()));q=xy(a.GetPosition())
   name=r
   assert tuple(t['permanent'][r]['center'])==q
   if a.GetNetname():probes.append([name+'.1',a.GetNetname(),*vec_mm(a.GetPosition()),int(not a.IsOnLayer(p.F_Cu))])
   continue
  d=t['parts'][r];x,y,deg=g['place'][r];sign=-1 if deg else 1
  center=clean([a+sign*v for a,v in zip(position(f),d['origin_shift'])])
  assert max(abs(v-o) for v,o in zip(center,[x,y]))<0.001 and abs((f.GetOrientationDegrees()-d['base_deg']-deg+180)%360-180)<0.001
  poses[r]=[*center,deg]
  ppm=list(d['pads'])
  for a in f.Pads():
   if not a.IsOnLayer(p.F_Cu) and not a.IsOnLayer(p.B_Cu) and not a.GetDrillSize().x:
    assert not a.GetNetname();continue
   q=xy(a.GetPosition())
   matches=[e for e in ppm if e[0].split('_')[0]==a.GetNumber() and e[1]==a.GetNetname() and abs(q[0]-x-sign*e[2])<.001 and abs(q[1]-y-sign*e[3])<.001]
   assert len(matches)==1,(r,a.GetNumber(),q);e=matches[0];ppm.remove(e)
   front,back=a.IsOnLayer(p.F_Cu),a.IsOnLayer(p.B_Cu)
   layer=0 if front==back else 1 if front else 2
   assert d['types'][e[0]]==int(a.GetAttribute()) and layer==d['pad_layers'][e[0]]
   if not a.GetNetname():continue  # Still checked in inventory, pose, DRC and CAM geometry
   assert front or back
   probes.append([r+'.'+e[0],a.GetNetname(),*vec_mm(a.GetPosition()),int(not front)])
  assert not ppm
 assert len(probes)==sum(1 for f in orig.GetFootprints() for a in f.Pads() if a.GetNetname())
 def norm(v):return v.x,v.y
 expected=Counter((n,l,round(w*25400),*sorted([norm(absolute(a)),norm(absolute(z))])) for n,l,w,*pts in g['routes'] for a,z in zip(pts,pts[1:]))
 vias=Counter((n,norm(absolute((x,y)))) for n,x,y in g['vias'])
 for a in b.GetTracks():
  if isinstance(a,p.PCB_VIA):
   assert a.GetDrillValue()==round(drill*25400) and a.GetWidth(p.F_Cu)==round(via*25400) and a.GetWidth(p.B_Cu)==round(via*25400)
   vias[a.GetNetname(),norm(a.GetPosition())]-=1
  else:
   expected[(a.GetNetname(),{p.F_Cu:1,p.B_Cu:2}[a.GetLayer()],a.GetWidth(),*sorted([norm(a.GetStart()),norm(a.GetEnd())]))]-=1
 assert not any(expected.values()) and not any(vias.values())
 return dict(expected_pth=sum(a.GetAttribute()==p.PAD_ATTRIB_PTH for f in b.GetFootprints() for a in f.Pads())+len(g['vias']),probes=probes,poses=poses,outline=True,locked=True,netlist=True,zones=True,tracks=True)
def vec_mm(v):return v.x/1e6,v.y/1e6
def cvt():
 b=load()
 for r,f in labels(b):
  if r in fixed:continue
  d=t['parts'][r];x,y,deg=g['place'][r];sign=-1 if deg else 1
  f.SetOrientationDegrees(d['base_deg']+deg)
  f.SetPosition(absolute([q-sign*u for q,u in zip([x,y],d['origin_shift'])]))
 for n,l,w,*pts in g['routes']:
  for a,z in zip(pts,pts[1:]):
   v=p.PCB_TRACK(b);v.SetLayer(p.F_Cu if l==1 else p.B_Cu);v.SetWidth(round(w*25400))
   v.SetStart(absolute(a));v.SetEnd(absolute(z));v.SetNet(b.FindNet(n));b.Add(v)
 for n,x,y in g['vias']:
  v=p.PCB_VIA(b);v.SetLayerPair(p.F_Cu,p.B_Cu);v.SetWidth(round(via*25400));v.SetDrill(round(drill*25400));v.SetPosition(absolute((x,y)));v.SetNet(b.FindNet(n));b.Add(v)
 check(b);return b
if __name__=='__main__':
 if sys.argv[1]=='convert':
  b=cvt();dest=src/'board.kicad_pcb'
  assert not dest.exists()
  assert p.SaveBoard(str(dest),b)
  shutil.copyfile(case/'board.kicad_pro',src/'board.kicad_pro')
  check(p.LoadBoard(str(dest)))
  (src/'source.json').write_text(json.dumps(dict(inputs=t['source'],geometry=meta['geometry'],pcb=sha(dest),pro=sha(src/'board.kicad_pro')),indent=2))
  print('verified',sha(dest))
 else:
  root=Path(sys.argv[1]).resolve();candidate=root/'candidate'/'board.kicad_pcb'
  b=p.LoadBoard(str(candidate));v=check(b)
  sys.path.insert(0,str(base/'evaluator'))
  import native
  native.p=p
  m=native.routing_metrics(b)
  v['pcb']=sha(candidate)
  (root/'verified.json').write_text(json.dumps(v,indent=2))
  (root/'connectivity.json').write_text(json.dumps(m,indent=2))
  print(m)
