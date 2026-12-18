"""Evaluate side effects on other networks, including transverse centerline intersections."""
from run_dual import *
from parallel import union
other=[(n,l,g,w) for n,l,g,w in shapes((original[0],[]))if n not in TARGET|SHARED]
near=sh.STRtree([q[2]for q in other])
@lru_cache(None)
def inter(row):
 n,l,g,w=row
 hits=[];over=0
 (x,y),(u,v)=g.coords
 dx,dy=(u-x)/g.length,(v-y)/g.length
 for j in near.query(g,predicate='dwithin',distance=.6):
  m,k,h,s=other[j]
  if k==l:continue
  (a,b),(c,d)=h.coords
  if abs(dx*(d-b)-dy*(c-a))<1e-6:
   if g.distance(h)<w+s:
    start,end=sorted([dx*(a-x)+dy*(b-y),dx*(c-x)+dy*(d-y)])
    over+=max(0,min(end,g.length)-max(start,0))
  else:
   p=g.intersection(h)
   if not p.is_empty:hits.append((n,m,round(p.x,4),round(p.y,4)))
 return hits,over
def impact(parts):
 hits=set();total=0
 for row in shapes((parts[0],[])):
  if row[0] in TARGET:
   xs,o=inter(row);hits.update(xs);total+=o
 counts=Counter(m for n,m,*_ in hits)
 return dict(external=len(hits),signal=sum(v for k,v in counts.items() if k not in ['GND','VDD']),external_overlap=round(total,3),by_net=counts)
if __name__=='__main__':
 print('baseline',impact(original))
 for label in ['J245L','K245L']:print(label,impact(unpack(read(home/'dual01'/label/'pcb/PCB.epcb2'))))
 shortlist={}
 for elbow,pitch,shift,side,gap,outer in product([0,.4,.65],[.43,.5,.6,.67],[35.1,35.6,36.1,36.6,36.9,37.3],[52.45,52.6,52.76],[.93,.97,.99],[37.65,38.05]):
  if not elbow and shift>36.6 or elbow and shift<36.1:continue
  args=dict(y=round(56.1-3*gap,5),fan=33.375,gap=gap,entry=46.925,lead=round(56.1-4*gap,5),via=35.725,pitch=pitch,side=side,shift=shift,elbow=elbow,outer=outer)
  a=flatten(routes(**args))
  if collision(a):continue
  c=impact(a)
  metric=group(a,TARGET)
  if metric['span5']<10 or metric['close_pairs']>2 or metric['overlap_mm']:continue
  row=dict(args=args,impact=c,metrics=metric)
  shortlist.setdefault(bool(elbow),[]).append(row)
 for mode,rs in shortlist.items():
  rs.sort(key=lambda r:(r['impact']['signal'],r['impact']['external'],r['impact']['external_overlap'],-r['metrics']['parallel_pct']))
  print(mode,len(rs),rs[0])
  print('best parallel',max(rs,key=lambda r:r['metrics']['parallel_pct']))

