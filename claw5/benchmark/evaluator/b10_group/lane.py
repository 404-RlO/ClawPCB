"""Group-aware B10 refinement. Physical input is the saved S245L, in mm."""
from pathlib import Path
import sys
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'b10_escape'))
from run_escape import *
from pcb_bundle_diagonal import evaluate
from pcb_route_quality import tangent
from pcb_stairs import is_step
import math,shapely as sh
from shapely import STRtree,LineString,Point
from functools import lru_cache
src=home/'escape02'
init=src/'S245L-initial.epcb2'
board=src/'S245L/pcb/PCB.epcb2'
ev=verify(src,'S245L',board)
before=unpack(read(board))
assert ev['sha']==load(src/'metrics.json')['S']['sha']
assert frozen(before,set())==frozen(unpack(read(init)),set())
planes=from_wkb((src/'S245L-reopen-GTO.wkb').read_bytes())
families=[lanes,CAM,SHARED,{'IO_CTRL1','IO_CTRL2','IO_CTRL3','IO_CTRL4'}]
def diag(parts):
 return evaluate(traces(parts),families)
def local(parts,which):
 return [[q for q in ts if q[0]in which]for ts in parts]
def apart(parts,which):return [[q for q in ts if q[0]not in which]for ts in parts]
def join(p,q):return [a+b for a,b in zip(p,q)]
def obstacles(parts):
 result=list(shapes(parts))
 for _,n,x,y,w,h,t,_ in land:
  result.append((n,0 if t else 1,box(x-w/2,y-h/2,x+w/2,y+h/2),0))
 return result
def make_check(fixed):
 static=obstacles(fixed);idx=STRtree([q[2]for q in static])
 @lru_cache(50000)
 def conflict(q):
  n,l,g,r=q
  if not l and planes.distance(g)<.30:return 'legend'
  for j in idx.query(g,predicate='dwithin',distance=r+.58):
   m,k,h,s=static[j]
   if l and k and k!=l:continue
   if n==m and (l or s):continue
   if g.distance(h)<r+s+(.2032 if not l or (not k and s) else .1778)-1e-6:return m or 'unassigned-pad'
 return conflict
outside=apart(before,TARGET)
check=make_check(outside)
def collision(delta):
 rows=list(shapes(delta))
 index=STRtree([q[2]for q in rows])
 for i,q in enumerate(rows):
  bad=check(q)
  if bad:return q[0],bad,str(q[2])
  for j in index.query(q[2],predicate='dwithin',distance=q[3]+.54):
   if j>=i:continue
   error=between(q,rows[j])
   if error:return error

def path(n,l,points,w=8):
 for a,b in pairwise(points):
  if math.dist(a,b)<1e-6:continue
  p=[round(v,5)for v in (*a,*b)]
  assert direction(p[:2],p[2:])is not None,(n,p)
  yield [n,l,*p,w,0]

def bundle(rail=52.48,pitch=.41,level=52.79,space=.99,cut=2.3,spread=.24,
           lead=51.8,chip=35.725,passage=35.75,cs_cut=.30):
 """Retain all four U17 exits. Compress the common elbow and negotiate CN11 via locations."""
 parts=local(before,TARGET)
 keep=[t for t in parts[0] if (t[0]!=C and max(t[3],t[5])<31)or(t[0]==C and t[1]==1 and t[2]>44)]
 vias=[t for t in parts[1]if t[2]<50]
 for i,n in enumerate(lanes):
  a=next(t[2:4]for t in parts[0]if t[0]==n and t[1]==2 and t[3]<31 and t[5]>31)
  x=rail+i*pitch;y=level+i*space
  z=passage-i*.19
  k=cut+i*spread
  p=[a,(a[0],z),(x,z+x-a[0]),(x,y-k),(x-k,y)]
  u=32.125+[1,0,2,3][i]*1.25
  if n==R:v=y
  elif n==B:v=min(y,53.30)
  else:v=56.10
  if abs(y-v)>1e-5:p.append((u+abs(v-y),y))
  p.append((u,v))
  keep.extend(path(n,2,p))
  vias.append([n,u,round(v,5),25,15])
  keep.extend(path(n,1,[(u,v),(u,54.7)]))
 # U13's CS follows the four LCD rails up to the shared corner.
 keep.extend(path(C,2,[(46.925,45.8),(46.925,lead-cs_cut),(46.925-cs_cut,lead),
                       (chip+abs(lead-51.8),lead),(chip,51.8)]))
 keep.extend(path(C,1,[(chip,51.8),(33.925,51.8)]))
 vias.append([C,chip,51.8,25,15])
 return [keep,vias]

def compare(t):
 p=join(outside,t)
 print('collision',collision(t),'local',group(p,TARGET),'eight',group(p,TARGET|SHARED)['crossings'])
 print('diag',[(r['net'],round(r['length'],2),round(r['support'],2))for r in diag(t)['runs']])
 print('external',actual(local(p,edited)))



