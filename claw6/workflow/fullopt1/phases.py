from grade import *
import datetime as dt
from collections import Counter
usage=read(B/'usage.json')
assert len(usage['agents'])==31
byid={x['id']:x for x in usage['agents']};assert len(byid)==31
agents=usage['agents'];uid=next(x['id'] for x in agents if x['board']==None)
records={}
files={}
for d in (Path.home()/'.codex/sessions').glob('20??/??/??'):
 if d.as_posix()[-10:]<'2026/12/17':continue
 for f in d.glob('rollout-*.jsonl'):
  thread=f.stem[-36:]
  if thread in byid:files[thread]=f
def vec(v):return [sum(z) for z in zip([0]*4,*v)]
def stamp(f):return dt.datetime.fromtimestamp(f.stat().st_mtime,dt.timezone.utc).isoformat()
for x in read(B/'freeze.json')['rows']:
 i=x['id'];d=B/i;a=[a for a in agents if a['board']==i]
 lead=next(y for y in a if y['parent']==uid)
 assert len(a)==5 and len([y for y in a if y['parent']==lead['id']])==4
 assert all(y['end'] for y in a)
 thresholds={'postR0':stamp(d/'R0/receipt.json')}
 if int(x['last'][1:])>5:thresholds['over5']=stamp(d/'R5/receipt.json')
 if x['first']:thresholds['afterPass']=stamp(d/'feedback'/(x['first']+'.json'))
 result={}
 for key,cut in thresholds.items():
  spent=[]
  for y in a:
   base=[0]*4
   with files[y['id']].open(encoding='utf-8') as h:
    for l in h:
     if '"type":"token_count"' not in l:continue
     try:e=json.loads(l)
     except ValueError:continue
     if e['type']!='event_msg' or e['payload']['type']!='token_count':continue
     if e['timestamp']>=cut:break
     u=(e['payload'].get('info') or {}).get('total_token_usage')
     if u:base=[u[k] for k in usage['keys']]
   spent.append([v-w for v,w in zip(y['total'],base)])
  result[key]=vec(spent)
 records[i]=result
totals={k:vec([v[k] for v in records.values() if k in v]) for k in ['postR0','over5','afterPass']}
assert vec([x['total'] for x in agents])==usage['total']
assert all(sum(x['total'][j] for x in agents)==usage['total'][j] for j in range(4))
write(B/'phases.json',dict(perBoard=records,totals=totals))
print('31 threads OK',totals)

