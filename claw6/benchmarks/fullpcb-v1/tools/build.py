from pathlib import Path
import json,sys,subprocess,concurrent.futures as cf,shutil,collections,xml.etree.ElementTree as ET
base=Path(__file__).resolve().parents[1]
kp=Path(sys.argv[1]).resolve()
cli=kp.parent/'kicad-cli.exe'
def load(p):return json.loads(p.read_bytes().decode('utf-8-sig'))
def save(p,x):p.write_text(json.dumps(x,indent=2,ensure_ascii=False),encoding='utf8')
def call(args,d,timeout=110):
 r=subprocess.run([str(a) for a in args],cwd=d,capture_output=True,timeout=timeout)
 if r.returncode:raise ValueError((r.returncode,r.stderr.decode(errors='replace')[-450:]))
 return [line for line in r.stderr.decode(errors='replace').splitlines() if 'substitut' in line.lower() or 'font ' in line.lower() and 'not found' in line.lower()]
def process(v):
 i=v.name;s=v.parent.name
 d=base/'work'/s/i
 if 'verify-only' not in sys.argv:save(v/'fonts.json',call([kp,'-B',base/'tools/template.py',s,i],base,55))
 task=load(d/'task.json');pcb=task['pcb'];sch=task['schematic']
 call([cli,'sch','export','netlist','--format','kicadxml','-o',v/'input.xml',sch],d)
 def groups(p):
  xml=ET.parse(p)
  return sorted(sorted((n.get('ref'),n.get('pin')) for n in x.findall('node')) for x in xml.findall('./nets/net'))
 assert groups(v/'net.xml')==groups(v/'input.xml') and any(len(g)>1 for g in groups(v/'input.xml')),'net XML'
 call([cli,'pcb','drc','--schematic-parity','--format','json','-o',v/'blank-drc.json',pcb],d,240)
 r=load(v/'blank-drc.json');ref=load(v/'reopen.json')
 sig=lambda r:collections.Counter(t['type'] for t in r['schematic_parity'])
 err=collections.Counter(t['type'] for t in r['violations'] if t['severity']=='error')
 out=dict(air=len(r['unconnected_items']),parityEqual=sig(r)==sig(ref),parity=dict(sig(r)),refParity=dict(sig(ref)),netlistEqual=True,errors=dict(err))
 save(v/'intake.json',out)
 assert out['air']>0 and out['parityEqual'],str(out)[:320]
 return dict(err)
paths=sorted((base/'vault').glob('*/*/baseline.json'))
paths=[p.parent for p in paths if len(sys.argv)==2 or p.parent.name in sys.argv[2:] or 'all' in sys.argv]
for s in ['dev','heldout']:(base/'work'/s).mkdir(exist_ok=True,parents=True)
with cf.ThreadPoolExecutor(4) as pool:
 jobs={pool.submit(process,p):p for p in paths}
 for f in cf.as_completed(jobs):
  v=jobs[f];name=v.name if v.parent.name=='dev' else 'private'
  try:
   res=f.result()
   if res:print(name,'other',res,flush=True)
  except Exception as e:
   save(v/'build-failure.json',dict(error=str(e)))
   print('error',name,str(e)[-240:] if name!='private' else type(e).__name__,flush=True)
print('Done',len(paths))
