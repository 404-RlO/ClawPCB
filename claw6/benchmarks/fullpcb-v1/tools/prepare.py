"""Read from the archived pairing audit, never write to its sources."""
from pathlib import Path
import json,sys,shutil,hashlib,os,subprocess,concurrent.futures as cf
base=Path(__file__).resolve().parents[1]
src=Path(sys.argv[1]).resolve()
cli=Path(sys.argv[2]).resolve()
def load(p):return json.loads(p.read_bytes().decode('utf-8-sig'))
def save(p,x):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(x,indent=2,ensure_ascii=False),encoding='utf8')
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def run(d,cmd,out):
 result=subprocess.run([str(cli),*cmd[:-1],'-o',out,cmd[-1]],cwd=d,capture_output=True,timeout=200)
 if result.returncode or not (d/out).exists():raise ValueError((out,result.returncode,result.stderr[-120:]))
 return load(d/out) if out.endswith('.json') else None
def process(x):
 d=src/x['path'];i=x['id'];s=x['split']
 dest=base/'vault'/s/i;ref=dest/'original';temp=base/'tmp'/s/i
 for f in [ref,temp]:f.mkdir(exist_ok=True,parents=True)
 assert sha(d/x['pcb'])==x['sha']
 ret=load(d/'retrieval.json')
 for n,meta in ret['files'].items():
  rel=Path(n).relative_to(Path(next(iter(ret['files']))).parent)
  assert sha(d/rel)==meta['sha256']
 for f in d.rglob('*'):
  if not f.is_file() or 'corpus' in f.relative_to(d).parts:continue
  dst=ref/f.relative_to(d)
  if f.suffix in ('.kicad_sch','.kicad_pcb','.kicad_pro','.kicad_dru'):
   for file in [dst,temp/f.relative_to(d)]:
    file.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(f,file)
  elif f.name in ['SOURCE.json','retrieval.json','comparison.json','net.xml','drc.json','erc.json'] or 'licen' in f.name.lower():
   shutil.copyfile(f,dest/f.name)
 save(dest/'pairing.json',x)
 pcb=x['pcb']
 def report(stage,args):
  dr=run(temp,['pcb','drc','--format','json',*args,pcb],stage+'.json')
  return [sum(t['severity']=='error' for t in dr['violations']),len(dr['unconnected_items']),len(dr['schematic_parity'])]
 a=report('refill',['--refill-zones','--save-board','--schematic-parity'])
 b=report('reopen',['--schematic-parity'])
 for n in ('refill','reopen'):shutil.copyfile(temp/(n+'.json'),dest/(n+'.json'))
 save(dest/'baseline.json',dict(refill=a,reopen=b,normalized=sha(temp/pcb)))
 return s,i if s=='dev' else 'private',a,b
rows=[]
for s in ['dev','heldout','practice']:
 for x in load(src/(s+'.json')):
  if x['multi'] and x['allpins'] and x['opens']==x['drc']==0: rows.append(x)
assert len(rows)==51
for x in rows:
 for area in ['tmp','vault']:(base/area/x['split']/x['id']).mkdir(parents=True,exist_ok=True)
if len(sys.argv)>3:rows=[x for x in rows if x['id'] in sys.argv[3:]]
with cf.ThreadPoolExecutor(4) as pool:
 for f in cf.as_completed([pool.submit(process,x) for x in rows]):
  print(f.result(),flush=True)
