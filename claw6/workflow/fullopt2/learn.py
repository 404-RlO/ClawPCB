"""Extract transferable cautions only. No geometry, board names or prose in the prompt pool."""
import collections, hashlib, json, re, subprocess, sys
from pathlib import Path
D=Path(__file__).resolve().parent
ROOT=D.parents[1]
RUN=ROOT/'runs'
LIB=RUN/'_learning'/'layout-v1'
def load(f):return json.loads(f.read_text(encoding='utf-8-sig'))
def sha(f):return hashlib.sha256(f.read_bytes()).hexdigest()
def save(f,x):
 with f.open('x',encoding='utf8') as h:h.write(x if isinstance(x,str) else json.dumps(x,ensure_ascii=False,indent=2)+'\n')
def need(test,msg):
 if not test:raise ValueError(msg)
def command(*args):
 return subprocess.run(args,cwd=ROOT,check=True,stdout=subprocess.PIPE).stdout.decode('utf8')
ADVICE={
 'endpoints':'先比较关键源端和负载的引脚间距、出线方向及支路，再定接口面和主芯片角度。局部改线不能突破端点距离下界。',
 'reference':'对每对高速线分别指定信号层、邻层参考铜及跨缝返回路径。合板后按网复核，不能只看全板平均值。',
 'clearance':'给高密度扇出和穿孔预留双面净距，逐层检查背面器件、孔环及交接通道。',
 'via':'分别评估换层孔和接地孔。复核换层到返回孔距离和同网孔压盘，不按总孔数判优。',
 'bypass':'把各电源域的旁路电容和地端出口纳入布局比较。记录对应引脚，中心距仅作初筛。',
 'regression':'优化前封存可回退版本。改动铜区、过孔或接口后，重新核对已通过区域。',
 'cam':'原生与实铜结论不一致时保留失败和两份导出，不为匹配检查器改规则。'}
FAST=re.compile(r'CLK|SCK|USB[._]D|CAN[._]D|D[01][PN]$|MIPI|HDMI|ETHERNET',re.I)
def cap(q):return {(n,k):d for n,k,d,c in q['metrics']['nearestCap'] if re.search('VDD|3V3|5V|VCC|VIN|VBUS',n,re.I)}
def extract():
 command('node','workflow/fullv1/next.cjs')
 command('node','workflow/fullv1/close.cjs','audit')
 a,b=RUN/'fullstudy01',RUN/'fullstudy02'
 f,g=load(a/'freeze.json'),load(b/'freeze.json')
 ba,bb=load(a/'batch.json'),load(b/'batch.json')
 need(ba['cases']==bb['cases'] and ba['pool']==bb['pool'] and bb['mode']=='repeat','unpaired runs')
 for run,obj in [(a,f),(b,g)]:
  for n,h in obj['files'].items():
   p=ROOT/n
   need(p.resolve().is_relative_to(ROOT) and sha(p)==h,n)
  for n,h in load(run/'batch.json')['lock'].items():need(sha(ROOT/n)==h,n)
 rows=[];seen=set();digest={}
 for base in (a,b):
  for file in ['freeze.json','batch.json']:digest[str((base/file).relative_to(ROOT))]=sha(base/file)
 digest['learner']=sha(Path(__file__))
 for s in ba['cases']:
  i=s['id'];key=s['sha']
  need(s['split']=='dev' and key not in seen,'duplicate/reserved')
  seen.add(key)
  entry=next(x for x in g['rows'] if x['id']==i)
  orig=next(x for x in load(a/'final.json')['entries'] if x['id']==i)
  def summary(run,tag):
   p=run/'evaluation'/i/tag/'summary.json'
   need(str(p.relative_to(ROOT)) in f['files'] if run==a else p.relative_to(ROOT).as_posix() in g['files'],'not frozen')
   q=load(p);need(q['pre']['input']==key,'different input')
   return q
  old=summary(a,'R'+str(len(orig['measurements'])-1))
  trials=[summary(b,x['tag']) for x in entry['rounds']]
  first=summary(b,entry['before']);last=summary(b,entry['best'])
  signals={};allq=[old,*trials]
  if any(any('clearance' in k or 'crossing' in k for k in v['errors']) for v in allq):signals['clearance']='原生出现间距或交叉错误'
  if any(v['automatic'] and not w['automatic'] for v,w in zip(trials,trials[1:])):signals['regression']='已通过自动检查后又失败'
  if last['metrics']['vias']>first['metrics']['vias']:signals['via']='保留稿相较优化前增加过孔'
  def lengths(v):return {n:p[0] for n,p in v['metrics']['netMetrics'].items() if FAST.search(n)}
  p,q=lengths(old),lengths(first)
  change=sum(max(p[n],q[n])>=1.25*min(p[n],q[n])>0 for n in p.keys()&q.keys())
  if change:signals['endpoints']=f'两次独立设计有 {change} 条同名关键网的显式长度比达到 1.25'
  p,q=cap(old),cap(first)
  if any(abs(p[n]-q[n])>=0.5 for n in p.keys()&q.keys()):signals['bypass']='同一供电脚最近同网电容中心距变化至少 0.5 mm'
  def projection(tag):
   file=b/i/'feedback'/(tag+'.json')
   need(file.relative_to(ROOT).as_posix() in g['files'],'unbound feedback')
   fb=load(file)
   return {n:y/x for n,(x,y) in fb.get('projection',{}).get('traces',{}).items() if x>0 and FAST.search(n)}
  p,q=projection(entry['before']),projection(entry['best'])
  if any(abs(p[n]-q[n])>=0.1 for n in p.keys()&q.keys()):signals['reference']='优化前后存在关键网邻层接地投影变化至少 10 个百分点'
  if last['pre']['core_precheck'] and last['cam'] and last['cam']['shorts']:signals['cam']='预检通过但默认 CAM 报跨网'
  rows.append(dict(id=i,source=key,layers=s['layers'],before=entry['before'],best=entry['best'],attempts=len(trials),signals=signals))
 counts=collections.Counter(k for r in rows for k in r['signals'])
 return dict(sources=digest,rows=rows,counts=dict(counts),type='paired-observations',independentBoards=len(seen))
def select(t,counts):
 nets={p['net'] for f in t['parts'] for p in f['pads'] if p['net']}
 fast=any(FAST.search(n) for n in nets)
 bypass=any(re.match('C[0-9]',p['ref']) for p in t['parts']) and any(re.match('U[0-9]',p['ref']) for p in t['parts'])
 order=(['reference','endpoints'] if fast else [])+(['bypass'] if bypass else [])+['clearance','via','regression','cam']
 return [ADVICE[k] for k in order if counts.get(k,0)>0][:3]
def publish(check=False):
 v=extract()
 note=['# 布局复盘 · 首次吸收','两批相同开发题，按源板去重。只生成待复核提醒，不计为新训练样本、成功次数或因果证据。阈值仅用于提取观察，不参与验收。']
 for r in v['rows']:note.append(r['id']+' · '+r['before']+' → '+r['best']+'　'+'；'.join(r['signals'].values()))
 for k,n in v['counts'].items():note.append(f'{n} 块触发 · {ADVICE[k]}')
 body='\n\n'.join(note)+'\n'
 if not check and not LIB.exists():
  LIB.mkdir();save(LIB/'observations.json',v);save(LIB/'lessons.md',body)
 need(v==load(LIB/'observations.json') and body==(LIB/'lessons.md').read_text(encoding='utf8'),'snapshot mismatch')
 print(v['independentBoards'],sum(x['attempts'] for x in v['rows']),v['counts'])
if __name__=='__main__':
 need(sys.argv[1:] in (['absorb'],['audit']),'absorb | audit')
 publish(sys.argv[1]=='audit')
