from base import *
from lq14_quality import analyze
import subprocess,concurrent.futures
def build(tag):
 key=('Y' if tag.startswith('K') else 'C')+tag[1:].rstrip('L')
 if tag.endswith('L') and (root/('runB'+tag[1:-1]+'.json')).exists():key='B'+tag[1:-1]
 path=root/tag/'pcb/PCB.epcb2'
 if not path.exists():
  log=root/(tag+'-build.log')
  with log.open('w') as out:
   r=subprocess.run([sys.executable,'-B','build_h.py',key,tag],stdout=out,stderr=subprocess.STDOUT)
  if r.returncode:
   print(tag,log.read_text()[-340:],flush=True)
   return False
 a=analyze(path)
 from preflight import inspect
 from place import P
 splits=inspect(path)
 if set(splits)-{'GND'}:raise ValueError('split nets: '+str(splits.keys()))
 expect=json.loads((root/'poses.json').read_text())
 check=documents(path.read_text(encoding='utf8'))[-1][1]
 assert {refs[k]:[v[t]for t in ('x','y','angle','layerId')]for k,v in table(check,'COMPONENT')}==expect
 file=root/(tag+'-quality.json')
 if not file.exists():file.write_text(json.dumps(a,indent=2))
 print(tag,a['geometry'],a['stairs']['count'],a['counts']['bends'],a['counts']['short_between_bends'],a['counts']['vias'],a['direction']['hv_pct'],a['counts']['total_mm'],str(a['issues'])[:100],flush=True)
 return a['geometry']=='PASS'
if __name__=='__main__':
 with concurrent.futures.ThreadPoolExecutor(3)as pool:
  ok=list(pool.map(build,sys.argv[1:]))
 sys.exit(int(not all(ok)))
