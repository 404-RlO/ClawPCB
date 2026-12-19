"""Run at the blind case root using KiCad Python. Agents supply every position and decision."""
from pathlib import Path
import hashlib,json,math,re,runpy,sys,itertools
if __package__:
 from .common import D,load,save,sha,need,circuit
else:
 from common import D,load,save,sha,need,circuit
from typing import NamedTuple

class LayoutRules(NamedTuple):
 basis: str
 field: str
 extras: tuple
 exact_pages: bool
 def context(self):
  return dict(spec=sha(Path('strategy.json')),input=sha(Path('input/task.json')),**{self.field:sha(Path(self.basis))})

DEFAULT=LayoutRules('brief.md','rules',('silk','value_silk'),True)
DRAW=D/'draw.py'
CHECKS=('assembly','critical','power','return','decoupling','routing')
def texts(obj,keys):
 for k in keys:need(isinstance(obj.get(k),str) and obj[k].strip(),f'missing {k}')
def key(poses):
 return {r:(round(x*1e6),round(y*1e6),round(a%360,5)%360,side) for r,x,y,a,side in poses}
def validate(t,s,c,rules=DEFAULT):
 refs={a['ref'] for a in t['parts'] if not a['locked']}
 anchors=s['anchors']
 need(anchors and len(set(anchors))==len(anchors) and set(anchors)<=refs,'use distinct movable anchors')
 need(len(anchors)>=min(2,len(refs)),'include multiple functional anchors')
 texts(s,['constraints','priorities'])
 texts(c,['concept','zones','layers','channels'])
 poses=c['place']
 need(set(c)-set(rules.extras)=={'concept','zones','layers','channels','place'},'placement only, no copper')
 need(len(poses)==len(anchors) and set(key(poses))==set(anchors),'same complete anchor set required')
 for r,x,y,a,f in poses:need(f in ['F','B'] and all(type(q) in (int,float) and math.isfinite(q) for q in (x,y,a)),r)
 need(all(r in set(anchors) for r in s.get('primary',[])) and s.get('primary'),'identify the anchors controlling the overall layout')
 need(s['pairs'] or s.get('noPairsReason','').strip(),'declare electrical paths or explain absence')
def different(t,a,b,primary):
 # Reject a shared translation or trivial retyping. No automatic layout ranking.
 A,B=key(a['place']),key(b['place'])
 need(A.keys()==B.keys(),'anchors')
 if any(A[r][3]!=B[r][3] or abs((A[r][2]-B[r][2]+180)%360-180)>=30 for r in primary):return True
 x,y,X,Y=t['board_edges_bbox_mm'];epsilon=max(0.1,0.02*min(X-x,Y-y))*1e6
 shifts=[(B[r][0]-p[0],B[r][1]-p[1]) for r,p in A.items()]
 if not any(math.dist(A[r][:2],B[r][:2])>=epsilon for r in primary):return False
 if len(A)==1:return math.hypot(*shifts[0])>=epsilon
 return any(math.dist(u,v)>=epsilon for u,v in itertools.combinations(shifts,2))
def pair_metrics(spec,pads,active):
 results=[]
 for a,b in spec['pairs']:
  def pad(endpoint):
   ref,pin=endpoint.rsplit('.',1)
   need(ref in active,'unplaced endpoint '+endpoint)
   matches=[v for v in pads[ref] if v[0]==pin]
   need(matches and len({v[1] for v in matches})==1,'unknown or ambiguous pad '+endpoint)
   return matches
  A,B=pad(a),pad(b)
  need(a!=b and A[0][1] and A[0][1]==B[0][1],'expected same-net endpoints')
  ds=[math.dist(u[2:4],v[2:4]) for u in A for v in B]
  results.append([a,b,A[0][1],round(min(ds),3),round(max(ds),3),any(set(u[-1])&set(v[-1]) for u in A for v in B)])
 return results
def verify(path,files):
 for n,h in files.items():need((path/n).is_file() and sha(path/n)==h,'changed '+str(path/n))
def transcribe(tag,names):
 need(__debug__,'do not disable checks')
 sys.argv=[str(DRAW),tag,*names]
 runpy.run_path(str(DRAW),run_name='__main__')
def outside(path,active):
 import pcbnew as p
 b=p.LoadBoard(str(path.resolve()));poly=p.SHAPE_POLY_SET()
 need(b.GetBoardPolygonOutlines(poly,False),'invalid outline')
 return sorted(f.GetReference()+'.'+a.GetNumber() for f in b.GetFootprints() if f.GetReference() in active for a in f.Pads() if a.GetNetname() and not poly.Contains(a.GetPosition()))
def name(n):
 need(isinstance(n,str) and re.fullmatch('[a-z][a-z0-9_-]{0,23}',n),'invalid option name')
 return Path('layout')/n
def preview(t,s,n,rules=DEFAULT):
 circuit(Path.cwd(),t,s,exact_pages=rules.exact_pages)
 need(not Path('selected.json').exists(),'already selected')
 need(not n in ('lead','a','b','c','d','decision','strategy','best','selected','optimize','public'),'use another name')
 d=name(n);c=load(Path(n+'.json'));validate(t,s,c,rules)
 d.mkdir(parents=True)
 save(d/'idea.json',c);save(d/'anchors.json',{k:c[k] for k in ('place',*rules.extras) if k in c})
 save(d/'context.json',rules.context())
 out=Path('view_'+n);transcribe(out.name,[str(d/'anchors.json')])
 active=set(s['anchors'])|{a['ref'] for a in t['parts'] if a['locked']}
 m=pair_metrics(s,load(out/'pads.json'),active)
 bad=outside(out/'draft.kicad_pcb',active)
 reports=[load(out/(phase+'.json')) for phase in ('refill','reopen')]
 errors=[sum(q['severity']=='error' for q in v['violations']) for v in reports]
 parity=[len(v['schematic_parity']) for v in reports]
 blank=[load(Path('empty')/(phase+'.json')) for phase in ('refill','reopen')]
 from collections import Counter
 def issues(report):
  return Counter((x.get('type'),x.get('description'),x.get('severity')) for x in report['schematic_parity'])
 new=[sum((issues(v)-issues(b)).values()) for v,b in zip(reports,blank)]
 save(d/'metrics.json',dict(pairs=m,outside=bad,errors=errors,parity=parity,newParity=new,
    eligible=not bad and not any(errors+new),front=str(out/'F.svg'),back=str(out/'B.svg')))
 save(d/'record.json',{str(f):sha(f) for f in [*d.glob('*.json'),out/'receipt.json']})
 print(n,load(d/'metrics.json'))
def options(t,s,rules=DEFAULT):
 result={}
 verify(Path('empty'),load(Path('empty/receipt.json'))['hashes'])
 for p in sorted(Path('layout').glob('*/record.json')):
  n=p.parent.name;d=name(n);out=Path('view_'+n)
  verify(Path(),load(p));verify(out,load(out/'receipt.json')['hashes'])
  record=load(d/'context.json')
  need(record==rules.context(),'inconsistent basis')
  c=load(d/'idea.json');validate(t,s,c,rules)
  need(c['place']==load(out/'modules/anchors.json')['place'],'render mismatch')
  result[n]=(c,load(d/'metrics.json'))
 return result
def choose(t,s,opts,decision):
 texts(decision,['reason','tradeoff','fallback'])
 chosen=decision['winner'];reviews=decision['reviews']
 need(set(opts)==set(reviews) and chosen in opts,'review every preview')
 eligible=[]
 for n,(c,m) in opts.items():
  v=reviews[n];texts(v,CHECKS)
  need(v['viewed'] is True and type(v['feasible'])==bool,'review both faces and feasibility')
  if v['feasible'] and m['eligible']:eligible.append(n)
 need(chosen in eligible,'winner failed checks')
 need(any(other!=chosen and different(t,opts[chosen][0],opts[other][0],s['primary']) and opts[other][0]['concept'].strip()!=opts[chosen][0]['concept'].strip() for other in eligible),'need another distinct feasible layout')
 return opts[chosen][0]['place']
def selection(t,s,rules=DEFAULT):
 opts=options(t,s,rules);decision=load(Path('decision.json'))
 return dict(winner=decision['winner'],place=choose(t,s,opts,decision),decision=sha(Path('decision.json')),
  blank=sha(Path('empty/receipt.json')),candidates={n:sha(name(n)/'record.json') for n in opts})
def check_positions(places,modules,complete):
 anchors=key(places);seen=set()
 for m in modules:
  for row in m.get('place',[]):
   r=row[0]
   if r in anchors:
    need(len(row)==5 and r not in seen and key([row])[r]==anchors[r],'selected anchor changed: '+r)
    seen.add(r)
 if complete:need(seen==set(anchors),'missing anchor')
def checkcase(path,rules=DEFAULT):
 import os
 prev=Path.cwd()
 try:
  os.chdir(path)
  t=load(Path('input/task.json'));s=load(Path('strategy.json'))
  circuit(Path.cwd(),t,s,exact_pages=rules.exact_pages)
  v=selection(t,s,rules)
  need(v==load(Path('selected.json')),'decision changed')
  check_positions(v['place'],[load(f) for f in Path('R0/modules').glob('*.json')],True)
 finally:os.chdir(prev)
def main(op,*args,rules=DEFAULT):
 t=load(Path('input/task.json'))
 if op=='blank':
  need(not args,'blank without modules')
  return transcribe('empty',[])
 s=load(Path('strategy.json'))
 if op=='preview':
  need(Path('empty/receipt.json').exists(),'view blank first')
  return preview(t,s,*args,rules=rules)
 if op=='list':
  for n,(c,m) in options(t,s,rules).items():print(n,c['concept'],m)
  return
 v=selection(t,s,rules)
 if op=='choose':
  save(Path('selected.json'),v);print('selected',v['winner']);return
 need(op=='draw' and load(Path('selected.json'))==v,'choose a layout first')
 tag,*files=args
 if tag=='R0' or not (Path('R0')/'receipt.json').exists():
  check_positions(v['place'],[load(Path(f)) for f in files],tag=='R0')
 return transcribe(tag,files)
if __name__=='__main__':main(*sys.argv[1:])
