"""Reopen, full-count connectivity and independent Gerber + plated-drill checks."""
import os,json,sys,shutil,subprocess,re,collections
from pathlib import Path
from datetime import datetime
base=Path(os.environ['CLAW5_HOME'])/'benchmark'
sys.path.insert(0,str(base/'evaluator'))
from bench import CLI,KPY,read,write,digest,hashes,inspect_board
from score import copper
from layers import connectivity
source=Path('first').resolve(); root=Path(sys.argv[1]).resolve()
f=read(source/'source.json');s=read(source/'submission.json')
assert f['pcb']==digest(source/'board.kicad_pcb') and f['pro']==digest(source/'board.kicad_pro')==f['inputs']['board.kicad_pro']
assert f['geometry']==s['geometry']==digest(source/'geometry.json')
out=root/'candidate'
def drc():
 root.mkdir();out.mkdir()
 for ext in ('pcb','pro'):shutil.copy2(source/('board.kicad_'+ext),out)
 write(root/'input.json',dict(submission=f,commit=s['commit'],kicad=subprocess.check_output([CLI,'version'],text=True).strip()))
 r=inspect_board(out)
 print('DRC',r['refill'],r['reopen'],flush=True)
def measure():
 r=subprocess.run([KPY,'-B',str(Path(__file__).with_name('replay.py').resolve()),str(root)],capture_output=True,text=True,errors='replace',timeout=60)
 if r.returncode:print(r.stderr[-2000:]);raise ValueError('readback')
 print('complete opens',read(root/'connectivity.json')['unconnected'])
def cam():
 v=read(root/'verified.json')
 assert digest(out/'board.kicad_pcb')==v['pcb']
 dest=root/'cam';dest.mkdir()
 for cmd,opts in [('gerbers',['--no-protel-ext','--layers','F.Cu,B.Cu,F.Silkscreen,B.Silkscreen,Edge.Cuts,F.Mask,B.Mask']),('drill',['--excellon-separate-th'])]:
  subprocess.run([CLI,'pcb','export',cmd,*opts,'-o',str(dest)+os.sep,str(out/'board.kicad_pcb')],check=True,capture_output=True,timeout=90)
 shapes=[copper(dest/('board-'+k+'_Cu.gbr')) for k in ['F','B']]
 file=dest/'board-PTH.drl'
 assert file.exists() or not v['expected_pth']
 from drills import parse,centers
 features=parse(file.read_text()) if file.exists() else []
 holes=centers(features)
 assert len(holes)==v['expected_pth'],(len(holes),v['expected_pth'])
 probes=[(k,n,(x,-y),l) for k,n,x,y,l in v['probes']]
 result=connectivity(shapes,holes,probes)
 print('CAM',result)
 result.update(back_probes=sum(l for _,_,_,l in probes),source=v['pcb'],probes=len(probes),plated_drills=len(holes),plated_slots=sum((x,y)!=(u,v) for x,y,u,v,_ in features),artifacts=hashes(dest))
 write(dest/'cam.json',result)
def summary():
 r=read(out/'checks.json');v=read(root/'verified.json');m=read(root/'connectivity.json');c=read(root/'cam'/'cam.json')
 rr=read(out/'reopen.json');d=read(source/'dispatch.json')
 i=read(root/'input.json');assert i['submission']==f
 assert i['commit']==digest(source/'commit.json')
 assert c['source']==v['pcb']==digest(out/'board.kicad_pcb') and digest(out/'board.kicad_pro')==f['pro']
 for sub,obj in [(out,r),(root/'cam',c)]:
  for fn,h in obj['artifacts'].items():
   if not fn.endswith('.kicad_prl'):assert digest(sub/fn)==h,fn
 elapsed=(datetime.fromisoformat(read(source/'commit.json')['at'].replace('Z','+00:00'))-datetime.fromisoformat(d['issued'].replace('Z','+00:00'))).total_seconds()
 counts={k:dict(collections.Counter(x['type'] for x in rr['violations'] if x['severity']==k)) for k in ('error','warning')}
 ok=r['status']=='REVIEW' and not m['unconnected'] and not any(c[k] for k in ['missing','opens','shorts']) and not any(s['interfaces'].values()) and not s['pre'] and all(status=='CHECKED' for role,status in s['local'])
 result=dict(id=d['id'],tag=root.name,pcb=v['pcb'],commit=i['commit'],version=i['kicad'],elapsed_seconds=elapsed,metrics=m,refill=r['refill'],reopen=r['reopen'],types=counts,cam={k:c[k] for k in ['probes','back_probes','plated_drills','plated_slots','missing','opens','shorts']},status='CONNECTED_REVIEW' if ok else 'BLOCK',release=False)
 result['cam']['sha256']=digest(root/'cam'/'cam.json')
 print(result['status'],counts)
 score=Path('score.json')
 if score.exists():assert read(score)==result
 else:write(score,result)
for k in sys.argv[2:]:{'drc':drc,'measure':measure,'cam':cam,'summary':summary}[k]()
