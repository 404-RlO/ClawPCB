"""B10 U17 joint assignment: ordering is defined at the bottom neck, not by exchanging pads."""
from run_group import *
seed_dir=home/'group01'
seed=seed_dir/'P245L/pcb/PCB.epcb2'
seed_init=seed_dir/'P245L-initial.epcb2'
p0=unpack(read(seed))
assert verify(seed_dir,'P245L',seed)['sha']==load(seed_dir/'metrics.json')['P']['sha']
assert frozen(p0,set())==frozen(unpack(read(seed_init)),set())
static=apart(p0,TARGET)
test=make_check(static)
outer=external_for(static)
def fail(q):
 for a in shapes(q):
  m=test(a)
  if m:return (a[0],str(a[2]),m)
 for a,b in combinations(shapes(q),2):
  e=between(a,b)
  if e:return e
def upstream(order=(L,D,R,B),lx=50.22,ly=24.52,dx=50.87,dy=25.19,rx=50.61,ry=27.77,bx=51.41,by=28.2,stem=49.52,step=.39):
 starts={L:[(46.725,26.5),(46.725,ly+.5),(47.225,ly),(lx,ly)],
         D:[(47.225,26.5),(47.225,dy+.30),(47.525,dy),(dx,dy)],
         R:[(47.725,26.5),(47.725,26.9),(47.725+ry-26.9,ry),(rx,ry)],
         B:[(49.725,28.5),(bx-28.5+by,28.5),(bx,by)]}
 t=[];v=[]
 for i,n in enumerate(order):
  p=starts[n];u,y=p[-1];x=stem+step*i
  v.append([n,u,y,25,15])
  t.extend(path(n,1,p))
  t.extend(path(n,2,[(u,y),(x,y+abs(u-x)),(x,31)]))
 return [t,v]
def downstream(order=(L,D,R,B),stem=49.52,step=.39,rail=52.45,pitch=.41,passage=35.75,
               level=53.05,space=.66,cut=2.6,spread=.26,via_y=53.25,lead=52.04,cs_cut=1.5,cx=47.685,cy=45.30,compress=0):
 t=list(path(C,1,[(cx,38),(cx,cy)]))
 v=[[C,cx,cy,25,15],[C,35.725,lead,25,15]]
 for i,n in enumerate(order):
  a=stem+step*i;z=passage-i*.19
  x=rail+pitch*i; y=level+space*i-(compress if i==3 else 0);k=cut+spread*i
  u={L:35.875,D:34.625,R:33.375,B:32.125}[n]
  h=level if i==0 else via_y
  t.extend(path(n,2,[(a,31),(a,z),(x,z+x-a),(x,y-k),(x-k,y),(u+abs(y-h),y),(u,h)]))
  t.extend(path(n,1,[(u,h),(u,54.7)]))
  v.append([n,u,h,25,15])
 t.extend(path(C,2,[(cx,cy),(cx,lead-cs_cut),(cx-cs_cut,lead),(35.725,lead)]))
 t.extend(path(C,1,[(35.725,lead),(33.925,lead)]))
 return [t,v]
def report(q):
 print(fail(q),group(q,TARGET),outer(q))
 print([(a['net'],round(a['length'],2),a['grouped'])for a in diag(q)['runs']])



from itertools import permutations
def fuse(a,b):
 # Join at the search boundary without leaving artificial segment ends.
 t,v=join(a,b)
 for n in lanes:
  r,s=sorted([q for q in t if q[0]==n and q[1]==2 and 31 in (q[3],q[5])],key=lambda q:q[3])
  assert r[2]==r[4]==s[2]==s[4] and r[5]==s[3]
  t.remove(s);t.remove(r)
  t.append(r[:5]+s[5:])
 return [t,v]
def options_up():
 for order in permutations(lanes):
  for (lx,ly,dx,dy),(rx,ry,bx,by) in product([
   (50.12,24.53,50.77,25.16),(50.15,24.52,50.80,25.16),(50.22,24.52,50.87,25.16),
   (50.65,24.48,49.95,25.15),(50.98,24.55,50.15,25.19)],
   [(50.57,27.73,51.33,28.21),(50.585,27.76,51.36,28.22),(50.61,27.77,51.41,28.20),
    (49.805,27.78,50.695,27.83),(50.18,27.73,51.07,27.8)]):
   yield dict(order=order,lx=lx,ly=ly,dx=dx,dy=dy,rx=rx,ry=ry,bx=bx,by=by)
def assemble(config):
 a=upstream(**config['up'])
 b=downstream(**config['down'])
 q=fuse(a,b)
 assert not fail(q)
 return join(static,q)
def search_order():
 book=defaultdict(list);counts=Counter()
 for param in options_up():
  counts['up']+=1
  q=upstream(**param)
  if fail(q):continue
  m=group(q,set(lanes))
  if m['min_nn']<.8914:continue
  book[param['order']].append(((m['turns'],m['crossings'],m['length']),param))
  counts['up_ok']+=1
 valid=[]
 for o,items in book.items():
  up=min(items,key=lambda i:i[0])[1]
  for rail,space,pitch,(cut,spread),via_y in product([52.41,52.43,52.45,52.49],
   [.635,.68,.82,.86,.87,.90],[.39,.41],[(2.6,.26),(2.77,.24),(2.84,.22)],[53.30,53.35]):
   counts['down']+=1
   down=dict(order=o,rail=rail,space=space,cut=cut,spread=spread,pitch=pitch,
     compress=max(0,round(3*space+53.02-via_y-2.08,5)),via_y=via_y,cx=47.685,lead=52.025,level=53.02,cs_cut=1.40)
   q=fuse(upstream(**up),downstream(**down))
   if fail(q):continue
   d=diag(q)
   if d['isolated'] or d['over_limit']:continue
   m=group(q,TARGET)
   if m['turns']>32 or m['parallel_pct']<78.8 or m['span5']<10.39 or m['overlap_mm'] or m['length']>=235.882:continue
   c,ov=outer(q)
   if ov>8.9343:continue
   valid.append(dict(up=up,down=down,metrics=m,ex=[c,ov],cost=round(m['length']+d['cost']+.20*max(0,c-89)+.15*ov,5)))
 counts['valid']=len(valid)
 chosen=min(valid,key=lambda a:(a['metrics']['turns'],a['metrics']['crossings'],a['cost']))
 return dict(counts=counts,orders=[list(o)for o in book],seed=sha(seed),valid=valid,selected=chosen)
if __name__=='__main__':
 result=search_order()
 print(result['counts'],result['orders'],result['selected'])



