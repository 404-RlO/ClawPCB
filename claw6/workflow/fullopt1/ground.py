"""Read-only cross-check of exported copper. Does not participate in grading."""
import re,json,sys,os,hashlib,collections
from pathlib import Path
here=Path(__file__).resolve().parent
root=here.parents[1]
base=root.parent/'claw5'
os.environ.update(CLAW5_HOME=str(base),KICAD_CLI=str(base/'.local/kicad/bin/kicad-cli.exe'),KICAD_PYTHON=str(base/'.local/kicad/bin/python.exe'))
sys.path[:0]=[str(base/'benchmark/evaluator'),str(root/'workflow/preflight/adapter')]
from drills import parse,centers
from score import copper
from shapely import STRtree,Point
def read(f):return json.loads(f.read_text(encoding='utf-8-sig'))
def one(w):
 d=w/'grade'; c=d/'cam'; cam=read(c/'cam.json')
 assert cam['source']==hashlib.sha256((d/'candidate/board.kicad_pcb').read_bytes()).hexdigest()
 layers=[STRtree(list(copper(c/n))) for n in cam['copper']]
 def hits(i,x,y):return [(i,int(k)) for k in layers[i].query(Point(x,y),predicate='covered_by')]
 p={}
 def get(a):
  p.setdefault(a,a)
  while p[a]!=a:p[a]=p[p[a]];a=p[a]
  return a
 dr=c/'board-PTH.drl'
 for x,y in centers(parse(dr.read_text()) if dr.exists() else []):
  h=[k for i in range(len(layers)) for k in hits(i,x,y)]
  for k in h[1:]:p[get(k)]=get(h[0])
 groups=collections.defaultdict(set);nets=collections.defaultdict(set);miss=[];gnd=collections.defaultdict(lambda:collections.defaultdict(list));mg=[]
 for pin,net,x,y,i in read(d/'verified.json')['probes']:
  h=hits(i,x,-y)
  if len(h)!=1:
   miss.append(pin)
   if re.search(r'gnd|vss|earth|^0v$',net,re.I):mg.append(pin)
   continue
  group=get(h[0]);groups[group].add(net);nets[net].add(group)
  if re.search(r'gnd|vss|earth|^0v$',net,re.I):gnd[net][group].append(pin)
 assert sorted(n for n,g in nets.items() if len(g)>1)==cam['opens']
 assert sorted(sorted(g) for g in groups.values() if len(g)>1)==cam['shorts']
 assert miss==cam['missing']
 return dict(source=cam['source'],ground={net:[dict(pins=v,tied=sorted(groups[k]-{net})) for k,v in ng.items()] for net,ng in gnd.items()},missing=mg)


