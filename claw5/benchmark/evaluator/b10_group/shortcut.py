"""Local visibility shortcuts between anchored PCB polylines, on one layer at a time."""
from lane import *
from pcb_refine import paths

SIGNALS={'M_ALERT','M_C','M_SDA','M_SCL','IO_CTRL1','IO_CTRL2','IO_CTRL3','IO_CTRL4',
         'S_RESET#','USB_CTRL','M_RST#','$3N5935','$3N8530','$3N8532','$3N8528','$3N4361','$3N4426'}

def chains(parts,n,l):
 edges=defaultdict(list)
 seg=[]
 for t in parts[0]:
  if t[0]!=n or t[1]!=l:continue
  assert t[6:]==[8,0]
  a,b=tuple(t[2:4]),tuple(t[4:6])
  edges[a].append(b);edges[b].append(a);seg.append((a,b))
 anchors={v for v in edges if len(edges[v])!=2}
 anchors.update((x,y)for m,x,y,*_ in parts[1]if n==m)
 for _,m,x,y,w,h,t,_ in land:
  if m==n and (l==1 or t):
   anchors.update(p for p in edges if abs(p[0]-x)<=w/2+.001 and abs(p[1]-y)<=h/2+.001)
 seen=set()
 for v in sorted(anchors):
  for u in edges.get(v,[]):
   if (v,u)in seen:continue
   route=[v,u]
   while True:
    prev,last=route[-2:]
    seen.update([(prev,last),(last,prev)])
    if last in anchors:break
    route.append(next(q for q in edges[last] if q!=prev))
   yield route
 assert len(seen)==2*len(seg)

def tidy(p):
 out=[]
 for point in p:
  if out and point==out[-1]:continue
  if len(out)>1:
   d,e=direction(out[-2],out[-1]),direction(out[-1],point)
   if None in (d,e) or (d-e)%8 not in (0,1,7):return
   if d==e:out.pop()
  out.append(point)
 return out

def rank(p):
 dirs=[direction(a,b)for a,b in pairwise(p)]
 ds=[math.dist(a,b) for a,b in pairwise(p)]
 return (sum(x<.39999 for x in ds[1:-1]),sum(ds[i]>=2.99999 and d%2 for i,d in enumerate(dirs)),
         len(p)-2,sum(is_step(dirs[i-1],dirs[i],dirs[i+1],ds[i])for i in range(1,len(dirs)-1)),
         sum(x<.39999 for x in ds),round(sum(ds),6))

def simplify(p,clear):
 if len(p)<3:return p
 best=p;cost=rank(p)
 for _ in range(8):
  curr=best
  for i in range(len(curr)-2):
   for j in range(i+2,min(i+12,len(curr))):
    for alt in paths(curr[i],curr[j],step=1):
     r=tidy(curr[:i]+alt+curr[j+1:])
     if not r or len(r)>=len(curr):continue
     key=rank(r)
     if (key>=cost or key[1] or key[-1]>cost[-1]+1e-5 or key[3]>cost[3] or key[4]>cost[4]
       or not clear(alt) or not LineString(r).is_simple):continue
     best=r;cost=key
  if best==curr:break
 return best

def alert(points):
 # The isolated 6.93 mm diagonal can instead turn along the edge of the SCL channel.
 if (51.525,47.4)not in points or (42.225,34.6)not in points:return
 p=[(51.525,47.4),(52.025,47.9),(52.025,49.5),(51.625,49.9),
    (49.075,49.9),(48.425,49.25),(48.425,44.0),(46.425,42),(45.125,42),
    (44.525,41.4),(44.525,36.1),(43.025,34.6),(42.225,34.6)]
 return p if points[0]==p[0]else p[::-1]

def refine(parts):
 changes={}
 for n in sorted(SIGNALS):
  current=local(parts,{n})
  if not current[0]:continue
  outside=apart(parts,{n})
  clear=make_check(outside)
  tracks=[];changeset=[]
  for l in [1,2]:
   def valid(p):
    return all(not clear(q)for q in shapes((list(path(n,l,p)),[])))
   for p in chains(current,n,l):
    r=simplify(p,valid)
    if n=='M_ALERT'and l==2:
     suggestion=alert(p)
     if suggestion and valid(suggestion):r=suggestion
    if r!=p:
     changeset.append(dict(layer=l,old=p,new=r,from_rank=rank(p),to_rank=rank(r)))
    tracks.extend(path(n,l,r))
  if not changeset:continue
  replacement=[tracks,current[1]]
  oldlen=sum(math.dist(t[2:4],t[4:6])for t in current[0])
  newlen=sum(math.dist(t[2:4],t[4:6])for t in replacement[0])
  if newlen>oldlen+.00001 or len(tracks)>len(current[0]):continue
  parts=join(outside,replacement)
  changes[n]=changeset
 return parts,changes



def pair_io(parts):
 # Co-design two exits. Split the single 3.68 mm diagonal into the entry and exit of the pair.
 pair={'IO_CTRL1':[(51.325,29.7),(53.175,27.85),(59.425,27.85),(60.125,27.15),(60.125,15.9)],
       'IO_CTRL2':[(51.625,30.5),(53.625,28.5),(59.925,28.5),(60.525,27.9)]}
 check=make_check(apart(parts,set(pair)))
 items=[t for n,p in pair.items()for t in path(n,2,p)]
 obstacle=list(shapes((items,[])))
 assert not any(check(q) for q in obstacle)
 assert not any(between(a,b)for a,b in combinations(obstacle,2))
 return [[t for t in parts[0]if t[0]not in pair or t[1]!=2]+items,parts[1]]
from itertools import combinations

