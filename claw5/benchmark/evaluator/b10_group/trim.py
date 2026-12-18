"""Constrained whole-board follow-up. Keep explicit copper paths even on poured nets."""
from permute import *
from shapely import hausdorff_distance
from pcb_refine import paths
POWER={'GND','VDD','0','DC','+1V5','+2V8'}
def segments(rows,n,l):
 e=defaultdict(list)
 for i,(m,k,x,y,u,v,w,a)in enumerate(rows):
  if m!=n or k!=l:continue
  assert not a
  p,q=(x,y),(u,v)
  e[p].append((q,i));e[q].append((p,i))
 anchors={p for p in e if len(e[p])!=2}
 for _,m,x,y,w,h,th,_ in land:
  if m==n and (l==1 or th):
   anchors.update(p for p in e if abs(p[0]-x)<=w/2+.001 and abs(p[1]-y)<=h/2+.001)
 anchors.update((x,y) for m,x,y,*_ in p0[1] if m==n)
 seen=set()
 for p in sorted(anchors):
  for q,i in e.get(p,[]):
   if i in seen: continue
   seq=[p,q];ids=[i];seen.add(i)
   while seq[-1] not in anchors:
    u,j=next(a for a in e[seq[-1]] if a[1]!=ids[-1])
    seq.append(u);ids.append(j);seen.add(j)
   if len(seq)>2:yield seq,ids

def neighbors(rows,n,l,w):
 g=[]
 for i,(m,k,x,y,u,v,d,a)in enumerate(rows):
  if m==n and k==l:g.append((i,LineString([(x,y),(u,v)]),d*.0127))
 for m,x,y,d,h in p0[1]:
  if m==n:g.append((-1,Point(x,y),d*.0127))
 for _,m,x,y,b,h,th,_ in land:
  if m==n and (l==1 or th):g.append((-2,box(x-b/2,y-h/2,x+b/2,y+h/2),0))
 index=STRtree([a[1]for a in g])
 def intact(old,new,skip):
  # Any contact with a same-net branch, via or pad must remain at a fixed endpoint.
  caps=sh.union_all([Point(p).buffer(w*.0127+.001)for p in (old.coords[0],old.coords[-1])])
  for j in index.query(old.union(new),predicate='dwithin',distance=1.2):
   i,h,s=g[j]
   if i in skip:continue
   r=s+w*.0127+.0001
   old_hit=old.distance(h)<=r
   if old_hit!=(new.distance(h)<=r):return False
   if old_hit:
    if not (caps.distance(h)<=s+.0001):return False
    if i>=0:
     for point in h.coords:
      if old.distance(Point(point))<.00001 and new.distance(Point(point))>.00001:return False
    if i<0 and not any(Point(p).distance(h)<=s+.001 for p in (old.coords[0],old.coords[-1])):return False
  return True
 return intact

def proposal_for(rows,n,l,clear):
 width=next(t[6]for t in rows if t[0]==n)
 intact=neighbors(rows,n,l,width)
 opts=[]
 for seq,ids in segments(rows,n,l):
  prev=rank(seq)
  for i in range(len(seq)-2):
   for j in range(i+2,min(i+12,len(seq))):
    if seq[i]==seq[j]:continue
    for attempt in paths(seq[i],seq[j],step=1):
     alt=[tuple(round(x,5)for x in point)for point in attempt]
     new=tidy(seq[:i]+alt+seq[j+1:])
     if not new or len(new)>=len(seq) or len(new)<2:continue
     v=rank(new)
     if v[0]>prev[0] or v[1]>prev[1] or v[3]>prev[3] or v[4]>prev[4] or v[5]>prev[5]+1e-5:continue
     oldline=LineString(seq);newline=LineString(new)
     if not newline.is_simple or hausdorff_distance(oldline,newline,densify=.15)>1.75:continue
     # Restrict the new route to the previous local bounding box.
     a,b,c,d=oldline.bounds
     if not box(a-.001,b-.001,c+.001,d+.001).covers(newline):continue
     newrows=list(path(n,l,new,width))
     if any(clear(q)for q in shapes((newrows,[]))):continue
     if not intact(oldline,newline,set(ids)):continue
     # Keep long diagonals frozen even if another long run could replace one.
     long=lambda p:{(a,b)for a,b in pairwise(p)if direction(a,b)%2 and math.dist(a,b)>=2.99999}
     if long(new)-long(seq):continue
     def diagonal(p):return sum(math.dist(a,b) for a,b in pairwise(p)if direction(a,b)%2)
     increase=diagonal(new)-diagonal(seq)
     opts.append(((v[0]-prev[0],len(new)-len(seq),v[3]-prev[3],increase,v[5]-prev[5]),ids,newrows,
      dict(layer=l,old=seq,new=new,width=width,saved=round(prev[5]-v[5],5))))
 return sorted(opts,key=lambda o:o[0])
def cleanup(parts):
 changes=defaultdict(list)
 for n in sorted(POWER):
  check=make_check(apart(parts,{n}))
  for l in (1,2):
   while True:
    opts=proposal_for(parts[0],n,l,check)
    for cost,ids,newrows,record in opts:
     result=[[q for i,q in enumerate(parts[0])if i not in ids]+newrows,parts[1]]
     if geom(result)[0]['hv_pct']<=85.2:continue
     changes[n].append(record);parts=result
     break
    else:break
 return parts,changes
if __name__=='__main__':
 sample=assemble(load(home/sys.argv[1]/'selection.json')['selected'])
 parts,log=cleanup(sample)
 print(geom(parts)[0]['hv_pct'],[(n,len(v),sum(len(z['old'])-len(z['new'])for z in v),round(sum(z['saved']for z in v),3))for n,v in log.items()])
 for n,v in log.items():
  for z in v:print(n,z['old'],'->',z['new'])

