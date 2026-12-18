"""Necessary conditions for a proposed assignment. No packing, search or suggested placement."""
from shapely.geometry import Point,Polygon,box,MultiPoint
from shapely.ops import unary_union
from shapely.affinity import translate

def union(paths):
 return unary_union([Polygon(r) for r in paths])

def body(t,lib,pads,key,angle,face):
 paths=lib[angle].get(face,{}).get(key)
 if paths:return union(paths)
 if key in t['permanent']:
  h=t['permanent'][key]
  if h['pad']:return Point(*h['center']).buffer(min(h['pad'])/2)
  return None
 if face!=('B' if t['parts'][key]['back'] else 'F'):return None
 paths=[poly for rings in pads[angle][key].values() for poly in rings]
 return union(paths).convex_hull if paths else None

def obstacles(t,p,lib,pads,side):
 for k in [*p['anchor'],*t['permanent']]:
  x,y,a=p['anchor'].get(k,[0,0,0])
  shape=body(t,lib,pads,k,a,side)
  if shape is not None:yield translate(shape,x,y)

def stats(t,lib,pads,refs):
 return {f:round(sum(g.area for k in refs if (g:=body(t,lib,pads,k,0,f)) is not None),3) for f in ('F','B')}

def assess(t,p,lib,pads,edge,issues):
 results={}
 for role,r in p['roles'].items():
  obs={s:list(obstacles(t,p,lib,pads,s)) for s in ('F','B')}
  space=unary_union([box(*b) for b in r['boxes']])
  area=stats(t,lib,pads,r['refs'])
  results[role]=dict(required_mil2=area,box_mil2=round(space.area,3),empty={})
  for s in area:
   if area[s]>space.area+.01:issues.append('total body area exceeds boxes '+role+' '+s)
  for k in r['refs']:
   empty=[]
   for rot in (0,180):
    d=t['parts'][k]
    bodies={f:body(t,lib,pads,k,rot,f) for f in obs}
    shapes=[g for g in bodies.values() if g is not None]
    if not shapes:continue
    ext=unary_union(shapes+[union(v) for v in pads[rot][k].values()])
    a,b,c,h=ext.bounds
    # A tiny outward tolerance preserves exact fits and rounding at native endpoints.
    domain=unary_union([box(l-a-.001,u-b-.001,x-c+.001,y-h+.001) for l,u,x,y in r['boxes'] if x-l>=c-a-.001 and y-u>=h-b-.001])
    for face,g in bodies.items():
     if g is None or not g.equals(g.convex_hull):continue
     for fixed in obs[face]:
      if not fixed.equals(fixed.convex_hull):continue
      forbidden=MultiPoint([(x-u,y-v) for x,y in fixed.exterior.coords for u,v in g.exterior.coords]).convex_hull
      domain=domain.difference(forbidden.buffer(-.001))
    for pin,_,dx,dy,*_ in d['pads']:
     if domain.is_empty:break
     x,y=(-dx,-dy) if rot else (dx,dy)
     geom=union(pads[rot][k][pin]);pt=Point(x,y)
     if not geom.covers(pt):continue
     radius=pt.distance(geom.boundary)+t['limits']['edge']
     domain=domain.intersection(translate(edge.buffer(.02-radius,quad_segs=64),-x,-y))
    if domain.is_empty:empty.append(rot)
   if empty:results[role]['empty'][k]=empty
   if len(empty)==2:issues.append('no footprint area '+role+' '+k)
 return results
