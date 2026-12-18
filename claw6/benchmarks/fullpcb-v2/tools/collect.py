from pathlib import Path
import sys,json,hashlib,re,csv,concurrent.futures as cf,shutil,subprocess,xml.etree.ElementTree as ET,collections,os
B=Path(__file__).resolve().parents[1]; A=B.parent/'intake-v2'; S=B.parents[2]/'claw5/benchmark/sources'
K=S.parents[1]/'.local/kicad/bin'; cli=K/'kicad-cli.exe'; kp=K/'python.exe'
def load(p):return json.loads(p.read_text('utf-8-sig'))
def save(p,x):p.parent.mkdir(exist_ok=True,parents=True);p.write_text(json.dumps(x,ensure_ascii=False,indent=1),'utf8')
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def req(ok,msg):
 if not ok:raise ValueError(msg)
def run(d,*args):
 r=subprocess.run(list(map(str,args)),cwd=d,capture_output=True,timeout=150)
 req(not r.returncode,str(r.returncode)+' '+r.stderr.decode(errors='replace')[-340:])
 return [l for l in r.stderr.decode(errors='replace').splitlines() if 'font' in l.lower()]
def groups(gs):
 return sorted(sorted(set(g)) for g in gs if g)
def nets(p):
 return groups([[(n.get('ref'),n.get('pin')) for n in net.findall('node')] for net in ET.parse(p).findall('./nets/net')])
def circuit(t):
 out=collections.defaultdict(list)
 for f in t['parts']:
  for p in f['pads']:
   if p['net'] and p['pin']:out[p['net']].append((f['ref'],p['pin']))
 return groups(out.values())
def multi(gs):return [g for g in gs if len(g)>1]
def sig(gs):return hashlib.sha256(json.dumps(multi(gs)).encode()).hexdigest()
def copytree(x,d):
 src=Path(x['dir']).resolve()
 pcb=(src/x['pcb']).resolve();sch=(src/x['sch']).resolve()
 req(pcb.is_relative_to(src) and sch.is_relative_to(src) and pcb.suffix=='.kicad_pcb' and sch.suffix=='.kicad_sch','source paths')
 req(pcb.parent==sch.parent,'different folders')
 def put(f,target):
  req(f.is_relative_to(src) and target.resolve().is_relative_to(d),'unsafe path')
  target.parent.mkdir(exist_ok=True,parents=True);shutil.copyfile(f,target)
 put(pcb,d/pcb.name)
 for ext in ['.kicad_pro','.kicad_dru']:
  f=pcb.with_suffix(ext)
  if f.exists():put(f,d/f.name)
 req((d/pcb.with_suffix('.kicad_pro').name).exists(),'missing project')
 seen=set()
 def sheet(f):
  if f in seen:return
  seen.add(f);req(f.is_relative_to(sch.parent) and f.suffix=='.kicad_sch','external sheet')
  put(f,d/f.relative_to(sch.parent))
  s=f.read_text('utf-8-sig')
  for n in re.findall(r'\(property\s+"Sheet\s*file"\s+"([^"]+)"',s,re.I):sheet((f.parent/n).resolve())
 sheet(sch)
 return dict(pcb=pcb.name,sch=sch.name,sha=sha(pcb),pages=len(seen))
def process(item):
 i,x=item; v=B/'vault/dev'/i;d=B/'tmp/dev'/i;w=B/'work/dev'/i
 if (v/'status.json').exists():return i,load(v/'status.json')['status']
 res={}
 try:
  org=v/'original';spec=copytree(x,org);req(not x.get('sha') or x['sha']==spec['sha'],'locked pcb hash');spec.update(id=i,repo=x['repo'],commit=x['commit'],license=x['license'],source=x['pcb'],source_sch=x['sch'])
  save(v/'pairing.json',spec);shutil.copytree(org,d,dirs_exist_ok=True)
  pcb=spec['pcb'];sch=spec['sch']
  run(d,cli,'sch','export','netlist','--format','kicadxml','-o',v/'net.xml',sch)
  g=nets(v/'net.xml');req(multi(g),'empty netlist')
  res.update(net=True,signature=sig(g))
  def drc(f,cwd,*opts):
   run(cwd,cli,'pcb','drc','--format','json','--schematic-parity',*opts,'-o',v/(f+'.json'),pcb)
   r=load(v/(f+'.json'))
   return [sum(t['severity']=='error' for t in r['violations']),len(r['unconnected_items']),len(r['schematic_parity'])]
  a=drc('refill',d,'--refill-zones','--save-board');b=drc('reopen',d)
  save(v/'baseline.json',dict(refill=a,reopen=b,normalized=sha(d/pcb)))
  res.update(refill=a,reopen=b)
  fonts=run(B,kp,'-B',B/'tools/template.py','dev',i)
  t=load(w/'task.json');p=circuit(t)
  res.update(fonts=bool(fonts),multi=multi(g)==multi(p),allpins=set(sum(g,[]))==set(sum(p,[])))
  req(res['multi'],'net groups differ');req(res['allpins'],'single pin differences')
  run(w,cli,'sch','export','netlist','--format','kicadxml','-o',v/'blank.xml',sch)
  req(g==nets(v/'blank.xml'),'blank netlist')
  run(w,cli,'sch','erc','--format','json','-o',v/'erc.json',sch)
  res['erc']=sum(q['severity']=='error' for s in load(v/'erc.json')['sheets'] for q in s['violations'])
  blank=drc('blank',w);res['blank']=blank
  req(blank[1]>0,'no airwires')
  req(not blank[0],'blank errors')
  parity=lambda n:collections.Counter(z['type'] for z in load(v/(n+'.json'))['schematic_parity'])
  req(parity('blank')==parity('reopen'),'parity changed')
  run(w,kp,'-B',B/'tools/geometry.py',w/pcb,d/pcb,w/'task.json',v/'geometry.json')
  req(not load(v/'geometry.json')['issues'],'geometry')
  res.update(status='ok')
 except Exception as e:res.update(status=str(e)[:460])
 save(v/'status.json',res)
 return i,res['status']
def repo(s):return s.lower().split('github.com/')[-1].strip('/').removesuffix('.git')
def forbidden():
 ids={r[-2] for r in list(csv.reader((S/'labels-v1/labels.csv').open(encoding='utf-8-sig')))[1:]}
 return {repo(x['repo']) for x in load(S/'manifest.json') if x['id'] in ids}|{repo(x['repo']) for x in load(S/'expansion-v2/X.lock.json').values() if x.get('repo')}
if __name__=='__main__':
 index=A/'registry.json';reg=load(index) if index.exists() else {}
 allowed={r[0] for r in csv.reader((B.parent/'fullpcb-v1/private/inventory.csv').open(encoding='utf-8-sig')) if r[1]=='dev' and r[3]=='未纳入'}
 skip=forbidden();todo={}
 for name in sys.argv[1:]:
  for x in load(A/(name+'.json')):
   old=x.get('id','') if name.split('/')[0] in ['recover','old'] else ''
   key=('old/'+old if old else repo(x['repo'])+'@'+x['commit']+'/'+x['pcb'])
   if old and old not in allowed or not old and repo(x['repo']) in skip:continue
   if old and x.get('conversion'):
    cv=load(Path(x['dir'])/'conversion.json')
    req(cv['sha256'][x['pcb']]==sha(Path(x['dir'])/x['pcb']) and cv['sha256'][x['sch']]==sha(Path(x['dir'])/x['sch']),'conversion inputs')
   if key not in reg:
    i=old or 'N%03d'%(1+sum(v['id'].startswith('N') for v in reg.values()))
    if i in {r['id'] for r in reg.values()}:continue
    reg[key]=dict(id=i,origin=name,record=x)
   todo[reg[key]['id']]=x
 save(index,reg)
 print('scheduled',len(todo),flush=True)
 with cf.ThreadPoolExecutor(int(os.getenv('INTAKE_WORKERS', '6'))) as pool:
  for job in cf.as_completed([pool.submit(process,row) for row in todo.items()]):print(*job.result(),flush=True)

