import os,json,sys,hashlib
from pathlib import Path
import pcbnew as p
import wx,atexit
sink=wx.LogStderr()
old_logger=wx.Log.SetActiveTarget(sink)
atexit.register(wx.Log.FlushActive)
base=Path(os.environ['CLAW5_HOME'])/'benchmark'
cfg=json.loads(Path('case.json').read_text(encoding='utf-8-sig'))
case=base/'cases'/cfg['case']
spec=json.loads((base/'constraints/K.lock.json').read_text())[cfg['case']]
origin=p.VECTOR2I(*[round(x*1e6) for x in cfg['origin_mm']])
def sha(f):return hashlib.sha256(f.read_bytes()).hexdigest()
assert spec['split']=='dev' and {f.name:sha(f) for f in case.iterdir() if f.is_file()}==spec['inputs']
def load():
 b=p.LoadBoard(str(case/'board.kicad_pcb'))
 assert b.GetCopperLayerCount()==2 and not list(b.GetTracks())
 return b
def vec(v):return (round(v.x/25400,4),round(v.y/25400,4))
def xy(v):return vec(v-origin)
def key(f):return f.GetReference()
def labels(b):
 i=0
 for f in b.GetFootprints():
  k=key(f)
  if k=='REF**':
   if 'MountingHole' in f.GetValue():
    i+=1;k='MH'+str(i)
   else:k='LOGO'
  yield cfg.get('aliases',{}).get(k,k),f
