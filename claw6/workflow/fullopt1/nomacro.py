"""Cross-check a reopened fixed-placement board against exported copper and PTH hits."""
import os,sys,subprocess,collections
from pathlib import Path
import shapely
sys.path[:0]=[str(Path(os.environ['CLAW5_HOME'])/'benchmark/evaluator'),str(Path(__file__).resolve().parents[1]/'preflight/adapter')]
from bench import read,write,hashes,digest,CLI
from score import copper
from drills import parse,centers
folder=Path('grade').resolve()
v=read(folder/'verified.json')
pcb=folder/'candidate/board.kicad_pcb'
assert v['pcb']==digest(pcb)
out=folder/'cam'
out.mkdir()
layers=['F','B'] if v['layers']==2 else ['F','In1','In2','B']
for mode,args in [('gerbers',['--disable-aperture-macros','--no-protel-ext','--layers',','.join([n+'.Cu' for n in layers]+['Edge.Cuts','F.Mask','B.Mask','F.Silkscreen','B.Silkscreen'])]),('drill',['--excellon-separate-th'])]:
    subprocess.run([CLI,'pcb','export',mode,*args,'-o',str(out)+os.sep,str(pcb)],capture_output=True,check=True,timeout=420)
# Layer display names vary, including boards exported from other EDA packages.
files={}
for a in read(out/'board-job.gbrjob')['FilesAttributes']:
    fn=a['FileFunction'].split(',')
    if fn[0]!='Copper':continue
    i=int(fn[1][1:])
    assert a['FilePolarity']=='Positive' and i not in files and Path(a['Path']).name==a['Path']
    files[i]=a['Path']
assert set(files)==set(range(1,len(layers)+1)) and len(set(files.values()))==len(layers)
trees=[shapely.STRtree(list(copper(out/files[i]))) for i in sorted(files)]
pth=out/'board-PTH.drl'
holes=parse(pth.read_text()) if pth.exists() else []
assert len(holes)==v['expected_pth'],(len(holes),v['expected_pth'])
parent={}
def find(k):
    parent.setdefault(k,k)
    while parent[k]!=k:
        parent[k]=parent[parent[k]]
        k=parent[k]
    return k
def hits(layer,x,y):
    return [(layer,int(k)) for k in trees[layer].query(shapely.Point(x,y),predicate='covered_by')]
for x,y in centers(holes):
    connected=[k for i in range(len(trees)) for k in hits(i,x,y)]
    for k in connected[1:]:parent[find(k)]=find(connected[0])
missing=[]
nets=collections.defaultdict(set)
groups=collections.defaultdict(set)
for pin,net,x,y,i in v['probes']:
    found=hits(i,x,-y)
    if len(found)!=1:missing.append(pin);continue
    node=find(found[0]);nets[net].add(node);groups[node].add(net)
assert v['pcb']==digest(pcb)
write(out/'cam.json',dict(source=v['pcb'],copper=[files[i] for i in sorted(files)],probes=len(v['probes']),plated_drills=len(holes),missing=missing,
      opens=sorted(n for n,g in nets.items() if len(g)>1),shorts=sorted(sorted(q) for q in groups.values() if len(q)>1),artifacts=hashes(out)))


