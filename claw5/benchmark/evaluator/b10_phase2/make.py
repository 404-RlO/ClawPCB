from base import *
from lq14_quality import analyze
import subprocess,concurrent.futures
def build(tag):
 key=('Y' if tag[0] in 'YK' else 'C')+tag[1:].rstrip('L')
 path=root/tag/'pcb/PCB.epcb2'
 if not path.exists():
  log=root/(tag+'-build.log')
  with log.open('w') as out:
   r=subprocess.run([sys.executable,'-B','build_h.py',key,tag],stdout=out,stderr=subprocess.STDOUT)
  if r.returncode:
   print(tag,log.read_text()[-340:],flush=True)
   return False
 from preflight import inspect
 splits=inspect(path)
 # The four GND mounting holes are connected via pours in the C input.
 if set(splits)-{'GND'} or any(refs not in (['TP1'],['TP2'],['TP3'],['TP4']) for refs in sorted(splits.get('GND',[]),key=len)[:-1]):
  raise ValueError('Unexpected split copper before refill: '+tag)
 a=analyze(path)
 if tag[0]=='C':
  assert a['board_sha256']==json.loads((root/'../phase1'/(tag+'-quality.json')).read_text())['board_sha256']
 file=root/(tag+'-quality.json')
 if not file.exists():file.write_text(json.dumps(a,indent=2))
 print(tag,a['geometry'],a['stairs']['count'],a['counts']['bends'],a['counts']['short_between_bends'],a['counts']['vias'],a['direction']['hv_pct'],a['counts']['total_mm'],str(a['issues'])[:100],flush=True)
 return a['geometry']=='PASS'
if __name__=='__main__':
 with concurrent.futures.ThreadPoolExecutor(3)as pool:
  ok=list(pool.map(build,sys.argv[1:]))
 sys.exit(int(not all(ok)))
