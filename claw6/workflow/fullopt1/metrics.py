import sys,os,json,hashlib,re,math,collections,wx,pcbnew as p
from pathlib import Path
sink=wx.LogStderr();old=wx.Log.SetActiveTarget(sink)
sys.path.insert(0,str(Path(os.environ['CLAW5_HOME'])/'benchmark/evaluator'))
import native
native.p=p
f=Path('grade/candidate/board.kicad_pcb').resolve();b=p.LoadBoard(str(f))
L=[p.F_Cu,p.B_Cu] if b.GetCopperLayerCount()==2 else [p.F_Cu,p.In1_Cu,p.In2_Cu,p.B_Cu]
m=native.routing_metrics(b)
outline=p.SHAPE_POLY_SET();ok=b.GetBoardPolygonOutlines(outline,False)
outside=[];pins=[];pth=0;distances=[];nets=collections.defaultdict(list)
for part in b.GetFootprints():
 r=part.GetReference()
 for a in part.Pads():
  pth+=int(a.GetAttribute()==p.PAD_ATTRIB_PTH)
  n=a.GetNetname()
  if not n:continue
  q=a.GetPosition();x,y=q.x/1e6,q.y/1e6
  k=r+'.'+a.GetNumber()
  if not outline.Contains(q):outside.append(k)
  pins.append([k,n,x,y,next(i for i,l in enumerate(L) if a.IsOnLayer(l))])
  nets[n].append((r,k,x,y))
for n,P in nets.items():
 if re.search('gnd|vss|earth|^0v$',n,re.I):continue
 for r,k,x,y in P:
  if not re.match('U[0-9]',r):continue
  cs=sorted((round(math.hypot(x-X,y-Y),4),K) for R,K,X,Y in P if re.match('C[0-9]',R))
  if cs:distances.append([n,k,*cs[0]])
tracks=collections.defaultdict(list)
for a in b.GetTracks():
 if not isinstance(a,p.PCB_VIA):tracks[a.GetNetname()].append([a.GetLength()/1e6,a.GetWidth()/1e6,L.index(a.GetLayer())+1])
m.update(outline=ok,outside=outside,nearestCap=distances,netMetrics={n:[round(sum(t[0] for t in T),4),min(t[1] for t in T),max(t[1] for t in T),sorted(set(t[2] for t in T))] for n,T in tracks.items()})
Path('grade/verified.json').write_text(json.dumps(dict(pcb=hashlib.sha256(f.read_bytes()).hexdigest(),layers=len(L),probes=pins,expected_pth=pth+m['vias'],metrics=m),indent=1))

