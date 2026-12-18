"""Read-only role plane test. Run in work/<id> with the benchmark venv.
Local applies only to a role's pads and explicit handoffs. @final reads existing CAM.
"""
from pathlib import Path
import json,sys,tempfile,subprocess,os,hashlib
root=Path.cwd()
base=Path(os.environ.get('CLAW5_HOME',root.parents[4]/'claw5'))
adapter=(root/'../../adapter').resolve()
sys.path[:0]=[str(adapter),str(base/'benchmark/evaluator')]
from drills import parse,centers
from score import copper
from layers import connectivity
from guard import xy_term
def read(f):return json.loads(Path(f).read_text(encoding='utf-8-sig'))
def digest(f):return hashlib.sha256(Path(f).read_bytes()).hexdigest()
role=sys.argv[1]
p=read('plan.json');d=read('dispatch.json');t=read('input/task.json')
assert role in ['@final','lead',*p['roles']]
assert d['plan']==digest('plan.json') and d['inputs']['task.json']==digest('input/task.json')
cli=os.environ.get('KICAD_CLI',base/'.local/kicad/bin/kicad-cli.exe')
kpy=os.environ.get('KICAD_PYTHON',base/'.local/kicad/bin/python.exe')
def run(*args):
 r=subprocess.run(args,env={**os.environ,'CLAW5_HOME':str(base),'PYTHONUTF8':'1'},capture_output=True,timeout=90)
 if r.returncode:raise RuntimeError(r.stderr.decode('utf-8','replace')[-1100:])
def local(folder):
 run(kpy,'-B',adapter/'role_pcb.py',role,folder)
 board=folder/'board.kicad_pcb'
 assert digest(folder/'board.kicad_pro')==t['source']['board.kicad_pro']
 run(cli,'pcb','drc','--format','json','--refill-zones','--save-board','--severity-all','--all-track-errors','-o',folder/'local.json',board)
 run(cli,'pcb','export','gerbers','--no-protel-ext','--layers','F.Cu,B.Cu','-o',str(folder)+os.sep,board)
 run(cli,'pcb','export','drill','--excellon-separate-th','-o',str(folder)+os.sep,board)
def components(folder,probes):
 shapes=[copper(folder/('board-'+k+'_Cu.gbr')) for k in ['F','B']]
 file=folder/'board-PTH.drl'
 holes=centers(parse(file.read_text())) if file.exists() else []
 # Partition by physical copper, with no reliance on KiCad item ordering or translated DRC text.
 results={}
 for n,points in probes.items():
  groups=[];missing=[]
  for probe in points:
   if connectivity(shapes,holes,[probe])['missing']:
    missing.append(probe[0]);continue
   for group in groups:
    if not connectivity(shapes,holes,[group[0],probe])['opens']:
     group.append(probe);break
   else:groups.append([probe])
  results[n]=dict(groups=[[x[0] for x in g] for g in groups],missing=missing)
 return results
def inspect():
 report=dict(scope=role,plan=digest('plan.json'),dispatch=digest('dispatch.json'),planes={},issues=[])
 final=role=='@final'
 if final:
  score=read('score.json')
  folder=Path(score['tag'])/'cam';cam=read(folder/'cam.json')
  assert digest(folder/'cam.json')==score['cam']['sha256']
  assert cam['source']==score['pcb']==digest(folder.parent/'candidate/board.kicad_pcb')
  for file in ['board-F_Cu.gbr','board-B_Cu.gbr','board-PTH.drl']:
   if file in cam['artifacts']:assert digest(folder/file)==cam['artifacts'][file]
  geometry=Path('first/geometry.json')
  assert digest(geometry)==read('first/submission.json')['geometry']
 else:
  geometry=Path('modules')/(role+'.json')
  if role!='lead':
   report['public']=digest('public.json')
   assert report['public']==read('receipts/lead.json')['stamp']['module']
 report['geometry']=digest(geometry)
 poses={**p['anchor'],**read(geometry)['place']}
 probes={}
 def add(k,n,xy,side):
  x,y=[o+v*.0254 for o,v in zip(t['origin_mm'],xy)]
  probes.setdefault(n,[]).append((k,n,(x,-y),int(side==2)))
 for key,v in d['contract']['pads'].items():
  if (final or v['owner']==role) and v['net'] in p['allow_pour']:
   r,k=key.split('.',1)
   add(key,v['net'],xy_term(t,poses,r,k),t['parts'][r]['pad_layers'][k])
 for i,(n,a,b,l,x,y,w) in enumerate(p['ports'],1):
  if (final or role in (a,b)) and n in p['allow_pour']:add('port'+str(i),n,(x,y),l)
 if probes:
  if final:report['planes']=components(folder,probes)
  else:
   with tempfile.TemporaryDirectory(dir=root,prefix='local-plane-') as tmp:
    local(Path(tmp));report['planes']=components(Path(tmp),probes)
 for n,q in report['planes'].items():
  if q['missing'] or len(q['groups'])>1:report['issues'].append(n)
 assert digest(geometry)==report['geometry']
 return report
report=inspect()
print(json.dumps(report,ensure_ascii=True))
sys.exit(2 if report['issues'] else 0)
