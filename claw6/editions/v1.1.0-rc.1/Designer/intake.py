"""Extract constraints from the user's unrouted KiCad project. Never mutate the PCB."""
from pathlib import Path
from common import need,save
import sys,pcbnew as p,wx
sink=wx.LogStderr()
old=wx.Log.SetActiveTarget(sink)
pcb=Path(sys.argv[1]).resolve()
b=p.LoadBoard(str(pcb))
need(b and b.GetCopperLayerCount() in (2,4),'require 2 or 4 copper layers')
need(not list(b.GetTracks()) and all(z.GetIsRuleArea() for z in b.Zones()),
     'supply unrouted board with no copper zones; rule areas are allowed')
outline=p.SHAPE_POLY_SET()
need(b.GetBoardPolygonOutlines(outline,False),'closed board outline required')
box=b.GetBoardEdgesBoundingBox()
parts=[]
for f in b.GetFootprints():
    pads=[dict(pin=a.GetNumber(),net=a.GetNetname(),uuid=a.m_Uuid.AsString(),
               mm=[a.GetPosition().x/1e6,a.GetPosition().y/1e6]) for a in f.Pads()]
    parts.append(dict(uuid=f.m_Uuid.AsString(),ref=f.GetReference(),value=f.GetValue(),
        footprint=f.GetFPIDAsString(),locked=f.IsLocked(),pads=pads,
        pose=[f.GetPosition().x/1e6,f.GetPosition().y/1e6,f.GetOrientationDegrees(),
              'B' if f.GetLayer()==p.B_Cu else 'F']))
need(len({x['ref'] for x in parts})==len(parts) and all(x['ref'] for x in parts),'annotate unique references')
need(any(a['net'] for x in parts for a in x['pads']),'update PCB from schematic before import')
need(any(not x['locked'] for x in parts),'no movable footprints')
save(pcb.parent/'task.json',dict(version='fullpcb-v1',project=pcb.with_suffix('.kicad_pro').name,
    pcb=pcb.name,schematic=pcb.with_suffix('.kicad_sch').name,layers=b.GetCopperLayerCount(),
    movable=sum(not x['locked'] for x in parts),parts=parts,
    board_edges_bbox_mm=[v/1e6 for v in (box.GetLeft(),box.GetTop(),box.GetRight(),box.GetBottom())]))
