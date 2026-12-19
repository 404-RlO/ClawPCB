import sys,json,hashlib,wx,pcbnew as p
from pathlib import Path
sink=wx.LogStderr();old=wx.Log.SetActiveTarget(sink)
f=Path('grade/candidate/board.kicad_pcb').resolve();b=p.LoadBoard(str(f))
L=[p.F_Cu,p.B_Cu] if b.GetCopperLayerCount()==2 else [p.F_Cu,p.In1_Cu,p.In2_Cu,p.B_Cu]
m=dict(vias=sum(isinstance(t,p.PCB_VIA) for t in b.GetTracks()))
outline=p.SHAPE_POLY_SET();ok=b.GetBoardPolygonOutlines(outline,False)
outside=[];pins=[];pth=0;distances=[];nets={}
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

m.update(outline=ok,outside=outside)
Path('grade/verified.json').write_text(json.dumps(dict(pcb=hashlib.sha256(f.read_bytes()).hexdigest(),layers=len(L),probes=pins,expected_pth=pth+m['vias'],metrics=m),indent=1))
