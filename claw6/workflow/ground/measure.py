"""Read-only B10 audit for a verified Claw6 snapshot. Never place or route."""
from planes import *
import tempfile
def write(name,data):
    with (out/name).open('x',encoding='utf8') as h:
        json.dump(data,h,ensure_ascii=False,allow_nan=False)
def signature(rows):
    return sorted((k,p['x'],p['y'],p['angle'],p['layerId']) for k,p in table(rows,'COMPONENT'))
def non_ground(rows):
    vias,tracks=features(rows)
    return sorted(x[1:] for x in vias if x[1]!='GND'),sorted(x[1:] for x in tracks if x[1]!='GND')
from ground_cam import table
root=Path(sys.argv[1]).resolve()
out=Path(sys.argv[2]).resolve()
out.mkdir(parents=True,exist_ok=False)
tempfile.tempdir=str(out)
f=root/'cam'
evidence=load(root/'result.json')
board=sha(root/'review/board'/PCB)
check(board==sha(f/'project'/PCB)==evidence['native']['pcb'] and evidence['native']['drc']==evidence['native']['air']==0,'unverified snapshot')
check(sha(f/'gerber.zip')==evidence['cam']['gerber']==load(f/'ink.json')['sha256'],'wrong CAM version')
data=copper(f)
rows,via,tracks,land,smd,holes,plated,earth=data
claw=root.parents[3]
ref=read(claw/'round2/review/board'/PCB)
check(signature(rows)==signature(ref) and pinmap(rows)==pinmap(ref)==pinmap(read(root/'input'/PCB)),'placement or netlist drift')
check(__debug__,'do not disable validation')
if sys.argv[3:]==['--camera']:
    sys.path.insert(0,str(Path(__file__).resolve().parent.parent/'camera'))
    from camera_scope import camera_changes
    changed=camera_changes(claw,rows)
else:
    allowed=sys.argv[3:]
    check(allowed in ([],['C_HSYNC']),'unsupported exception')
    current,original=non_ground(rows),non_ground(ref)
    check(current[0]==original[0],'signal vias changed')
    def group(items):
        from collections import defaultdict
        d=defaultdict(list)
        for name,*line in items:d[name].append(line)
        return d
    a,b=map(group,[current[1],original[1]])
    changed=sorted(k for k in set(a)|set(b) if a[k]!=b[k])
    check(changed==allowed,'unexpected modified signals '+str(changed))
    if changed:
        for name in changed:
            check([x for x in a[name] if x[0]!=2]==[x for x in b[name] if x[0]!=2],'changed top traces')
facts=dict(board=board,gerber=evidence['cam']['gerber'],placement_fixed=True,non_ground_fixed=not changed,changed_signals=changed,ground_vias=len(holes),models={})
for tag,step,shell in [('normal',.05,True),('fine',.025,True),('no_shells',.05,False)]:
    nodes=holes+[xy for name,xy in plated if shell or not name.startswith('USB')]
    r=distances(*earth,smd,nodes,(0,0,100,60),step,.04)
    r.update(board=board,gerber=facts['gerber'],shells=shell)
    write('access-'+tag+'.json',r)
    base=load(claw/('workflow/evidence/export02/access-'+tag+'.json'))
    check(set(r['pins'])==set(base['pins']),'pin set mismatch')
    values={p:q['mm'] for p,q in r['pins'].items()}
    delta={p:round(v-base['pins'][p]['mm'],4) for p,v in values.items()}
    facts['models'][tag]=dict(p90=r['p90'],worst=r['worst'],worst_pin=max(values,key=values.get),
        over18_27=sum(v>18.27 for v in values.values()),better=sum(v<0 for v in delta.values()),worse={k:v for k,v in delta.items() if v>0},
        U17={k:v for k,v in values.items() if k.startswith('U17.')})
    print(tag,facts['models'][tag],flush=True)
write('access.json',facts)
for name,bounds,s in [('core',(36,20,65,45),48),('north',(21,39,66,60),34),('south',(40,0,67,25),46),('board',(0,0,100,60),16)]:
    draw(data,out,name,bounds,s)

# Local metrics follow the archived measurement and pair definitions.
import collections,heapq
pins={r+'.'+p:(n,x,y) for r,p,n,x,y,w,h,t,*_ in land if n}
netlists=[]
for layer in ('GTL','GBL'):
 geom=layers(f,[layer])[0]
 ps=list(sh.get_parts(geom));tree=sh.STRtree(ps)
 labels={}
 for n,x,y in [(n,x,y) for _,_,n,x,y,w,h,t,*_ in land if n and (layer=='GTL' or t)]+[(n,x,y) for _,n,x,y in via]:
  hits=tree.query(sh.Point(x,y),predicate='intersects');assert len(hits)==1
  assert labels.setdefault(hits[0],n)==n
 netlists.append({n:sh.union_all([ps[k] for k,u in labels.items() if n==u]) for n in set(labels.values())})
earth=[nl['GND'] for nl in netlists]
assert [round(g.area,5) for g in earth]==load(f/'cam.json')['groups'][0]['area']
def cross_vias(n):return [(x,y) for _,u,x,y in via if u==n]+[(x,y) for _,_,u,x,y,w,h,t,*_ in land if t and u==n]
def paths(n,pairs,step=.025):
 ys=np.arange(0,60,step)[:,None];xs=np.arange(0,100,step)[None,:]
 def idx(x,y):return round(x/step),round(y/step)
 arr=[]
 for m in netlists:
  g=m.get(n,sh.Polygon()).buffer(-.04);sh.prepare(g);arr.append(sh.contains_xy(g,xs,ys))
 a=np.stack(arr)
 b=np.zeros_like(a[0])
 for x,y in cross_vias(n):
  k,l=idx(x,y);assert a[:,l,k].all();b[l,k]=True
 rows=[]
 for start,ends in pairs:
  if isinstance(ends,str): ends=[ends]
  want=np.zeros_like(b); p=idx(*pins[start][1:]);assert a[0,p[1],p[0]]
  for t in ends:
   assert pins[t][0]==pins[start][0]==n
   i,j=idx(*pins[t][1:]);assert a[0,j,i];want[j,i]=True
  d,_=wave(a,np.array([p]),b,want)
  for t in ends:
   i,j=idx(*pins[t][1:]);val=float(d[0,j,i])*step
   assert math.isfinite(val)
   rows.append([start,t,round(math.dist(pins[t][1:],pins[start][1:]),3),round(val,3)])
  del d,_
 return rows
def usb(plug,side):
 result=[]
 for pol,leg,res in [('P','6',('R4','R52')[plug-1]),('N','7',('R3','R53')[plug-1])]:
  src='USB'+str(plug)+'.'+side+leg
  n,x,y=pins[src]
  end=res+'.1';assert pins[end][0]==n
  graph=collections.defaultdict(list)
  for line in sh.get_parts(sh.node(sh.MultiLineString([[a,b] for _,t,l,a,b,w in tracks if n==t]))):
   for a,b in zip(line.coords,list(line.coords)[1:]):
    graph[a].append(b);graph[b].append(a)
  p=min(graph,key=lambda a:math.dist(a,(x,y)));q=min(graph,key=lambda a:math.dist(a,pins[end][1:]))
  assert math.dist(p,(x,y))<.005 and math.dist(q,pins[end][1:])<.005
  ds={p:0.};heap=[(0,p)]
  while heap:
   u,k=heapq.heappop(heap)
   if ds[k]<u:continue
   for z in graph[k]:
    v=u+math.dist(z,k)
    if v<ds.get(z,math.inf):ds[z]=v;heapq.heappush(heap,(v,z))
  after=sum(math.dist(a,b) for _,t,l,a,b,w in tracks if t=='USB_D'+pol+str(plug))
  result.append([src,end,round(ds[q],4),round(after,4),round(ds[q]+after,4)])
 return dict(p=result[0],n=result[1],delta=round(abs(result[0][-1]-result[1][-1]),4))
def signal(n):
 L=covered=0;mm=[0.,0.]
 gaps=[]
 for _,t,l,a,b,w in tracks:
  if t!=n:continue
  line=sh.LineString([a,b]);L+=line.length;mm[l-1]+=line.length
  opp=earth[2-l];covered+=line.intersection(opp).length
  gaps.extend([s for s in sh.get_parts(line.difference(opp)) if s.length>0])
 assert L
 return dict(mm=round(L,3),layers=[round(v,3) for v in mm],vias=sum(n==t for _,t,_,_ in via),opp_gnd_pct=round(100*covered/L,1),off_gnd_mm=round(L-covered,3),longest_single_seg_gap=round(max([s.length for s in gaps]+[0]),3))
def run():
 result={}
 result['signals']={n:signal(n) for n in ['USB_DP1','USB_DN1','USB_DP2','USB_DN2','C_PCLK','C_CLK','C_HSYNC','C_VSYNC','SCK','M_HX1','M_HX2','M_LX1','M_LX2']+['D_DATA'+str(i) for i in range(8)]}
 result['usb']={str(i)+s:usb(i,s) for i in [1,2] for s in 'AB'}
 result['clearance']={}
 for n in ['OC1A','OC1B','OC2A','OC2B','OC3A','OC3B','OC4A','OC4B','LOAD','0']:
  result['clearance'][n]=[round(m[n].distance(m['GND']),4) for m in netlists]
 result['clock_via_nearest_ground']=[[n,x,y,round(min(math.dist((x,y),p) for p in cross_vias('GND')),2)] for _,n,x,y in via if n in ['C_PCLK','C_CLK']]
 result['vdd']=paths('VDD',[('U17.64','C29.1'),('U17.48','C30.1'),('U17.32','C31.1'),('U17.19','C32.1'),('U21.2',['U17.64','U17.48','U17.32','U17.19','U14.20','U19.2'])])
 result['vdda']=paths('VDDA',[('U17.13','C16.2')])
 result['gnd']=paths('GND',[('U17.63','C29.2'),('U17.47','C30.2'),('U17.31','C31.2'),('U17.18','C32.2'),('U17.12','C16.1'),('U14.21','C40.1'),('U17.31','U17.18'),('U17.47','U17.31'),('U17.63','U17.18')])
 result['vdd_widths_mil']=list(set(round(w/.0254,2) for _,n,_,_,_,w in tracks if n=='VDD'))
 result['source']=sha(root/'review/board'/PCB)

 write('measurements.json',result)
def pair(name,layers,pts,holes,step,erosion):
 def idx(point):return tuple(round(x/step) for x in point)
 xs=np.arange(0,100,step)[None,:];ys=np.arange(0,60,step)[:,None]
 arr=[]
 for g in layers:
  if erosion:g=g.buffer(-erosion)
  sh.prepare(g)
  arr.append(sh.contains_xy(g,xs,ys))
 a=np.stack(arr)
 b=np.zeros_like(a[0])
 for pt in holes:
  i,j=idx(pt);assert a[:,j,i].all();b[j,i]=True
 target=np.zeros_like(b);src=idx(pts['U17.31']);assert a[0,src[1],src[0]]
 ends=['U17.18','U17.47']
 for t in ends:
  i,j=idx(pts[t]);assert a[0,j,i];target[j,i]=True
 d,t=wave(a,np.array([src]),b,target)
 moves=((1,0),(-1,0),(0,1),(0,-1),(1,1),(-1,-1),(1,-1),(-1,1))
 res={}
 for e in ends:
  i,j=idx(pts[e]);l=0
  mm=float(d[l,j,i])*step;assert math.isfinite(mm)
  path=[];hops=[]
  while True:
   path.append([l,round(i*step,4),round(j*step,4)])
   k=t[l,j,i]
   if k==-1:break
   if k==8:hops.append(path[-1][1:]);l=1-l
   else:
    dx,dy=moves[k];i+=dx;j+=dy
  assert (i,j)==src and l==0
  res[e]=dict(mm=round(mm,3),path=path,hops=hops)
  print(name,step,erosion,e,round(mm,3),hops,flush=True)
 return res

run()
value=pair('B10',earth,smd,cross_vias('GND'),.025,0)
write('pair.json',value)

