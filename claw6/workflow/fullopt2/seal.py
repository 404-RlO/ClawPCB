"""Controller-only. Agent chooses best; require unchanged native evidence and refuse failed replacements."""
from grade import *
from datetime import datetime, timezone
batch=read(B/'batch.json')
ids=[s['id'] for s in batch['cases']]
def tags(d):
 seq=sorted((p.name for p in d.iterdir() if p.is_dir() and re.fullmatch(r'R\d+',p.name)),key=lambda n:int(n[1:]))
 assert seq==['R'+str(j) for j in range(len(seq))],seq
 return seq
def allowed(rows,tag):
 assert any(r['tag']==tag for r in rows)
 if any(r['pass'] for r in rows):assert next(r['pass'] for r in rows if r['tag']==tag),'failed candidate cannot displace a pass'
def decide(i,bind):
 d=B/i;s=next(s for s in batch['cases'] if s['id']==i);t=read(d/'input/task.json')
 for n in ['plan.md','handoff.md','stop.md','optimize.json','best.json','brief.md','experience.md']:
  bind(d/n)
 from layout import checkcase
 checkcase(d)
 if batch.get('training')=='schematic-first':
  bind(d/'.vision/lead/events.jsonl')
  bind(d/'independent.json')
 assert sha(d/'experience.md')==batch['prompts'][i]
 for n in ('decision.json','selected.json','strategy.json'):bind(d/n)
 for n in (d/'layout').glob('*/*'):
  if n.is_file():bind(n)
 for n in d.glob('view_*/receipt.json'):bind(n)
 assert sha(d/'brief.md')==sha(root/'workflow/fullopt2/brief.md')
 zipf=packs.packet(s)
 with zipfile.ZipFile(zipf) as z:
  for n in z.namelist():assert z.read(n)==(d/'input'/n).read_bytes(),(i,n)
 best=read(d/'best.json');opt=read(d/'optimize.json');seq=tags(d)
 assert best['reason'] and opt['target'] and opt['base'] in seq[:-1]
 assert [q['tag'] for q in best['rounds']]==seq
 res=[]
 for j,r in enumerate(seq):
  q=best['rounds'][j];a=d/r;w=B/'evaluation'/i/r
  assert q['base'] in (seq[:j] if j else [None]) and q['gain']
  bind(d/(r+'-review.md'));bind(a/'receipt.json')
  for n,h in read(a/'receipt.json')['hashes'].items():assert sha(a/n)==h,(i,r,n)
  for n in ['lead','a','b','c','d']:assert (a/'modules'/(n+'.json')).is_file()
  bind(d/'feedback'/(r+'.json'));v=read(w/'summary.json');fb=read(d/'feedback'/(r+'.json'))
  assert all(fb[k]==val for k,val in v.items())
  assert v['pre']['input']==s['sha'] and sha(a/'draft.kicad_pcb')==v['pre']['candidate']
  assert v['pre']['checked_board']==sha(a/'project'/t['pcb'])==sha(w/'grade/candidate/board.kicad_pcb')==read(w/'grade/verified.json')['pcb'],(i,r)
  if v['cam']:assert v['cam']['source']==v['pre']['checked_board']
  for sub in [w,B/'diagnostic'/i/r]:
   for x in sub.rglob('*'):
    if x.is_file():bind(x)
  ok=v['automatic'] and q['mechanical'] is True and q['interface'] is True
  res.append(dict(tag=r,base=q['base'],mode=q['mode'],gain=q['gain'],automatic=v['automatic'],pcb=v['pre']['checked_board'],**{'pass':ok}))
 allowed(res,best['best'])
 if batch.get('training')=='schematic-first':
  review=read(d/'independent.json')
  retained=next(x for x in res if x['tag']==best['best'])
  assert review['pcb']==retained['pcb'] and review['auditor'].strip() and review['auditor']!=review['designer'] and review['designer'].strip()
  assert all(review[k].strip() for k in ('layout','power','return','mechanical','manufacturing','remaining'))
  assert best['stopReason'] in ('converged','blocked','time_budget','no_safe_gain')
  assert best['stopEvidence'].strip() and isinstance(best.get('lessons',{}),dict)
  if not retained['pass']:assert best['replanAssessment'].strip()
 first=next((x['tag'] for x in res if x['pass']),None)
 return dict(id=i,pack=s.get("pack",packs.ORIGINAL),tier=s["tier"],rounds=res,first=first,before=opt['base'],best=best['best'],reason=best['reason'],target=opt['target'],last=seq[-1],passed=bool(first))
def seal():
 assert ids and len(set(ids))==len(ids) and batch['limit'] is None
 for f,h in batch['lock'].items():assert sha(root/f)==h,f
 files={}
 def bind(f):files[f.relative_to(root).as_posix()]=sha(f)
 bind(B/'batch.json')
 for f in ['seal.py']:bind(Path(__file__).with_name(f))
 rows=[decide(i,bind) for i in ids]
 return dict(rows=rows,files=files,release=False)
def check():
 v=seal();save=B/'freeze.json'
 if not save.exists():write(save,dict(at=datetime.now(timezone.utc).isoformat(),**v))
 stored=read(save);assert v['files']==stored['files'] and stored['rows']==v['rows']
 for x in v['rows']:
  d=B/'best'/x['id'];w=B/x['id']/x['best'];pcb=read(B/x['id']/'input/task.json')['pcb']
  if not d.exists():shutil.copytree(w/'project',d)
  assert sha(d/pcb)==sha(w/'project'/pcb)
  for n in (w/'project').rglob('*'):
   if n.suffix in ('.kicad_sch','.kicad_pcb','.kicad_pro','.kicad_dru'):assert sha(n)==sha(d/n.relative_to(w/'project'))
 if batch.get('training')=='schematic-first':
  from global_skill import publish_bank
  publish_bank(B,batch,v['rows'])
 print('AUDIT PASS',len(v['files']),'files',[(x['id'],x['first'],x['before'],x['best'],x['last']) for x in v['rows']])
if __name__=='__main__':
 if sys.argv[1:]==['test']:
  import tempfile
  with tempfile.TemporaryDirectory(dir=B) as tmp:
   for n in range(107):(Path(tmp)/('R'+str(n))).mkdir()
   assert tags(Path(tmp))[-1]=='R106'
  r=[{'tag':'R5','pass':True},{'tag':'R6','pass':False},{'tag':'R7','pass':True}]
  allowed(r,'R5');allowed(r,'R7')
  try:allowed(r,'R6')
  except AssertionError:print('PASS numeric sequence through R106; regression rejected')
  else:raise AssertionError('accepted failed replacement')
 elif sys.argv[1:]:
  for i in sys.argv[1:]:
   x=decide(i,lambda f:sha(f));print(i,x['first'],x['best'],x['last'])
 else:check()
