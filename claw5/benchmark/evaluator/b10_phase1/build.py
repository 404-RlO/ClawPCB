from base import *
from lq14_quality import analyze
import subprocess
failed=False
for f in [None]+sorted(root.glob('run?*.json')):
 if f and json.loads(f.read_text())['status']!=0:continue
 key=f.stem[3:] if f else 'H'
 for tag in ([key,'D'+key[1:]] if key.startswith('C') else [key]):
  path=(root/tag if f else root/'../claw5-02/H')/'pcb/PCB.epcb2'
  if not path.exists():
   r=subprocess.run([sys.executable,'-B','build_h.py',key,tag],capture_output=True);
   if r.returncode:
    print(tag,r.stdout.decode(),r.stderr.decode()[-300:])
    failed=True
    continue
  out=root/(tag+'-quality.json')
  if not out.exists():out.write_text(json.dumps(analyze(path),indent=2))
  a=json.loads(out.read_text())
  if a['geometry']!='PASS':failed=True
  print(tag,a['geometry'],a['direction']['hv_pct'],a['direction']['long_count'],a['counts'],str(a['issues'])[:120],flush=True)


sys.exit(int(failed))
