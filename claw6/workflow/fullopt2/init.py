"""Controller only. Explicit initialization, never starts agents."""
from learn import *
import global_skill as skills
import packs, review_cache
def init(name,ids):
 need(re.fullmatch('[a-z][a-z0-9_-]{1,38}',name) and ids and len(set(ids))==len(ids),'new run name and unique IDs')
 publish(True)
 seen=set()
 for f in RUN.glob('*/batch.json'):
  v=load(f)
  if v.get('version')=='fullopt2':
   for a in v['cases']:seen.update((a['id'],a['sha']))
 cases=packs.select_cases(ids,seen)
 command('node','workflow/fullv1/next.cjs',*(s['id'] for s in cases if s['pack']==packs.ORIGINAL))
 sources={packs.directory(s) for s in cases}
 for manifest in sorted(sources):
  command(sys.executable,'-B',str(manifest/'tools/bench.py'),'verify')
 source=load(LIB/'observations.json')
 rec=load(sorted((RUN/'_learning/fullmain').glob('*.json'))[-1])
 frozen=load(RUN/'fullstudy02/batch.json')
 lock={**frozen['lock'],**{str(f.relative_to(ROOT)):sha(f) for f in [*D.glob('*.py'),D/'brief.md',LIB/'observations.json',ROOT/'workflow/fullopt1/seal.py']}}
 for manifest in sources:
  for f in (manifest/'manifest.json',manifest/'tools/bench.py',manifest/'tools/geometry.py'):
   lock[str(f.relative_to(ROOT))]=sha(f)
 inventory=packs.original_inventory()
 lock[str(inventory.relative_to(ROOT))]=sha(inventory)
 reviews,review_locks=review_cache.lookup(cases)
 review_cache.check_reference_air(reviews)
 lock.update(review_locks)
 for key,info in reviews.items():
  print(key,info.get('grade','?'),info.get('conclusion') or info.get('reason'))
 prior=skills.prior()
 out=RUN/name;out.mkdir()
 batch=dict(**prior,inputReviews=reviews,version='fullopt2',limit=None,stale=2,minutes=60,cases=cases,criteria=frozen['criteria'],lock=lock,pool=rec['next'],counts=source['counts'],prompts={})
 for s in cases:
  i=s['id'];d=out/i;manifest=packs.directory(s)
  command(sys.executable,'-B',str(manifest/'tools/bench.py'),'export',i,str(d/'input'))
  (d/'feedback').mkdir()
  t=load(d/'input/task.json')
  need(t['id']==i and t['layers']==s['layers'],'task mismatch')
  skills.source(d,t)
  save(d/'experience.md',skills.choose(t,source['counts'],prior['skillBank']))
  (d/'brief.md').write_bytes((D/'brief.md').read_bytes())
  batch['prompts'][i]=sha(d/'experience.md')
 save(out/'batch.json',batch)
if __name__=='__main__':init(sys.argv[1],sys.argv[2:])
