"""Non-scoring adapter regression. Keep existing first merges immutable and separate."""
import json,os,sys,tempfile,shutil,subprocess,hashlib
from pathlib import Path
from shapely.geometry import box
wf=Path(__file__).resolve().parent
home=wf.parents[1]
reference=Path(sys.argv[1]).resolve() if len(sys.argv)>1 else home
out=Path(sys.argv[2]).resolve() if len(sys.argv)>2 else None
if out:out.mkdir(parents=True)
base=Path(os.environ.get('CLAW5_HOME',home.parent/'claw5'))
os.environ.update(CLAW5_HOME=str(base),PYTHONUTF8='1',KICAD_PYTHON=str(base/'.local/kicad/bin/python.exe'),KICAD_CLI=str(base/'.local/kicad/bin/kicad-cli.exe'))
sys.path.insert(0,str(wf/'adapter'))
import feasibility,guard,layers,capacity
def get(f):return json.loads(Path(f).read_text(encoding='utf-8-sig'))
def sha(f):return hashlib.sha256(f.read_bytes()).hexdigest()
def run(*args,expected=0):
 r=subprocess.run(args,capture_output=True,text=True,errors='replace')
 if r.returncode!=expected:raise RuntimeError((r.returncode,r.stdout[-600:],r.stderr[-1400:]))
def test(id,root):
 n='K'+id+'R';src=reference/'runs'/('b05k'+id)/'work'/n
 os.chdir(root)
 run('node','workflow/preflight/start.cjs','check'+id,src/'case.json',src/'frames.json')
 os.chdir(root/'runs'/('check'+id)/'work'/n)
 t=get('input/task.json');parts=t['parts']
 lib={0:get('local-courts.json')};pads={0:get('pad-polys.json')}
 d=dict(id=n,source=t['source'])
 if id=='01':
  d['back']=[k for k,v in parts.items() if v['back']]
  d['back_pads']=sum(l==2 for v in parts.values() for l in v['pad_layers'].values())
  assert len(d['back'])==3 and d['back_pads']==14
  # Same xy with different nets on isolated faces must not short. Front-only copper cannot satisfy a back probe.
  probes=[('x','N',(1,1),0),('y','M',(1,1),1)]
  a=[box(0,0,2,2)]
  assert layers.connectivity([a,[]],[],probes)['missing']==['y']
  assert layers.connectivity([a,a],[],probes)['shorts']==[]
  assert layers.connectivity([a,a],[(1,1)],probes)['shorts']==[['M','N']]
  d['layer_controls']=3
 elif id=='06':
  d['body_mil2']=feasibility.stats(t,lib,pads,parts)
  d['board_mil2']=round(sum(guard.Polygon(g[0],g[1:]).area for g in t['outline']),2)
  assert max(d['body_mil2'].values())<d['board_mil2']
  d['missing']=[k for k in parts if all(k not in side for side in lib[0].values())]
 else:
  old=src/'first'
  for f in ['plan.json','modules/lead.json']:shutil.copy2(old/f,f)
  run('node','../../adapter/dispatch.cjs','preview',expected=int(id=='12'))
  check=get('preflight.json');pre=check['pre']
  d.update(issues=pre['issues'],holes=sum(len(o)-1 for o in get('input/profile.json')),plan=sha(old/'plan.json'),public=sha(old/'modules/lead.json'))
  if id=='12':
   q=pre['channels']['logic'][0]
   assert q['capacity']==[3,0] and q['demand']==6
   assert pre['allocation']['audio']['empty']['U6']==[0,180]
   plan=get('plan.json');errors=[]
   capacity.assess(t,plan,dict(routes=[],vias=[]),errors)
   assert not errors
   errors=[];lib[180]=get('local-courts-180.json');pads[180]=get('pad-polys-180.json')
   feasibility.assess(t,plan,lib,pads,box(0,0,*t['size_mil'][:2]),errors)
   assert not errors,errors
   d.update(channel=q,controls=['no lead copper removes capacity warning','rectangular profile removes U6 warning'])
  else:
   assert not pre['issues'] and not check['issues']
   if id=='04':assert d['holes']>=3
   Path('first/input').mkdir(parents=True)
   for f in ['geometry.json','submission.json']:shutil.copy2(old/f,'first/'+f)
   shutil.copy2('input/task.json','first/input/task.json')
   run(os.environ['KICAD_PYTHON'],'-B','../../adapter/replay.py','convert')
   run(sys.executable,'-B','../../adapter/grade.py','diagnostic','drc','measure','cam')
   cam=get('diagnostic/cam/cam.json');v=get('diagnostic/verified.json')
   assert not any(cam[k] for k in ['missing','opens','shorts'])
   assert not get('diagnostic/connectivity.json')['unconnected']
   native=get('diagnostic/candidate/checks.json')
   assert not native['reopen']['errors']
   assert sha(Path('first/geometry.json'))==sha(old/'geometry.json')
   d.update(geometry=sha(old/'geometry.json'),probes=cam['probes'],reopen=native['reopen'],plated=cam['plated_drills'],no_net_smd=[r+'.'+k for r,part in parts.items() for k,n,*_ in part['pads'] if not n and part['pad_layers'][k] in [1,2]])
   if id=='09':assert d['no_net_smd']
   if out:
    for f in ['verified.json','connectivity.json','candidate/checks.json','cam/cam.json']:shutil.copy2(Path('diagnostic')/f,out/(n+'-'+Path(f).name))
  if out:shutil.copy2('preflight.json',out/(n+'-preflight.json'))
 print(d,flush=True)
 if out:(out/(n+'.json')).write_text(json.dumps(d,indent=2))
os.chdir(home)
with tempfile.TemporaryDirectory(dir=home) as tmp:
 root=Path(tmp);(root/'runs').mkdir()
 for k in ['first','preflight']:shutil.copytree(home/'workflow'/k,root/'workflow'/k)
 try:
  for id in ['01','06','12','04','09']:test(id,root)
 finally:os.chdir(home)
