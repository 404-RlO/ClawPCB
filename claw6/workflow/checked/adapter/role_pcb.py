"""Write only public anchors and this role's frozen coordinates to a disposable board for native DRC."""
from board import *
import shutil
def replay(b,g,t):
 for r,f in list(labels(b)):
  if r not in g['place'] and r not in t['permanent']:
   b.Remove(f);continue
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

 return b
if __name__=='__main__':
 role=sys.argv[1];dest=Path(sys.argv[2]).resolve()
 t=json.loads(Path('input/task.json').read_text(encoding='utf-8-sig'))
 plan=json.loads(Path('plan.json').read_text(encoding='utf-8-sig'))
 assert role in ['@plan','lead',*plan['roles']]
 g=dict(place={},routes=[],vias=[]) if role=='@plan' else json.loads(Path('modules',role+'.json').read_text(encoding='utf-8-sig'))
 assert set(g['place'])==set(plan['roles'].get(role,{}).get('refs',[]))
 if role not in ('@plan','lead'):
  public=json.loads(Path('public.json').read_text(encoding='utf-8-sig'))
  assert not public['place']
  for key in ('routes','vias'):g[key].extend(public[key])
 g['place']={**plan['anchor'],**g['place']}
 for k,v in t['fixed'].items():assert g['place'][k]==v
 assert spec['inputs']==t['source']
 b=replay(load(),g,t)
 assert len(list(b.GetFootprints()))==len(g['place'])+len(t['permanent'])
 assert p.SaveBoard(str(dest/'board.kicad_pcb'),b)
 shutil.copyfile(case/'board.kicad_pro',dest/'board.kicad_pro')

