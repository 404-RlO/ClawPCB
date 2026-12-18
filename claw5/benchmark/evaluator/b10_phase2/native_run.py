from base import *
import subprocess,time,hashlib,base64,zipfile,shutil,traceback
def call(args,name):
 v=subprocess.run([str(repo/'.local/lceda-pro/lceda-pro.exe'),*args],capture_output=True,timeout=175)
 s=(v.stdout or v.stderr).decode('utf8','replace')
 (root/(name+'.json')).write_text(s, encoding='utf8')
 r=json.loads(s)
 if not r.get('ok'):raise RuntimeError(str(r)[:300])
 return r['value']
def run(w,name,code):
 s=call(['open','--path',str(next(w.glob('*.eprj3')).resolve()),'--headless','true'],"open-"+name)
 sid=s['sessionId']
 try:
  time.sleep(10)
  resp=call(['invoke','--session',sid,'--timeout','145000','--code-file',str((root/(code+'.js')).resolve())],name)
  print(name,resp.get("saved"),resp.get('rebuilt'),str(resp.get("drc"))[:150],str(resp.get("ratlines",{}).get('total')),resp.get("error"),flush=True)
 finally:
  print(call(['session','close','--session',sid],"close-"+name).get('status'),hashlib.sha256((w/'pcb/PCB.epcb2').read_bytes()).hexdigest(),flush=True)
 return resp
def verify(tag):
 import re
 if not re.fullmatch(r'[JKY][0-9]+L?',tag):raise ValueError('invalid tag')
 if (root/(tag+'-save.json')).exists():raise FileExistsError('receipt exists')
 from lq14_quality import analyze
 current=analyze(root/tag/'pcb/PCB.epcb2')
 initial=json.loads((root/(tag+'-quality.json')).read_text())
 if json.loads(json.dumps(current))!=initial or current['geometry']!='PASS':raise ValueError('geometry not verified')
 w=root/tag; f=w/'pcb/PCB.epcb2'
 backup=root/(tag+'-initial.epcb2')
 if not backup.exists():shutil.copyfile(f,backup)
 print(call(['format','validate','--file',str(f.resolve()),'--lenient','true','--max-problems','150'],tag+'-format')['summary'],flush=True)
 r=run(w,tag+'-save','rebuild-direct')
 if r.get('saved') and r.get('rebuilt')==2 and r['drc']['state']=='passed' and r['ratlines']['total']==0:
  n=tag+'-reopen'
  sha=hashlib.sha256(f.read_bytes()).hexdigest()
  r=run(w,n,'export')
  assert hashlib.sha256(f.read_bytes()).hexdigest()==sha
  f=root/(n+'.zip');f.write_bytes(base64.b64decode(r['data']))
  with zipfile.ZipFile(f)as z:
   for k in z.namelist():
    if k.upper().endswith(('.GTO','.GKO','.GTS','.GTL','.GBL','.DRL')):
     sub=root/(n+'-cam');sub.mkdir(exist_ok=True)
     (sub/Path(k).name).write_bytes(z.read(k))
  saved=analyze(w/'pcb/PCB.epcb2')
  (root/(tag+'-saved-quality.json')).write_text(json.dumps(saved,indent=2))
  if saved['stairs']!=current['stairs']:raise ValueError('step count mismatch')
  if saved['geometry']!='PASS' or saved['counts']!=current['counts'] or saved['direction']!=current['direction']:
   raise ValueError('saved geometry mismatch')
  with (root/(tag+'-audit.log')).open('w') as log:
   return subprocess.Popen([sys.executable,'-B','-W','ignore::SyntaxWarning','audit_h.py',tag],stdout=log,stderr=subprocess.STDOUT)
 raise RuntimeError('save, DRC or ratline check failed')
if __name__=='__main__' and (not sys.argv[1:] or not __debug__):sys.exit('Expected candidate names with assertions enabled')
if __name__=='__main__':
 jobs={}
 failed=False
 for tag in sys.argv[1:]:
  try: jobs[tag]=verify(tag)
  except Exception:
   traceback.print_exc()
   failed=True
 for name,job in jobs.items():
  code=job.wait()
  print('audit',name,code,flush=True)
  if code:
   failed=True
   continue
  summary=json.loads((root/(name+'-summary.json')).read_text())
  cam=summary['cam']
  if (cam['nets']!=108 or cam['ground_components']!=1 or cam['opens'] or cam['shorts'] or cam['missing']):
   failed=True
  print(name,'silkscreen',summary['silk_cam']['status'],'(separate release gate)')
 sys.exit(int(failed))
