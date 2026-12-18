"""Read only the candidate board, before normalization or removal of routing."""
from collect import *
import wx,pcbnew as k
old=wx.Log.SetActiveTarget(wx.LogStderr())
def check(i,x):
 p=Path(x['dir'])/x['pcb']
 b=k.LoadBoard(str(p))
 gs=collections.defaultdict(list)
 for f in b.GetFootprints():
  for pad in f.Pads():
   if pad.GetNumber() and pad.GetNetname():gs[pad.GetNetname()].append((f.GetReference(),pad.GetNumber()))
 data=groups(gs.values())
 return dict(id=i,sha=sha(p),signature=sig(data),pins=hashlib.sha256(json.dumps(sorted(set(sum(data,[])))).encode()).hexdigest(),layers=b.GetCopperLayerCount(),tracks=len(list(b.GetTracks())))
for m in load(A/'registry.json').values():
 i=m['id'];x=m['record'];f=A/'pins'/(i+'.json')
 if f.exists() and load(f)['sha']==sha(Path(x['dir'])/x['pcb']):continue
 try:save(f,check(i,x))
 except Exception as e:print(i,str(e)[:100],flush=True)
print('raw boards',len(list((A/'pins').glob('*.json'))))
