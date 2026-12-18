import packs
import os,json,sys,hashlib,subprocess,shutil,collections,re,zipfile
from pathlib import Path
root=Path(__file__).resolve().parents[2];base=root.parent/'claw5';B=root/'runs'/os.environ['CLAW6_BATCH'];k=base/'.local/kicad/bin'
os.environ.update(CLAW5_HOME=str(base),KICAD_CLI=str(k/'kicad-cli.exe'),KICAD_PYTHON=str(k/'python.exe'),PYTHONDONTWRITEBYTECODE='1')
def read(f):return json.loads(f.read_text(encoding='utf-8-sig'))
def sha(f):return hashlib.sha256(f.read_bytes()).hexdigest()
def write(f,v):
 with f.open('x',encoding='utf8') as h:json.dump(v,h,ensure_ascii=False,indent=1)
assert __debug__ and re.fullmatch('[a-z][a-z0-9_-]{1,38}',os.environ['CLAW6_BATCH']) and read(B/'batch.json')['version']=='fullopt2'
def grade(i,r):
 assert i in [s['id'] for s in read(B/'batch.json')['cases']] and re.fullmatch('R(?:0|[1-9][0-9]*)',r)
 entry=next(s for s in read(B/'batch.json')['cases'] if s['id']==i)
 bench=packs.directory(entry)
 packs.packet(entry)
 from layout import checkcase
 checkcase(B/i)
 case=B/i;t=read(case/'input/task.json');d=case/r
 for f,h in read(d/'receipt.json')['hashes'].items():assert sha(d/f)==h
 candidate=d/'draft.kicad_pcb'
 w=B/'evaluation'/i/r
 if (w/'summary.json').exists():return
 w.mkdir(exist_ok=True,parents=True)
 def run(cmd,log):
  with (w/log).open('wb') as h:
   subprocess.run(cmd,cwd=w,stdout=h,stderr=subprocess.STDOUT,check=True,timeout=650)
 if not (w/'pre/result.json').exists():run([sys.executable,'-B',bench/'tools/bench.py','check',i,candidate,w/'pre'],'pre.log')
 pre=read(w/'pre/result.json');assert pre['candidate']==sha(candidate) and pre['input']==entry['sha']
 dest=w/'grade/candidate';dest.mkdir(parents=True,exist_ok=True)
 src=w/'pre/review'/t['pcb'];assert sha(src)==pre['checked_board']
 for x in src.parent.iterdir():
  if x.suffix in ('.kicad_pcb','.kicad_pro','.kicad_dru'):shutil.copyfile(x,dest/('board'+x.suffix))
 run([k/'python.exe','-B',root/'workflow/fullopt1/metrics.py'],'metrics.log')
 v=read(w/'grade/verified.json');assert v['pcb']==pre['checked_board']
 cam=None;ground=None
 try:
  if not (w/'grade/cam/cam.json').exists():run([sys.executable,'-B',root/'workflow/iterate/cam.py'],'cam.log')
  cam=read(w/'grade/cam/cam.json');assert cam['source']==pre['checked_board']
  from ground import one
  ground=one(w);write(w/'ground.json',ground)
 except Exception as e:print('CAM',i,r,repr(e))
 report=read(w/'pre/reopen.json');m=v['metrics']
 excluded=len(read(case/'input'/t['project'])['board']['design_settings'].get('drc_exclusions',[]))
 ignored=[a['key'] for a in report['ignored_checks']]
 types=collections.Counter(x['type'] for x in report['violations'])
 errors=collections.Counter(x['type'] for x in report['violations'] if x['severity']=='error')
 planes=[] if ground is None else [n for n,a in ground['ground'].items() if len(a)!=1 or any(g['tied'] for g in a)]
 clean=bool(cam and not any(cam[a] for a in ['opens','shorts','missing']) and ground and not planes and not ground['missing'])
 ok=bool(pre['core_precheck'] and clean and not m['unconnected'] and m['outline'] and not m['outside'] and not excluded and 'unconnected_items' not in ignored and not any(x['severity']=='exclusion' for x in report['violations']))
 summary=dict(pre=pre,cam=cam,ground=ground,planeIssues=planes,metrics=m,types=types,errors=errors,excluded=excluded,ignored=ignored,automatic=ok,release=False)
 write(w/'summary.json',summary)
 print(i,r,pre['reopen'],errors,ok,planes,([len(cam[a]) for a in ['opens','shorts','missing']] if cam else None),flush=True)
if __name__=='__main__':
 for s in sys.argv[1:]:grade(*s.split('/'))





