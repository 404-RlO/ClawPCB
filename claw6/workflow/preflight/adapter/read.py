import os,json,sys,hashlib
from pathlib import Path
import pcbnew as p
from identity import footprint_ids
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

# Tie all exports to the hash-checked board, including subsets without every logo.
def source_ids():
 b=load()
 return footprint_ids(b.GetFootprints(),cfg)
by_id,fixed,permanent=source_ids()

def labels(b):
 seen=set()
 for f in b.GetFootprints():
  uid=f.m_Uuid.AsString()
  if uid not in by_id or uid in seen:
   raise ValueError('unknown or repeated footprint UUID: '+uid)
  seen.add(uid)
  yield by_id[uid],f
