"""Upper bounds at orthogonal sections of declared copper areas. No paths are generated."""
from math import floor
from itertools import product

def merge(intervals):
 out=[]
 for a,b in sorted(intervals):
  if out and out[-1][1]>=a:out[-1]=(out[-1][0],max(b,out[-1][1]))
  else:out.append((a,b))
 return out

def assess(t,p,lead,issues):
 limits=t['limits'];w=limits['trace'];gap=limits['clearance'];v=limits['via']/2
 report={}
 for role,r in p['roles'].items():
  findings=[]
  for axis in (0,1):
   other=1-axis
   def section(y):
    return merge((b[other],b[other+2]) for b in r['copper'] if b[axis]<=y<=b[axis+2])
   posts={};holes=[]
   def add(net,a,b):
    if net and net not in p['allow_pour']:posts.setdefault(net,[]).append((a,b))
   for n,a,b,l,x,y,_ in p['ports']:
    if role in (a,b):add(n,(x,y)[axis],(x,y)[axis])
   low=min(b[axis] for b in r['boxes']);high=max(b[axis+2] for b in r['boxes'])
   for ref in r['refs']:
    for pin,n,dx,dy,ang,dr,*_ in t['parts'][ref]['pads']:
     add(n,low,high)
     if dr:holes.append((low,high))
   for ref,pose in p['anchor'].items():
    for pin,n,dx,dy,ang,dr,*_ in t['parts'][ref]['pads']:
     coord=pose[axis]+(-1 if pose[2] else 1)*(dx,dy)[axis]
     if dr:holes.append((coord,coord))
     if p['terminals'].get(ref+'.'+pin)==role:add(n,coord,coord)
   holes.extend((a['center'][axis],a['center'][axis]) for a in t['permanent'].values() if a['net'])
   for _,x,y in lead['vias']:
    u,z=(x,y)[axis],(x,y)[other]
    if any(a-v<=z<=b+v for a,b in section(u)):holes.append((u,u))
   bars={1:{},2:{}}
   for net,layer,width,*pts in lead['routes']:
    for a,b in zip(pts,pts[1:]):
     y=a[axis]
     if y!=b[axis]:continue
     lo,hi=sorted((a[other],b[other]))
     if any(lo<=x2 and hi>=x1 for x1,x2 in section(y)):
      bars[layer].setdefault(y,[]).append((lo,hi,width,net))
   def lanes(layer,y):
    free=[(a+w/2,b-w/2) for a,b in section(y) if b-a>=w-.0001]
    for lo,hi,width,_ in bars[layer].get(y,[]):
     d=width/2+gap+w/2-.0001
     free=[(u,z) for a,b in free for u,z in ((a,min(b,lo-d)),(max(a,hi+d),b)) if u<=z]
    return sum(1+floor((z-u+.0001)/(w+gap)) for u,z in free)
   def blocked(layer,y,delta):
    # Full-width bar prevents switching by via in the intervening strip.
    return all(any(lo<=a and hi>=b and delta<v+gap+width/2-.001 for lo,hi,width,_ in bars[layer].get(y,[])) for a,b in section(y))
   cuts={(v,v) for l in bars.values() for v in l}
   for y,z in product(bars[1],bars[2]):
    a,b=sorted([y,z])
    if a==b or section(a)!=section(b) or any(a<=q[i]<=b for q in r['copper'] for i in (axis,axis+2)):continue
    if any(start<=b and end>=a for start,end in holes):continue
    if blocked(1,y,b-a) or blocked(2,z,b-a):cuts.add((y,z))
   for y,z in sorted(cuts):
    a,b=sorted([y,z])
    exempt={v[3] for l,coord in ((1,y),(2,z)) for v in bars[l].get(coord,[])}
    nets=sorted(n for n,points in posts.items() if n not in exempt and any(hi<a for _,hi in points) and any(lo>b for lo,_ in points))
    if not nets:continue
    caps=[lanes(1,y),lanes(2,z)]
    findings.append(dict(axis='xy'[axis],cuts=[y,z],nets=nets,demand=len(nets),capacity=caps,slack=sum(caps)-len(nets)))
  report[role]=sorted(findings,key=lambda a:a['slack'])
  for row in findings:
   if row['slack']<0:issues.append('channel '+role+' '+row['axis']+str(row['cuts'])+' demand '+str(row['demand'])+' capacity '+str(row['capacity']))
 return report
