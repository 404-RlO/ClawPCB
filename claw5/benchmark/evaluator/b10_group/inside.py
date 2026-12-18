from permute import *
def inside(lx=49.775,ly=27.82,dx=50.41,dy=25.16,rx=51.04,ry=26.5,bx=51.45,by=28.17,
           cut=0.285,cz=27.88,rz=28.07,ux=50.81):
 top={L:[(46.700,26.5),(46.700,ly-cut),(46.700+cut,ly),(lx,ly)],
      D:[(47.225,26.5),(47.225,dy+.30),(47.525,dy),(dx,dy)],
      R:[(47.725,ry),(rx,ry)],
      B:[(49.725,28.50),(bx+by-28.50,28.50),(bx,by)]}
 neck={L:[(49.52,ly+lx-49.52),(49.52,31)],
       D:[(dx,cz),(49.91,cz+dx-49.91),(49.91,31)],
       R:[(ux,ry+rx-ux),(ux,rz),(50.3,rz+ux-50.3),(50.3,31)],
       B:[(50.69,by+bx-50.69),(50.69,31)]}
 t=[];v=[]
 for n,p in top.items():
  t.extend(path(n,1,p))
  t.extend(path(n,2,[p[-1]]+neck[n]))
  v.append([n,*p[-1],25,15])
 return [t,v]

def pick_inside(s):
 # CS leaves toward the chip interior. The adjacent RST exits from its long pad to the right.
 valid=[]
 for lx,bx,by,cz,rz,ry in product([49.75,49.755],[51.485,51.487],[28.36,28.363],
               [28.053,28.055,28.06],[27.97,27.972,27.975],[26.05,26.10,26.14]):
  args=dict(lx=lx,ly=27.795,dx=50.375,rx=51.,ux=51.,cz=cz,rz=rz,bx=bx,by=by,ry=ry)
  q=inside(**args)
  if fail(q):continue
  whole=fuse(q,downstream(**s['selected']['down']))
  g=group(whole,TARGET)
  if (g['parallel_pct']>=78.8 and g['turns']<=32 and g['crossings']<=6 and not g['overlap_mm']
    and not diag(whole)['over_limit'] and g['min_nn']>=1):
   valid.append((g['length'],args,g))
 _,up,m=min(valid,key=lambda r:r[0])
 return dict(params=up,valid=len(valid),metrics=m)
def route_inner(sel,info):
 q=fuse(inside(**info['params']),downstream(**sel['selected']['down']))
 assert not fail(q) and group(q,TARGET)==info['metrics']
 return join(static,q)


def cn5(parts):
 # Negotiate a single diagonal for CIN_2, leaving room for COUT_2 under the adjacent pad row.
 fixed=apart(parts,{'CIN_2','COUT_2'})
 check=make_check(fixed)
 opts=[]
 for y,z,run in product([54.1,54.15,54.2,54.25],[52.34,52.39,52.44],[.70,.75,.80]):
  a=[(52.125,54.7),(52.125,y),(53.825,y-1.7),(53.825,49.9)]
  b=[(50.925,54.7),(50.925,z+run),(50.925+run,z),(52.945,z),(53.425,z-.48),(53.425,49.9)]
  rows=list(path('CIN_2',1,a))+list(path('COUT_2',1,b))
  ts=list(shapes((rows,[])))
  if any(check(t)for t in ts) or any(between(m,n)for m,n in combinations(ts,2)):continue
  if rank(a)[3] or rank(b)[3]:continue
  opts.append((rank(a)[5]+rank(b)[5],rows))
 if not opts:raise ValueError('CN5 clearance')
 return join(fixed,[min(opts)[1],[]])

