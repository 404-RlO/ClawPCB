from pathlib import Path
import json,subprocess,sys,hashlib,datetime
root=Path(__file__).resolve().parents[2];D=root/'workflow/fullopt1';B=root/'runs/fullstudy02'
def read(f):return json.loads(f.read_text(encoding='utf-8-sig'))
def sha(f):return hashlib.sha256(f.read_bytes()).hexdigest()
prev=read(root/'runs/fullstudy01/batch.json')
assert [s['id'] for s in prev['cases']]==['K02','K10','K01','P096','P219','P181']
B.mkdir()
for s in prev['cases']:
 i=s['id'];dest=B/i;bench=root/'benchmarks/fullpcb-v1'
 assert sha(bench/('blind/dev/'+i+'.zip'))==s['sha']
 subprocess.run([sys.executable,'-B',bench/'tools/bench.py','export',i,dest/'input'],check=True)
 (dest/'brief.md').write_bytes((D/'brief.md').read_bytes())
 (dest/'feedback').mkdir()
subprocess.run(['node','-e',"""let p=require('./workflow/iterate/policy.cjs'),b=require('./runs/fullstudy01/batch.json');for(let s of b.cases)require('fs').writeFileSync('runs/fullstudy02/'+s.id+'/experience.md',p.advice(b.pool,s)||'没有同层数已验证的可迁移提示。',{flag:'wx'})"""],cwd=root,check=True)
for f,h in prev['lock'].items():assert sha(root/f)==h
batch=dict(version='fullopt1',mode='repeat',limit=None,stale=2,minutes=60,cases=prev['cases'],pool=prev['pool'],start='2026-12-17T05:16:07.114Z',created=datetime.datetime.now(datetime.timezone.utc).isoformat(),lock={**prev['lock'],**{str(f.relative_to(root)):sha(f) for f in D.iterdir() if f.is_file()}},criteria=prev['criteria'])
(B/'batch.json').write_text(json.dumps(batch,indent=2),encoding='utf8')

