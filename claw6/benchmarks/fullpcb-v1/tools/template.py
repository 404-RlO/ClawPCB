"""KiCad 10. No layout or routing. The tray is an off-board parts list."""
import pcbnew as k
import wx
_previous=wx.Log.SetActiveTarget(wx.LogStderr())
from pathlib import Path
import sys,re,os,json,csv,hashlib,shutil,collections,math
base=Path(__file__).resolve().parents[1]
def load(p):return json.loads(p.read_bytes().decode('utf-8-sig'))
def save(p,x):p.write_text(json.dumps(x,indent=2,ensure_ascii=False),encoding='utf8')
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def uid(x):return x.m_Uuid.AsString()
def xy(x):return [x.x,x.y]
def pose(f):return [*xy(f.GetPosition()),round(f.GetOrientationDegrees(),6),f.GetLayer()]
def pins(b):
 return sorted((uid(f),f.GetReference(),f.GetValue(),f.GetFPIDAsString(),sorted((uid(p),p.GetNumber(),p.GetNetname(),int(p.GetAttribute()),xy(p.GetDrillSize()),xy(p.GetSize())) for p in f.Pads())) for f in b.GetFootprints())
def fixed(f):
 if f.IsLocked():return 'source_lock'
 if any(g.GetLayer()==k.Edge_Cuts for g in f.GraphicalItems()):return 'edge_cuts'
 if re.search(r'(?i)mounting[ _-]*hole|fiducial|M[0-9][._-]CLEARANCE',f.GetFPIDAsString()) or re.fullmatch(r'(?i)(?:H|Hole)\d+',f.GetReference()) and any(p.GetDrillSize().x for p in f.Pads()):return 'mechanical'
 if len(list(f.Pads())) and all(p.GetAttribute()==k.PAD_ATTRIB_NPTH for p in f.Pads()):return 'mechanical'
 return ''
def constraints(b):
 return [b.GetCopperLayerCount(),sorted(uid(x) for x in b.GetDrawings() if x.GetLayer()==k.Edge_Cuts),sorted(uid(x) for x in b.Zones() if x.GetIsRuleArea()),sorted((uid(f),uid(z)) for f in b.GetFootprints() for z in f.Zones() if z.GetIsRuleArea())]
def make(split,i):
 v=base/'vault'/split/i; x=load(v/'pairing.json')
 tmp=base/'tmp'/split/i;dest=base/'work'/split/i
 dest.mkdir(exist_ok=True,parents=True)
 for p in (v/'original').rglob('*'):
  if p.is_file() and p.suffix in ('.kicad_sch','.kicad_pro','.kicad_dru'):
   out=dest/p.relative_to(v/'original');out.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(p,out)
 pro=next(dest.glob('*.kicad_pro'));cfg=load(pro)
 for key in ('viewports','3dviewports'): 
  if key in cfg.get('board',{}):cfg['board'][key]=[]
 for key in ('pcbnew','schematic'):
  if 'last_paths' in cfg.get(key,{}):cfg[key]['last_paths']={}
 if 'filename' in cfg.get('meta',{}):cfg['meta']['filename']=pro.name
 save(pro,cfg)
 pcb=tmp/x['pcb']; assert sha(pcb)==load(v/'baseline.json')['normalized']
 b=k.LoadBoard(str(pcb)); orig=pins(b); limits=constraints(b)
 outline=b.GetBoardEdgesBoundingBox()
 parts=sorted(list(b.GetFootprints()),key=lambda f:(f.GetReference(),uid(f)))
 locks={uid(f):fixed(f) for f in parts if fixed(f)}
 anchor={uid(f):pose(f) for f in parts if uid(f) in locks}
 for g in list(b.Groups()):g.RemoveAll()
 for g in list(b.Groups()):b.Delete(g)
 for t in list(b.GetTracks()):b.Delete(t)
 for t in list(b.GetDrawings()):
  if t.GetLayer()!=k.Edge_Cuts:b.Delete(t)
 for z in list(b.Zones()):
  if not z.GetIsRuleArea():b.Delete(z)
  else:z.UnFill()
 for f in parts:
  for z in list(f.Zones()):
   if not z.GetIsRuleArea():raise ValueError('non-rule local zone')
   z.UnFill()
  if uid(f) in locks:f.SetLocked(True);continue
  if f.IsFlipped():f.Flip(f.GetPosition(),k.FLIP_DIRECTION_TOP_BOTTOM)
  f.SetOrientationDegrees(0)
  for fld in f.GetFields():
   fld.SetFPRelativePosition(k.VECTOR2I(0,0));fld.SetTextAngleDegrees(0)
  f.SetLocked(False)
 # A repeatable shelf outside Edge.Cuts sorted only by designator, not net or connectivity.
 movable=[f for f in parts if uid(f) not in locks];assert movable
 left=outline.GetRight()+k.FromMM(30); top=outline.GetTop()
 cx=left;cy=top;row=0
 for n,f in enumerate(movable):
  box=f.GetBoundingBox()
  if cx>left and cx-left+box.GetWidth()>k.FromMM(190):
   cx=left;cy+=row+k.FromMM(6);row=0
  f.Move(k.VECTOR2I(cx-box.GetLeft(),cy-box.GetTop()))
  cx+=box.GetWidth()+k.FromMM(6);row=max(row,box.GetHeight())
  f.SetNeedsPlaced(True)
 assert k.SaveBoard(str(dest/x['pcb']),b,True)
 check=k.LoadBoard(str(dest/x['pcb']))
 assert pins(check)==orig, 'pins'
 assert constraints(check)==limits, 'constraints'
 assert not list(check.GetTracks()) and not list(check.Groups())
 assert all(t.GetLayer()==k.Edge_Cuts for t in check.GetDrawings())
 assert all(z.GetIsRuleArea() for z in check.Zones())
 assert {uid(f):pose(f) for f in check.GetFootprints() if f.IsLocked()}==anchor,'locks'
 assert not re.search(r'(?m)^\s*\((?:filled_polygon|fill_segments|segment|via)\s', (dest/x['pcb']).read_text(encoding='utf8'))
 items=[]
 for f in sorted(list(check.GetFootprints()),key=lambda f:(f.GetReference(),uid(f))):
  if uid(f) not in locks:
   assert f.GetLayer()==k.F_Cu and abs(f.GetOrientationDegrees())<0.00001
   assert f.GetBoundingBox().GetLeft()>outline.GetRight(), 'tray'
  items.append(dict(ref=f.GetReference(),value=f.GetValue(),footprint=f.GetFPIDAsString(),uuid=uid(f),locked=locks.get(uid(f),''),position_nm_angle_layer=pose(f),pads=[dict(pin=p.GetNumber(),net=p.GetNetname(),uuid=uid(p)) for p in f.Pads()]))
 with open(dest/'bom.csv','w',encoding='utf-8-sig',newline='') as fp:
  w=csv.writer(fp);w.writerow(['位号','值','封装','固定原因','封装UUID'])
  for r in items:w.writerow([r[a] for a in ('ref','value','footprint','locked','uuid')])
 task=dict(version='fullpcb-v1',id=i,schematic=x['sch'],pcb=x['pcb'],project=pro.name,layers=limits[0],board_edges_bbox_mm=[k.ToMM(y) for y in [outline.GetLeft(),outline.GetTop(),outline.GetRight(),outline.GetBottom()]],movable=len(movable),fixed=len(locks),rule_areas=len(limits[2]),parts=items)
 save(dest/'task.json',task)
 save(v/'blank-check.json',dict(components=len(items),pads=sum(len(a['pads']) for a in items),limits=limits,tracks=0,free_copper=0,fixed=len(locks),movable=len(movable),pins_equal=True,locks_equal=True,sha256=sha(dest/x['pcb'])))
 print(i if split=='dev' else 'sealed',len(locks),len(movable),flush=True)
if __name__=='__main__':make(*sys.argv[1:])

