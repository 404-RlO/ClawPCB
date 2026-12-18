"""Candidate structure precheck. Use only KiCad 10's Python."""
from pathlib import Path
import sys,json,collections,math,hashlib
import pcbnew as k
import wx
log=wx.Log.SetActiveTarget(wx.LogStderr())
def key(x):return x.m_Uuid.AsString()
def xy(p):return (p.x,p.y)
def padmap(f):
 return sorted((key(p),p.GetNumber(),p.GetNetname(),p.GetAttribute(),xy(p.GetSize()),xy(p.GetDrillSize()),p.GetDrillShape(),p.GetShape()) for p in f.Pads())
def pose(f):return (xy(f.GetPosition()),f.GetLayer(),round(f.GetOrientationDegrees()%360,5))
def fixed_features(b):
 def edge(x):
  if not hasattr(x,'GetStart'):return [key(x),x.GetClass(),xy(x.GetPosition())]
  res=[key(x),x.GetShape(),x.GetWidth(),xy(x.GetStart()),xy(x.GetEnd())]
  if x.GetShape()==k.SHAPE_T_ARC:res.append(xy(x.GetArcMid()))
  if x.GetShape()==k.SHAPE_T_BEZIER:res.extend([xy(x.GetBezierC1()),xy(x.GetBezierC2())])
  return res
 def zone(z):
  return [key(z),z.GetLayerSet().FmtHex(),z.GetDoNotAllowTracks(),z.GetDoNotAllowVias(),z.GetDoNotAllowPads(),z.GetDoNotAllowFootprints(),z.GetDoNotAllowZoneFills(),[xy(z.GetCornerPosition(i)) for i in range(z.GetNumCorners())]]
 items=list(b.GetDrawings())+[g for f in b.GetFootprints() for g in f.GraphicalItems()]
 return [b.GetCopperLayerCount(),sorted(edge(x) for x in items if x.GetLayer()==k.Edge_Cuts),sorted(zone(z) for z in b.Zones() if z.GetIsRuleArea())]
def check(blank,submitted,task,out):
 b,c=[k.LoadBoard(str(Path(p).resolve())) for p in (blank,submitted)]
 errors=[]
 if fixed_features(b)!=fixed_features(c):errors.append('edge/layers/board rule areas')
 a={key(f):f for f in b.GetFootprints()};t={key(f):f for f in c.GetFootprints()}
 if set(a)!=set(t) or len(t)!=len(list(c.GetFootprints())):errors.append('footprint inventory')
 flags={r['uuid']:r['locked'] for r in task['parts']}
 for u in a.keys()&t.keys():
  f,g=a[u],t[u]
  if flags[u] and pose(f)!=pose(g):errors.append('fixed position '+u)
  if not flags[u] and pose(f)[0]==pose(g)[0]:errors.append('in tray '+u)
  if (f.GetReference(),f.GetValue(),f.GetFPIDAsString(),padmap(f))!=(g.GetReference(),g.GetValue(),g.GetFPIDAsString(),padmap(g)):errors.append('identity/pads '+u)
  if sorted(key(z) for z in f.Zones() if z.GetIsRuleArea())!=sorted(key(z) for z in g.Zones() if z.GetIsRuleArea()):errors.append('local rule areas '+u)
 result=dict(issues=errors,parts=len(t),tracks_vias_arcs=len(list(c.GetTracks())))
 Path(out).write_text(json.dumps(result,indent=2),encoding='utf8')
if __name__=='__main__':check(sys.argv[1],sys.argv[2],json.loads(Path(sys.argv[3]).read_bytes()),sys.argv[4])
