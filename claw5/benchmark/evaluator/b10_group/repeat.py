"""B10 four repeated output channels. Maintain conductor width and a continuous top rail."""
from trim import *

def return_bus(parts,spine=65.65,neck=86.125,right=89.40,rise=.5,head=.3):
 n='0';t=[]
 def put(*p): t.extend(path(n,1,p,w=20))
 # U3/5/6/7. Keep connector-facing tails and T junctions explicit.
 put((64.425,42.6),(spine,42.6-spine+64.425),(spine,30.6),(spine,18.6),(spine,6.6),
     (spine,5.1+head),(spine+head,5.1),(right-head,5.1),(right,5.1+head),
     (right,8.2-right+87.925),(87.925,8.2),(neck,8.2),(85.125,8.2))
 for y in (6.6,18.6,30.6):put((64.425,y),(spine,y))
 # Repeat a common outside detour around the three fixed K through-hole pads.
 heights=[8.2,20.2,32.18,44.25]
 for i,y in enumerate(heights[:-1]):
  mid=15.13+i*12
  end=heights[i+1]
  edge=87.925 if i<2 else right
  put((neck,y),(neck,mid-rise),(neck+rise,mid),(right-rise,mid),
      (right,mid+rise),(right,end-right+edge),(edge,end))
  if i<2:put((edge,end),(neck,end),(85.125,end))
  else:put((edge,end),(85.125,end))
 put((right,44.25),(right,56.4-right+87.925),(87.925,56.4),(83.525,56.4),(81.525,54.4))
 return [t,[]]

def solve(parts):
 fixed=apart(parts,{'0'})
 test=make_check(fixed)
 valid=[];bad=Counter()
 for spine,neck,right,rise in product([65.625,65.65,65.67,65.7],[86,86.125,86.25,86.35],
                                       [89.36,89.40,89.445],[.46,.58,.70]):
  args=dict(spine=spine,neck=neck,right=right,rise=rise)
  q=return_bus(parts,**args)
  if out:=next(((test(a),str(a[2])) for a in shapes(q)if test(a)),None):
   bad[out[0]]+=1;continue
  if diag(q)['total']:continue
  # Every terminal is explicitly reached by the new copper.
  geom0=sh.union_all([a[2] for a in shapes(q)])
  assert geom0.geom_type=='MultiLineString' and all(geom0.distance(Point(x,y))<.16 for r,m,x,y,*_ in land if m=='0')
  length=sum(a[2].length for a in shapes(q))
  valid.append((length,args))
 if not valid:
  print(bad)
  for a in shapes(return_bus(parts)):
   if test(a):print(test(a),str(a[2]))
  raise RuntimeError('no solution')
 _,args=min(valid,key=lambda a:a[0])
 return join(fixed,return_bus(parts,**args)),dict(valid=len(valid),params=args)
if __name__=='__main__':
 q,v=solve(unpack(read(home/'order13/Z245L/pcb/PCB.epcb2')))
 print(v,geom(q)[0]['hv_pct'])



