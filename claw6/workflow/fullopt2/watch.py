from grade import *
import time,traceback
ids=[x['id'] for x in read(B/'batch.json')['cases']]
seen=set()
while not (B/'freeze.json').exists():
 for i in ids:
  for p in (B/i).glob('R*/receipt.json'):
   if not re.fullmatch('R[0-9]+',p.parent.name) or p in seen or time.time()-p.stat().st_mtime<1:continue
   seen.add(p);r=p.parent.name
   try:
    grade(i,r);w=B/'evaluation'/i/r;v=read(w/'summary.json')
    if v['cam'] and v['cam']['shorts'] and not v['pre']['reopen']['errors']:
     subprocess.run([sys.executable,'-B',Path(__file__).with_name('diagnose.py'),i+'/'+r],timeout=480)
     f=B/'diagnostic'/i/r/'grade/cam/cam.json'
     if f.exists():v['diagnostic']=read(f)
    try:
     subprocess.run([sys.executable,'-B',Path(__file__).with_name('projection.py'),w],check=True,timeout=300)
     if (w/'projection.json').exists():v['projection']=read(w/'projection.json')
    except Exception:traceback.print_exc()
    f=B/i/'feedback'/(r+'.json')
    if not f.exists():write(f,v)
   except Exception:traceback.print_exc()
 time.sleep(3)
