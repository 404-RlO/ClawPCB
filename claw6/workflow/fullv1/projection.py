"""Independent comparison after batch freeze. Copper projection is not impedance analysis."""
from grade import *
if sys.executable.lower()==str(k/'python.exe').lower() or len(sys.argv)>1:
 import pcbnew as p,wx
 sink=wx.LogStderr();old=wx.Log.SetActiveTarget(sink)
 d=Path(sys.argv[1]);b=p.LoadBoard(str(d/'grade/candidate/board.kicad_pcb'))
 L=[p.F_Cu,p.B_Cu] if b.GetCopperLayerCount()==2 else [p.F_Cu,p.In1_Cu,p.In2_Cu,p.B_Cu]
 def pt(q):return [q.x/1e6,-q.y/1e6]
 write(d/'segments.json',[[x.GetNetname(),L.index(x.GetLayer()),pt(x.GetStart()),pt(x.GetEnd())] for x in b.GetTracks() if not isinstance(x,(p.PCB_VIA,p.PCB_ARC))])
 sys.exit()
from ground import copper,parse,centers,STRtree,Point
from shapely import LineString,union_all
def compare(w):
 if (w/'projection.json').exists():return
 if not (w/'segments.json').exists():subprocess.run([root.parent/'claw5/.local/kicad/bin/python.exe','-B',Path(__file__).resolve(),w],check=True,capture_output=True)
 cam=read(w/'summary.json')['cam']
 d=w/'grade/cam'
 if not cam:return
 if cam['shorts'] or cam['missing'] or 'GND' in cam['opens']:
  d=B/'diagnostic'/w.parent.name/w.name/'grade/cam'
  if not (d/'cam.json').exists():return
  cam=read(d/'cam.json');assert not any(cam[a] for a in ('opens','shorts','missing')) and cam['source']==read(w/'summary.json')['pre']['checked_board']
 layers=[STRtree(list(copper(d/n))) for n in cam['copper']]
 def hits(i,x,y):return [(i,int(k)) for k in layers[i].query(Point(x,y),predicate='covered_by')]
 p={}
 def get(a):
  p.setdefault(a,a)
  while p[a]!=a:p[a]=p[p[a]];a=p[a]
  return a
 dr=d/'board-PTH.drl'
 for x,y in centers(parse(dr.read_text()) if dr.exists() else []):
  h=[k for i in range(len(layers)) for k in hits(i,x,y)]
  for k in h[1:]:p[get(k)]=get(h[0])
 roots={get(node) for _,n,x,y,i in read(w/'grade/verified.json')['probes'] if n=='GND' for node in hits(i,x,-y)}
 if not roots:return
 g=[union_all([a for j,a in enumerate(t.geometries) if get((i,j)) in roots]) for i,t in enumerate(layers)]
 values=collections.defaultdict(lambda:[0,0])
 for n,i,a,z in read(w/'segments.json'):
  if n=='GND' or i not in (0,len(g)-1):continue
  line=LineString([a,z]);v=values[n];v[0]+=line.length;v[1]+=line.intersection(g[1 if i==0 else -2]).length
 write(w/'projection.json',dict(groundGroups=len(roots),area=[round(x.area,3) for x in g],traces={n:[round(y,4) for y in a] for n,a in values.items()}))
assert (B/'freeze.json').is_file()
for s in read(B/'batch.json')['cases']:
 i=s['id'];r=sorted((B/i).glob('R[0-5]'))[-1].name
 for a in (r,'reference'):compare(B/'evaluation'/i/a)
