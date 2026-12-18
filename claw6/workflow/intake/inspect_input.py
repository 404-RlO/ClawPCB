"""Inspect only development inputs. Report board copper counts without path geometry."""
from pathlib import Path
import collections,hashlib,json,sys,os
import pcbnew as p
import wx,atexit
sink=wx.LogStderr();old=wx.Log.SetActiveTarget(sink);atexit.register(wx.Log.FlushActive)
base=Path(os.environ['CLAW5_HOME'])/'benchmark'
cfg=json.loads(Path(sys.argv[1]).read_text(encoding='utf-8-sig'))
id=cfg['case']
spec=json.loads((base/'constraints/K.lock.json').read_text())[id]
assert spec['split']=='dev' and spec['mode']=='A' and spec['layers']==2
case=base/'cases'/id
assert {f.name:hashlib.sha256(f.read_bytes()).hexdigest() for f in case.iterdir() if f.is_file()}==spec['inputs']
b=p.LoadBoard(str(case/'board.kicad_pcb'))
assert b.GetCopperLayerCount()==2
def copper(item):return item.GetLayer() in (p.F_Cu,p.B_Cu)
traces=len(list(b.GetTracks()))
graphics=collections.Counter((b.GetLayerName(d.GetLayer()),d.GetClass(),bool(d.GetNetname())) for d in b.GetDrawings() if copper(d))
status='BLOCK' if graphics or traces else 'CLEAR'
print(json.dumps(dict(id=id,inputs=spec['inputs'],tracks=traces,board_copper_drawings=[dict(layer=l,kind=k,net_assigned=v,count=c) for (l,k,v),c in sorted(graphics.items())],zones=len(list(b.Zones())),status=status),indent=2))
