"""Constrained multi-net escape from the native B10 T245L. Millimetres."""
from pathlib import Path
import sys
folder=Path(__file__).resolve().parent
sys.path.insert(0,str(folder.parent/'b10_dual'))
from dual import *
from pcb_direction import merged_runs
from shapely import Point, LineString, STRtree, box, from_wkb
prior=home/'dual01'
template=prior/'T245L-initial.epcb2'
start=prior/'T245L/pcb/PCB.epcb2'
ref=home/'phase2/Reference/pcb/PCB.epcb2'
receipt=verify(prior,'T245L',start)
assert receipt['sha']==load(prior/'metrics.json')['balanced']['board_sha256']
tdata=read(start)
baseline=unpack(tdata)
assert frozen(unpack(read(template)),set())==frozen(baseline,set())
assert sha(ref)==load(prior/'metrics.json')['human']['board_sha256']
sync,power,vdd='C_VSYNC','C_PWDN','VDD'
lanes=[R,B,D,L]
edited=set(lanes)|{sync,power,vdd}
# Keep the same connector escapes and U13 CS. Replace just the selected spans.
tails={n:[t for t in baseline[0] if t[0]==n and min(t[3],t[5])>50] for n in lanes}
def replace_track(t):
 n,l,x,y,u,v,*_=t
 if n in lanes:return True
 if n==vdd:return (x,y) in {(52.125,28.9),(52.125,27.4),(50.525,25.8),(50.525,21.4)}
 if n in {sync,power} and l==2:return min(y,v)<33 and max(y,v)>8
 return False
def replace_via(t):
 n,x,y,*_=t
 return n in lanes or (n==vdd and (x,y)in {(50.525,21.4),(50.525,25.8)})
kept=[[t for t in things if not remove(t)]for things,remove in zip(baseline,(replace_track,replace_via))]
assert Counter(t[0] for t in baseline[0] if replace_track(t) and t[0]not in lanes)==Counter({sync:5,power:5,vdd:4})
background=list(shapes(kept))
for refname,n,x,y,w,h,t,_ in land:
 background.append((n,0 if t else 1,box(x-w/2,y-h/2,x+w/2,y+h/2),0))
spatial=STRtree([t[2]for t in background])
legend=from_wkb((prior/'T245L-reopen-GTO.wkb').read_bytes())
@lru_cache(None)
def nearby(row):
 n,l,g,r=row
 if l==0 and legend.distance(g)<.30:return f'ink {n} {g}'
 for j in spatial.query(g,predicate='dwithin',distance=r+.6):
  m,k,h,s=background[j]
  if k and l and k!=l:continue
  if n==m and (l or s):continue
  dist=g.distance(h)-r-s
  if dist < (.2032 if not l or (not k and s) else .1778)-1e-6:
   return f'{n} v {m} {g} {h} gap {dist:.4f}'
@lru_cache(None)
def between(p,q):
 n,l,g,r=p;m,k,h,s=q
 if n==m or (l and k and l!=k):return
 dist=g.distance(h)-r-s
 if dist<(.2032 if not k or not l else .1778)-1e-6:return f'{n} v {m} {g} {h} gap {dist:.4f}'
def errors(parts):
 rows=list(shapes(parts))
 loc=STRtree([q[2]for q in rows])
 for i,row in enumerate(rows):
  issue=nearby(row)
  if issue:yield issue
  for j in loc.query(row[2],predicate='dwithin',distance=row[3]+.53):
   if j>=i:continue
   issue=between(row,rows[j])
   if issue:yield issue

def plan(side=52.72,pitch=.41,stem=49.52,step=.39,mid=36.7,space=.53,radius=.65,
         cd=25.15,cs=24.48,at=50.65,sync_y=23.2,vs=.50,mode='bend'):
 lines=[];holes=[]
 def route(n,l,points):
  for (x,y),(u,v) in pairwise(points):
   dx,dy=abs(x-u),abs(y-v)
   if max(dx,dy)<1e-6:continue
   assert min(dx,dy)<1e-5 or abs(dx-dy)<1e-5,(n,x,y,u,v)
   lines.append([n,l,*[round(j,5)for j in (x,y,u,v)],9 if n==vdd else 8,0])
 def via(n,x,y):
  holes.append([n,round(x,5),round(y,5),25,15])
 route(vdd,1,[(52.125,28.9),(52.125,22.55),(50.975,21.4),(49.025,21.4)])
 for n,x,h,u,y,end in [(sync,48.725,33.2,52.125,sync_y,7.8),(power,49.125,34.1,52.825,sync_y+vs,16.8)]:
  route(n,2,[(x,h),(x,y+.45),(x+.45,y),(u-.45,y),(u,y-.45),(u,end)])
 tx=51.33
 heads={
 R:[(47.725,26.5),(47.725,26.9),(48.605,27.78),(49.805,27.78)],
 B:[(49.725,28.5),(50.025,28.5),(50.695,27.83)],
 D:[(47.225,26.5),(47.225,cd+.30),(47.525,cd),(49.95,cd)],
 L:[(46.725,26.5),(46.725,cs+.50),(47.225,cs),(at,cs)]}
 for i,n in enumerate(lanes):
  x=stem+i*step;u=side+i*pitch;z=mid-i*space
  route(n,1,heads[n]);a,b=heads[n][-1];via(n,a,b)
  p=[(a,b)]
  if n==R:p.append((x,b+a-x))
  if n==B:p.append((x,b+a-x))
  if n in (D,L):
   j=tx if n==D else tx+.395
   level=28.13 if n==D else 28.30
   p.extend([(j,b+j-a),(j,level),(x,level+j-x)])
  if mode=='direct':
   p.extend([(x,mid-i*.19),(u,mid-i*.19+u-x)])
  else:
   p.extend([(x,z-radius),(x+radius,z),(u-radius,z),(u,z+radius)])
  y=53.13+i*.99
  c=.48+i*.38
  p.extend([(u,y-c),(u-c,y)])
  # Original four CN11 exits, including their vias.
  tail=tails[n]
  assert abs(tail[1][3]-y)<.0001
  p.append(tuple(tail[1][4:6]))
  route(n,2,p);lines.extend(tail[2:])
  holes.extend([t for t in baseline[1] if t[0]==n and t[2]>50])
 return [lines,holes]
def compose(delta):return [k+t for k,t in zip(kept,delta)]





