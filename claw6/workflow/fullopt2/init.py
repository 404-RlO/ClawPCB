"""Controller only. Explicit initialization, never starts agents."""
from learn import *
def init(name,ids):
 need(re.fullmatch('[a-z][a-z0-9_-]{1,38}',name) and ids and len(set(ids))==len(ids),'new run name and unique IDs')
 publish(True)
 command('node','workflow/fullv1/next.cjs',*ids)
 manifest=ROOT/'benchmarks/fullpcb-v1'
 command(sys.executable,'-B',str(manifest/'tools/bench.py'),'verify')
 seen=set()
 for f in RUN.glob('*/batch.json'):
  v=load(f)
  if v.get('version')=='fullopt2':
   for a in v['cases']:seen.update((a['id'],a['sha']))
 cases=[]
 for i in ids:
  v=next((r for r in load(manifest/'manifest.json')['cases'] if r['id']==i and r['split']=='dev'),None)
  need(v and i not in seen and v['sha256'] not in seen,'repeated or reserved board')
  seen.update((i,v['sha256']))
  cases.append(dict(id=i,sha=v['sha256'],mode='F',layers=v['layers'],split='dev',tier=v['tier'],level=v['level']))
 source=load(LIB/'observations.json')
 rec=load(sorted((RUN/'_learning/fullmain').glob('*.json'))[-1])
 frozen=load(RUN/'fullstudy02/batch.json')
 lock={**frozen['lock'],**{str(f.relative_to(ROOT)):sha(f) for f in [*D.glob('*.py'),D/'brief.md',LIB/'observations.json',ROOT/'workflow/fullopt1/seal.py']}}
 out=RUN/name;out.mkdir()
 batch=dict(version='fullopt2',limit=None,stale=2,minutes=60,cases=cases,criteria=frozen['criteria'],lock=lock,pool=rec['next'],counts=source['counts'],prompts={})
 for s in cases:
  i=s['id'];d=out/i
  command(sys.executable,'-B',str(manifest/'tools/bench.py'),'export',i,str(d/'input'))
  (d/'feedback').mkdir()
  base=command('node','-e',"const p=require('./workflow/iterate/policy.cjs');process.stdout.write(p.advice(JSON.parse(process.argv[1]),JSON.parse(process.argv[2])))",json.dumps(rec['next'],separators=(',',':')),json.dumps(s,separators=(',',':')))
  tips=select(load(d/'input/task.json'),source['counts'])
  save(d/'experience.md',base+'## 布局候选检查建议（同题观察，未验证泛化）\n'+'\n'.join('- '+x for x in tips)+'\n')
  (d/'brief.md').write_bytes((D/'brief.md').read_bytes())
  batch['prompts'][i]=sha(d/'experience.md')
 save(out/'batch.json',batch)
if __name__=='__main__':init(sys.argv[1],sys.argv[2:])
