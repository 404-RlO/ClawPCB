import sys,shutil,hashlib
from place import *
idx=sys.argv[1]
P.update(json.loads((root/'pos9.json').read_text()))
cfg=json.loads((repo/'benchmark/constraints/LQ14F-B10-routing.json').read_text())
netids={l.split()[1]:l.split()[2] for l in (root/'grid9.txt').read_text().splitlines() if l.startswith("P ")}
target=root/sys.argv[-1]
assert not target.exists()
assert json.loads((root/f'run{idx}.json').read_text())['status']==0
assert '0 nets 0 conflicts' in (root/f'log{idx}.txt').read_text(encoding='utf-8-sig')
lines=[];vias=[]
for line in (root/f'r{idx}.txt').read_text().splitlines():
 v=line.split()
 if not v:continue
 net=v[0];q=[list(map(int,a.split(','))) for a in v[1:]]
 for (x,y,l),(u,w,k) in zip(q,q[1:]):
  if l!=k:
   assert (x,y)==(u,w)
   vias.append((net,round(x/10+.025,5),y/10))
  else:lines.append((net,l,(round(x/10+.025,5),y/10),(round(u/10+.025,5),w/10)))

for l in (root/'grid9.txt').read_text().splitlines():
 if l.startswith('L '):
  _,i,x,y,u,v=l.split()
  lines.append((netids[i],1,(round(float(x)+.025,6),float(y)),(round(float(u)+.025,6),float(v))))
def widths():
 return [cfg['widths_mil'].get(n,cfg['default_width_mil'])for n,*_ in lines]
def X(x):return round(ox+x/mm,5)
def Y(y):return round(oy+y/mm,5)
def dump(x):return json.dumps(x,separators=(',',':'),ensure_ascii=False)
st=json.loads((root/(target.name+'-optimized.json' if target.name.endswith('L') else 'H-labels.json')).read_text())
print('labels',len(st))
poses=json.loads((root/'poses.json').read_text())
tail=rows.pop();assert tail[0]['type']=='PRIMITIVE'
for h,b in rows:
 if h['type']=='COMPONENT':
  n=refs[h['id']];x,y,a=P[n]
  if not b['locked']:b.update(x=poses[n][0],y=poses[n][1],angle=a)
 if h['type']=='ATTR':
  n=refs[b['parentId']];x,y,a=st[n]
  b.update(x=X(x),y=Y(y),angle=a,layerId=3,valueVisible=b['key']=='Designator',fontSize=45,strokeWidth=6)
ticket=tail[0]['ticket']
def add(t,n,**kwargs):
 global ticket
 ticket+=1;uid=hashlib.sha256(f'b10-{ticket}-{t}'.encode()).hexdigest()[:16]
 rows.append((dict(type=t,ticket=ticket,id=uid),dict(partitionId='',groupId=0,netName=n,locked=False,zIndex=ticket,**kwargs)))
from tidy import smooth
lines=smooth(lines,vias,{n:w for (n,*_),w in zip(lines,widths())},'C')
if target.name[0] in "KJ":
 from protected import polish
 lines,vias=polish(lines,vias,{n:w for (n,*_),w in zip(lines,widths())},target.name[0])
if target.name.endswith('L'):
 from chamfer import repair
 lines=repair(lines,vias,pads(),{n:w for (n,*_),w in zip(lines,widths())})
from fillet_g import rounded
lines,arcs=rounded(lines,vias,pads(),{n:w for (n,*_),w in zip(lines,widths())})
print('arcs',Counter(p[0] for p in arcs))
for n,l,a,b,theta in arcs:
 add('ARC',n,layerId=l,startX=X(a[0]),startY=Y(a[1]),endX=X(b[0]),endY=Y(b[1]),angle=theta,arcType='DOT',width=cfg['widths_mil'].get(n,cfg['default_width_mil']))
ww=widths();print(Counter(ww))
for (n,l,a,b),w in zip(lines,ww):
 add('LINE',n,layerId=l,startX=X(a[0]),startY=Y(a[1]),endX=X(b[0]),endY=Y(b[1]),width=w)
for n,x,y in vias:
 add('VIA',n,centerX=X(x),centerY=Y(y),ruleName='',holeDiameter=15,viaDiameter=25,viaType='NORMAL',topSolderExpansion=-3937,bottomSolderExpansion=-3937,unusedInnerLayers=[],propagationDelay=0)
for l in (1,2):
 add('POUR','GND',layerId=l,width=.2,name='GND_'+str(l),order=l,path=[[X(-.5),Y(-.5),'L',X(100.5),Y(-.5),X(100.5),Y(60.5),X(-.5),Y(60.5),X(-.5),Y(-.5)]],pourType=dict(pourType='SOLID',fineness=8),keepIsland=False)
rows.append(tail)
prefix=text[:text.rindex('{"type":"DOCHEAD"')]
body=prefix+text[len(prefix):].splitlines()[0]+'\n'+'|\n'.join(dump(h)+'||'+dump(b) for h,b in rows)
shutil.copytree(src,target)
(target/'pcb/PCB.epcb2').write_text(body,encoding='utf8',newline='\n')
(root/(target.name+'-labels.json')).write_text(dump(st))

