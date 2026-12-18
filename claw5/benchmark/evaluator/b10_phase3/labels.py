from cam import *
from place import *
from scipy.spatial import cKDTree
from scipy.optimize import linear_sum_assignment
from PIL import Image,ImageDraw
P.update(json.loads((root/'pos9.json').read_text()))
B=dict(boxes())
i=sys.argv[1];v=[]
for row in (root/('r'+i+'.txt')).read_text().splitlines():
 if not row.strip():continue
 pts=[tuple(map(int,q.split(',')))for q in row.split()[1:]]
 for (x,y,l),(u,z,k)in zip(pts,pts[1:]):
  if l!=k:v.append(s.Point(x/10+.025,y/10).buffer(.32))
g=s.union_all([artwork('D-template',ext) for ext in ['GTS','GTO']]+v)
scale=20
im=Image.new('L',(2000,1200))
d=ImageDraw.Draw(im)
def coords(r):return [(round(x*scale),round(y*scale))for x,y in r.coords]
for part in s.get_parts(g.buffer(.14)):
 d.polygon(coords(part.exterior),fill=1)
 for r in part.interiors:d.polygon(coords(r),fill=0)
for x in (0,97):
 for y in (0,57):d.rectangle((x*20,y*20,x*20+60,y*20+60),fill=1)
arr=np.asarray(im,dtype=int)
acc=np.pad(arr,((1,0),(1,0))).cumsum(0).cumsum(1)
names=list(P);M=len(P);rect=np.array([B[n].bounds for n in names])
centers=(rect[:,0:2]+rect[:,2:4])/2
cache={}
for l in (2,3,4):
 candidates=[]
 for a in (0,90):
  w,h=round((l*.705+.075)*scale),round(1.0*scale)
  if a:w,h=h,w
  iy,ix=np.where((acc[h:,w:]-acc[:-h,w:]-acc[h:,:-w]+acc[:-h,:-w])[::3,::3]==0)
  x=ix*3/scale;y=iy*3/scale
  wh=np.stack((x,y,x+w/scale,y+h/scale,0*x+a),axis=1)
  candidates.append(wh[(x>.32)&(x+w/scale<99.68)&(y>.32)&(y+h/scale<59.68)])
 q=np.vstack(candidates)
 cache[l]=(q,cKDTree((q[:,:2]+q[:,2:4])/2))
def options(i):
 x,y=centers[i];name=names[i]
 Q,t=cache[len(name)]
 dist,index=t.query([x,y],k=min(4000,len(Q)))
 q=Q[index];dx,dy=np.abs((q[:,:2]+q[:,2:4])/2-[x,y]).T
 penalty=(dx**2+dy**2)+np.minimum(dx,dy)*2+.021*q[:,4]
 for k,(a,b,c,d) in enumerate(rect):
  mask=(q[:,0]<c)&(q[:,2]>a)&(q[:,1]<d)&(q[:,3]>b)
  penalty[mask]+= 4 if i==k else 300
 order=np.argsort(penalty)[:2100]
 return q[order],penalty[order]
opts=[options(i)for i in range(M)]
def solve():
 chosen=np.zeros((M,5));cost=np.zeros(M)
 rng=np.random.default_rng(15)
 order=np.argsort([-v[1][70]for v in opts]);best=1e10
 for trial in range(14):
  chosen[:]=0
  for rep in range(3):
   if rep:order=rng.permutation(M)
   for j in order:
    chosen[j]=0
    q,p=opts[j]
    block=chosen[(chosen[:,0]<q[:,2].max()+.09)&(chosen[:,2]>q[:,0].min()-.09)&(chosen[:,1]<q[:,3].max()+.09)&(chosen[:,3]>q[:,1].min()-.09)]
    x,y,u,z,a=q.T
    legal=np.ones(len(q),bool)
    for l,b,r,t,_ in block:legal&=(u+.14<l)|(x>r+.14)|(z+.14<b)|(y>t+.14)
    good=np.flatnonzero(legal)
    if not len(good):cost[j]=1e5;continue
    chosen[j]=q[good[0]];cost[j]=p[good[0]]
  score=cost.sum()+cost.max()*3
  if score<best:best=score;answer=chosen.copy();loss=cost.copy()
  order=np.argsort(-cost*rng.uniform(.1,2,M))
 assert not (loss==1e5).any(),[names[k]for k in np.where(loss==1e5)[0]]
 return answer
chosen=solve()
ans={};dist={}
for i,(n,(x,y,u,w,a))in enumerate(zip(names,chosen)):
 ans[n]=[round(x+.035 if a==0 else u+.115,3),round(y+(.035 if a else -.115),3),int(a)]
 dist[n]=round(math.dist(centers[i],[(x+u)/2,(y+w)/2]),2)
print(sorted(dist.items(),key=lambda r:-r[1])[:12])
(root/(sys.argv[2]+'-optimized.json')).write_text(json.dumps(ans))
