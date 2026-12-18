"""LQ14F-B10, fixed order03 placement. Distances in mm. No native edits in source."""
from pathlib import Path
from itertools import pairwise, product
from collections import Counter, defaultdict
from functools import lru_cache
import math,json,sys,hashlib,shutil,subprocess
import shapely as sh
here=Path(__file__).resolve().parent
repo=here.parents[2]
home=repo/'benchmark/results/LQ14F'
source=home/'order03'
sys.path[:0]=[str(here.parent/k) for k in ['b10_axis','b10_flow','b10_bundle','b10_bus']]+[str(source),str(here.parent),str(repo/'scripts')]
from compare import verify,sha,load
from place import documents,table,pinmap,nets,ox,oy,mm,P,pads,refs
from geometry import bundle_span
from projection import readability
from parallel import parallel
from lq14_quality import analyze
from pcb_route_quality import tangent
from pcb_stairs import direction
R,B,D,L,C='LCD_RST','LCD_BLK','LCD_CD','LCD_CS','CS'
TARGET={R,B,D,L,C}
SHARED={'MISO','MOSI','SCK'}
CAM={f'D_DATA{i}' for i in range(8)}
P.update(load(source/'pos9.json'))
land=list(pads())
def unpack(data):
 tracks=[];vias=[]
 for kind in ('LINE','ARC'):
  for _,a in table(data,kind):
   coords=[round((a[p+axis]-offset)*mm,5) for p in ('start','end')for axis,offset in [('X',ox),('Y',oy)]]
   tracks.append([a['netName'],a['layerId'],*coords,a['width'],a.get('angle',0)])
 for _,a in table(data,'VIA'):
  vias.append([a['netName'],round((a['centerX']-ox)*mm,5),round((a['centerY']-oy)*mm,5),a['viaDiameter'],a['holeDiameter']])
 return tracks,vias

def read(f):return documents(f.read_text(encoding='utf8'))[-1][1]
def frozen(parts,exclude=TARGET):
 return [Counter(tuple(t)for t in ts if t[0]not in exclude)for ts in parts]
def validate(rows):
 assert pinmap(rows)==nets
 assert {refs[k]:[a[x]for x in ('x','y','angle','layerId')] for k,a in table(rows,'COMPONENT')}==load(source/'poses.json')
 for key in ('RULE','RULE_SELECTOR','PAD_NET','POLY','NET'):
  assert dict(table(rows,key))==dict(table(base,key))
 assert frozen(unpack(rows))==frozen(original)
initial=source/'J245L-initial.epcb2'
file=source/'J245L/pcb/PCB.epcb2'
base=read(file)
original=unpack(base)
evidence=verify(source,'J245L',file)
assert evidence['sha']==load(home/'order-final/metrics.json')['scores']['D245']['sha']
validate(read(initial))
assert frozen(unpack(read(initial)),set())==frozen(original,set())
for n in TARGET|SHARED:
 assert {r for r,m,*_ in land if m==n}==({'U17','U13','CN11'} if n in SHARED else {'U17','U13'if n==C else 'CN11'})
assert {t[6]for t in original[0]if t[0]in TARGET}=={8}

def group(parts,group):
 tracks,vias=parts
 lines=[t[:6]for t in tracks if t[0]in group and not t[-1]]
 holes=[t for t in vias if t[0]in group]
 assert {t[0]for t in lines}==group
 edges=defaultdict(list);lengths=Counter()
 for n,l,x,y,u,v,w,a in tracks:
  if n not in group:continue
  lengths[n]+=tangent((x,y),(u,v),a)[2]
  edges[n,l,x,y].append(direction((x,y),(u,v)))
  edges[n,l,u,v].append(direction((u,v),(x,y)))
 bends=sum(len(ds)==2 and (None in ds or (ds[0]-ds[1])%8!=4) for (n,l,x,y),ds in edges.items()if not any(n==m and x==u and y==v for m,u,v,*_ in holes))
 proj=readability(tracks,vias,group)
 return dict(**parallel(lines),**{f'span{k}':bundle_span(lines,k)[0]for k in [3,4,5]},turns=bends,
             length=round(sum(lengths.values()),3),lengths={n:round(d,4)for n,d in lengths.items()},vias=len(holes),
             **{k:proj[k]for k in ['crossings','overlap_mm','min_nn','close_pairs']})

# U17 pad exits and the two vias around the locked power and camera paths are kept.
def routes(pitch=.55,y=51.95,gap=.68,lead=51.22,side=52.55,shift=35.5,via=35.925,entry=47.125,fan=32.615,outer=38.0,elbow=0,chamfer=False,clear_clock=False):
 paths={}
 def put(n,segments):
  paths[n]=[(l,[(round(x,5),round(y,5))for x,y in pts])for l,pts in segments]
 # Keep original U17 escapes, in pin order on L2
 starts={
  R:[(47.725,26.5),(47.725,26.9),(48.625,27.8),(49.825,27.8)],
  B:[(49.725,28.5),(50.025,28.5),(50.725,27.8)],
  D:[(47.225,26.5),(47.225,25.4),(47.425,25.2),(48.025,25.2),(48.225,25.4),(48.225,26.8),(48.525,27.1),(51.125,27.1),(51.425,27.4),(51.425,28.3)],
  L:[(46.725,26.5),(46.725,25.3),(47.225,24.8),(50.825,24.8),(52.525,26.5),(52.525,27.8),(53.025,28.3),(54.325,28.3),(54.825,28.8)]}
 if clear_clock:starts[D][5:9]=[(48.225,26.5),(48.525,26.8),(50.825,26.8),(51.425,27.4)]
 for i,n in enumerate([R,B,D,L]):
  x=side+pitch*i
  h=y+i*gap
  # Constant clearance on nested 45-degree corners.
  cut=.55+i*(pitch+gap-math.sqrt(2)*min(gap,pitch))
  if elbow or chamfer:cut=.48+.38*i
  if n!=L:
   a,b=starts[n][-1]
   stem=49.825+.4*i
   z=shift-i*.20
   path=[(a,b)]+([(stem,b+a-stem)]if i else [])+[(stem,z),(x,z+x-stem)]
   if elbow:
    mid=shift-i*.53
    path[-2:]=[(stem,mid-elbow),(stem+elbow,mid),(x-elbow,mid),(x,mid+elbow)]
   seg=[(1,starts[n])]
  else:
   path=[(60.325,37.3),(60.325-(outer-37.3),outer),(x+.60,outer),(x,outer+.60)]
   seg=[(1,starts[n]),(2,[starts[n][-1],(60.525,28.8)]),(1,[(60.525,28.8),(60.525,32.4),(60.825,32.7),(60.825,36.8),path[0]])]
  path.extend([(x,h-cut),(x-cut,h)])
  if n==R:end=[(fan,h)]+([(33.375,h+33.375-fan)]if fan!=33.375 else [])+[(33.375,54.7)]
  if n==B:
   if h<=53.37:end=[(32.125,h),(32.125,54.7)]
   else:
    path.append((32.125+h-53.3,h))
    end=[(32.125,53.3),(32.125,54.7)]
  if n==D:
   if h>53.37:
    path.extend([(35.175,h),(34.625,h+.55)])
    end=[(34.625,56.1),(34.625,54.7)]
   else:end=[(34.625,h),(34.625,54.7)]
  if n==L:
   c=min(.55,(56.1-h)/2)
   if c>.001:path.append((35.875+c,h))
   if c>.001:path.append((35.875,h+c))
   end=[(35.875,56.1),(35.875,54.7)]
  put(n,seg+[(2,path+[end[0]]),(1,end)])
 put(C,[(1,[(47.725,38),(47.725,45.8-47.725+entry),(entry,45.8)]),
        (2,[(entry,45.8),(entry,lead-.48),(entry-.48,lead)]+([(via+lead-51.8,lead),(via,51.8)] if lead>51.8 else [(via,lead)])),
        (1,[(via,min(51.8,lead))]+([(via+lead-51.8,51.8)] if lead<51.8 else [])+[(33.925,51.8)])])
 return paths

def flatten(paths):
 ts=[];vs=[]
 for n,legs in paths.items():
  for (l,p),(k,q)in pairwise(legs):
   assert k!=l and p[-1]==q[0]
   vs.append([n,*p[-1],25,15])
  for l,p in legs:
   for a,b in pairwise(p):
    assert a!=b and direction(a,b)!=None,(n,a,b)
    ts.append([n,l,*a,*b,8,0])
 return ts,vs
def shapes(parts):
 for n,l,x,y,u,v,w,a in parts[0]:
  yield n,l,sh.LineString([(x,y),(u,v)]),w*.0127
 for n,x,y,w,h in parts[1]:yield n,0,sh.Point(x,y),w*.0127
fixed=[q for q in shapes(original)if q[0] not in TARGET]
for r,n,x,y,w,h,t,_ in land:
 fixed.append((n,0 if t else 1,sh.box(x-w/2,y-h/2,x+w/2,y+h/2),0))
tree=sh.STRtree([q[2]for q in fixed])
ink=sh.from_wkb((source/'J245L-reopen-GTO.wkb').read_bytes())
sh.prepare(ink)
@lru_cache(None)
def single(q):
 n,l,g,r=q
 if not l and ink.distance(g)<.30:return 'ink '+str(q)
 for j in tree.query(g,predicate='dwithin',distance=r+.54):
  m,k,h,s=fixed[j]
  if l and k and k!=l:continue
  if n==m and (l or s):continue
  gap=g.distance(h)-r-s
  if gap<(.203 if not l or (not k and s) else .178)-1e-6:
   return str((n,m,g.wkt,h.wkt,round(gap,3)))
def collision(parts):
 rows=list(shapes(parts))
 for q in rows:
  error=single(q)
  if error:return error
 index=sh.STRtree([q[2]for q in rows])
 for i,(n,l,g,r)in enumerate(rows):
  for j in index.query(g,predicate='dwithin',distance=r+.53):
   if j>=i:continue
   m,k,h,s=rows[j]
   if n==m or l and k and k!=l:continue
   gap=g.distance(h)-r-s
   if gap<(.203 if not l or not k else .178)-1e-6:
    return str((n,m,g.wkt,h.wkt,round(gap,3)))








