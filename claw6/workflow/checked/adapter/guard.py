"""Per-role geometry and local terminals. No peer submission or generated routing."""
import itertools,math,json,sys
from pathlib import Path
from shapely.geometry import Polygon,Point,LineString,box
from shapely.ops import unary_union
def get(f):return json.loads(Path(f).read_text(encoding='utf-8-sig'))
def xy_term(t,poses,ref,pin):
 x,y,rot=poses[ref];s=-1 if rot else 1
 a=next(a for a in t['parts'][ref]['pads'] if a[0]==pin)
 return (x+s*a[2],y+s*a[3])
def inspect_role(role,plan,t,m,lib,contract):
 anchors=plan['anchor'];poses={**anchors,**m['place']};errs=[];present=set();hits=[]
 radius=t.get('limits',{}).get('via',24)/2
 W,H,r=t['size_mil']
 edge=box(r,r,W-r,H-r).buffer(r) if r else box(0,0,W,H)
 keep=[(z,Polygon(z['polygon'])) for z in t['zones'] if z['keepout']]
 for face,layer in [('F',1),('B',t['layers'])]:
  bodies={}
  for k in [*poses,*t['permanent']]:
   x,y,a=poses.get(k,[0,0,0])
   paths=lib[a].get(face,{}).get(k)
   if not paths:continue
   present.add(k);shape=unary_union([Polygon([(x+u,y+v) for u,v in ps]) for ps in paths])
   if shape.is_empty or not shape.is_valid:raise ValueError('invalid courtyard '+k)
   bodies[k]=shape
   if k in m['place']:
    if not any(box(*v).covers(shape) for v in plan['roles'][role]['boxes']):errs.append('courtyard outside module '+k)
   if k in poses and k not in t.get('fixed',{}) and not edge.covers(shape):errs.append('courtyard beyond edge '+k)
   for z,g in keep:
    if z.get('bodies') and layer in z.get('layers',[z.get('layer')]) and z.get('owner')!=k and g.intersects(shape):errs.append('body keepout '+k)
  for k,j in itertools.combinations(bodies,2):
   section=bodies[k].intersection(bodies[j])
   if section.area>1e-6:
    hits.append(dict(parts=[k,j],side=face,mm2=round(section.area*.0254**2,6),bounds=list(section.bounds)))
    errs.append('courtyard overlap '+k+' / '+j)
 missing=sorted((set(poses)|{k for k,v in t['permanent'].items() if v.get('pad')})-present)
 terminals={};wires={};vias={}
 def add(n,key,loc,l=1):terminals.setdefault(n,[]).append((key,loc,l))
 for k,v in contract['pads'].items():
  if v['owner']!=role:continue
  ref,pin=k.split('.',1)
  pad=next(q for q in t['parts'][ref]['pads'] if q[0]==pin)
  add(v['net'],k,xy_term(t,poses,ref,pin),0 if pad[5] and pad[1] else 1)
 for i,(n,a,b,l,x,y,w) in enumerate(plan['ports']):
  if role in [a,b]:add(n,'port'+str(i+1),(x,y),l)
 for i,(n,l,width,*pts) in enumerate(m['routes']):
  obj=LineString(pts);wires.setdefault(n,[]).append((l,obj,width/2))
  if not edge.covers(obj.buffer(width/2)):errs.append('track beyond edge '+str(i))
  for z,g in keep:
   if z.get('tracks',True) and l in z.get('layers',[z.get('layer')]) and obj.distance(g)<=width/2:errs.append('track keepout '+str(i))
 for i,(n,x,y) in enumerate(m['vias']):
  pt=Point(x,y);vias.setdefault(n,[]).append(pt)
  if not edge.covers(pt.buffer(radius)):errs.append('via beyond edge '+str(i))
  for z,g in keep:
   if z.get('vias',True) and pt.distance(g)<=radius:errs.append('via keepout '+str(i))
  for k in poses:
   for pin,net,dx,dy,ang,hole,shape in t['parts'][k]['pads']:
    if shape[0]!='PAD':continue
    px,py=xy_term(t,poses,k,pin)
    w,h=shape[1:3]
    if ang%180:w,h=h,w
    if box(px-w/2,py-h/2,px+w/2,py+h/2).distance(pt)<radius-.001:errs.append('via on pad '+str(i)+' / '+k+'.'+pin)
 # Optional exclusive area for all role copper. Public trunks and the declared ports can extend into it.
 areas=plan['roles'].get(role,{}).get('copper',[])
 if areas:
  boundary=unary_union([box(*area) for area in areas])
  for n,shapes in wires.items():
   for l,obj,w in shapes:
    if not boundary.covers(obj.buffer(w)):errs.append('outside copper area '+n+' L'+str(l))
  for n,pts in vias.items():
   if any(not boundary.covers(pt.buffer(radius)) for pt in pts):errs.append('via outside copper area '+n)
 # Signal continuity through actual touching tracks and through-vias. Ground pours require native verification.
 pending=[];groups={}
 for n,points in terminals.items():
  if len(points)<2:continue
  if n in plan.get('allow_pour',['GND']) and any(z['net']==n and not z['keepout'] for z in t['zones']):
   pending.append(n);continue
  items=wires.get(n,[])+[(0,v,radius) for v in vias.get(n,[])]+[(l,Point(pt),0) for k,pt,l in points]
  roots=list(range(len(items)))
  def root(i):
   while roots[i]!=i:i=roots[i]
   return i
  for i,j in itertools.combinations(range(len(items)),2):
   la,a,r1=items[i];lb,b,r2=items[j]
   if la and lb and la!=lb:continue
   if a.distance(b)<=r1+r2+.001:roots[root(i)]=root(j)
  result={}
  for i,(k,pt,l) in enumerate(points):result.setdefault(root(len(items)-len(points)+i),[]).append(k)
  groups[n]=list(result.values())
  if len(result)>1:errs.append('split terminals '+n+' '+str(groups[n]))
 distances=[]
 for ref,pad,other,otherpad,budget in plan.get('near',[]):
  if ref not in m['place'] and not (role=='lead' and ref in anchors):continue
  a=xy_term(t,poses,ref,pad);b=xy_term(t,poses,other,otherpad)
  dist=math.dist(a,b)*.0254
  distances.append([ref+'.'+pad,other+'.'+otherpad,round(dist,3),budget])
  if dist>budget:errs.append('exceeds assigned distance '+ref+' / '+other)
 return dict(role=role,courtyards=len(present),missing=missing,hits=hits,issues=errs,distances_mm=distances,groups=groups,awaiting_fill=pending)
def run(role):
 p=get('plan.json');t=get('input/task.json')
 assert role in [*p['roles'],'lead','@plan']
 m=get('modules/'+role+'.json') if role!='@plan' else dict(place={},routes=[],vias=[])
 lib={0:get('local-courts.json'),180:get('local-courts-180.json')}
 return inspect_role(role,p,t,m,lib,get('dispatch.json')['contract'] if role!='@plan' else {'pads':{}})
if __name__=='__main__':print(json.dumps(run(sys.argv[1]),ensure_ascii=True))
