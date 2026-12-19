"""Run from a single exported case directory with KiCad Python -B."""
import pcbnew as p,wx,json,sys,shutil,subprocess,re,hashlib
from pathlib import Path
sink=wx.LogStderr();old=wx.Log.SetActiveTarget(sink)
def read(x):return json.loads(Path(x).read_text(encoding='utf-8-sig'))
def save(x,v):Path(x).write_text(json.dumps(v,ensure_ascii=False,indent=1),encoding='utf8')
def mm(x):return round(x*1e6)
def pt(x,y):return p.VECTOR2I(mm(x),mm(y))
def xy(q):return [q.x/1e6,q.y/1e6]
def sha(x):return hashlib.sha256(x.read_bytes()).hexdigest()
inp=Path('input').resolve();t=read(inp/'task.json')
tag,*files=sys.argv[1:]
assert re.fullmatch('[a-zA-Z0-9_-]+',tag)
full=bool(re.fullmatch('R(?:0|[1-9][0-9]*)',tag))
if full:
 assert files==['lead.json','a.json','b.json','c.json','d.json']
 if tag!='R0':assert (Path('R'+str(int(tag[1:])-1))/'receipt.json').exists()
else:assert not tag.startswith('R')
out=Path(tag).resolve();out.mkdir()
mods=out/'modules';mods.mkdir()
work=out/'project';shutil.copytree(inp,work)
pcb=work/t['pcb'];b=p.LoadBoard(str(pcb))
L=[p.F_Cu,p.B_Cu] if t['layers']==2 else [p.F_Cu,p.In1_Cu,p.In2_Cu,p.B_Cu]
def layer(i):
 assert 1<=i<=len(L)
 return L[i-1]
F={f.GetReference():f for f in b.GetFootprints()}
assert len(F)==len(t['parts'])
locked={f['ref'] for f in t['parts'] if f['locked']}
placed=set();labels=set()
def net(n):
 assert n and b.FindNet(n),n
 return b.FindNet(n)
data=[]
for file in files:
 shutil.copyfile(file,mods/Path(file).name)
 d=read(mods/Path(file).name);data.append(d)
 assert not set(d)-set('place routes vias zones silk value_silk note'.split())
 for r,x,y,a,*side in d.get('place',[]):
  assert r not in locked|placed,r
  f=F[r];placed.add(r)
  if side:
   assert side[0] in ('F','B')
   if (f.GetLayer()==p.B_Cu)!=(side[0]=='B'):f.Flip(f.GetPosition(),p.FLIP_DIRECTION_LEFT_RIGHT)
  f.SetOrientationDegrees(a);f.SetPosition(pt(x,y))
if full:assert set(F)==locked|placed,set(F)-locked-placed
values=set()
for d in data:
 for r,x,y,*angle in d.get('value_silk',[]):
  assert r not in values and r in F
  values.add(r);v=F[r].Value()
  assert v.IsVisible() and v.GetLayer() in (p.F_SilkS,p.B_SilkS)
  v.SetPosition(pt(x,y))
  if angle:v.SetTextAngle(p.EDA_ANGLE(angle[0],p.DEGREES_T))
 for r,x,y,*angle in d.get('silk',[]):
  assert r not in labels,r
  labels.add(r);q=F[r].Reference();q.SetPosition(pt(x,y))
  if angle:q.SetTextAngle(p.EDA_ANGLE(angle[0],p.DEGREES_T))
 for n,l,w,*points in d.get('routes',[]):
  assert len(points)>=2 and w>0
  for a,z in zip(points,points[1:]):
   assert a!=z,(n,a)
   q=p.PCB_TRACK(b);q.SetLayer(layer(l));q.SetWidth(mm(w));q.SetStart(pt(*a));q.SetEnd(pt(*z));q.SetNet(net(n));b.Add(q)
 for n,x,y,w,h in d.get('vias',[]):
  assert w>h>0
  q=p.PCB_VIA(b);q.SetLayerPair(L[0],L[-1]);q.SetPosition(pt(x,y));q.SetWidth(mm(w));q.SetDrill(mm(h));q.SetNet(net(n));b.Add(q)
 for n,l,c,w,poly,*priority in d.get('zones',[]):
  q=p.ZONE(b);q.SetLayer(layer(l));q.SetNet(net(n));q.SetLocalClearance(mm(c));q.SetMinThickness(mm(w));q.SetPadConnection(p.ZONE_CONNECTION_FULL)
  if priority:q.SetAssignedPriority(priority[0])
  q.Outline().NewOutline()
  for x,y in poly:q.Outline().Append(mm(x),mm(y))
  b.Add(q)
save(out/'pads.json',{r:[[a.GetNumber(),a.GetNetname(),*xy(a.GetPosition()),*xy(a.GetSize()),a.GetOrientationDegrees(),[j+1 for j,l in enumerate(L) if a.IsOnLayer(l)]] for a in f.Pads()] for r,f in F.items()})
assert p.SaveBoard(str(out/'draft.kicad_pcb'),b)
shutil.copyfile(out/'draft.kicad_pcb',pcb)
cli=Path(sys.executable).parent/'kicad-cli.exe'
stats={}
for phase,args in [('refill',['--refill-zones','--save-board']),('reopen',[])]:
 dest=out/(phase+'.json')
 subprocess.run([cli,'pcb','drc','--format','json','--schematic-parity',*args,'-o',dest,pcb.name],cwd=work,capture_output=True,check=True,timeout=300)
 v=read(dest);stats[phase]=[len(v['unconnected_items']),sum(x['severity']=='error' for x in v['violations']),len(v['schematic_parity'])]
for side in ['F','B']:
 subprocess.run([cli,'pcb','export','svg','--page-size-mode','2','--layers',side+'.Cu,'+side+'.Silkscreen,Edge.Cuts','--mode-single','-o',out/(side+'.svg'),pcb.name],cwd=work,capture_output=True,check=True,timeout=180)
print(stats)
save(out/'receipt.json',dict(stats=stats,hashes={str(x.relative_to(out)):sha(x) for x in out.rglob('*') if x.is_file()}))
