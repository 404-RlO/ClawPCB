"""Generate U17 joint escapes, then run the project-native B10 validation."""
from escape245 import *
import re
from pcb_direction import metrics as heading
from pcb_stairs import measure_steps

def traces(parts):
 return [dict(net=n,layer=l,a=(x,y),b=(u,v),angle=a)for n,l,x,y,u,v,w,a in parts[0]]
def geom(parts):
 rows=traces(parts)
 return heading(rows),measure_steps(rows,[dict(net=n,at=(x,y))for n,x,y,*_ in parts[1]])['count']

# Same projection definition as b10_dual/screen.py, rebuilding the scene per trial.
# Use actual rerouted VDD and camera control segments rather than the old obstacle index.
outer=[q for q in shapes((kept[0],[]))if q[0]not in TARGET|SHARED]
outertree=STRtree([q[2]for q in outer])
@lru_cache(None)
def rel(p,q):
 n,l,g,w=p;m,k,h,s=q
 if k==l:return None,0
 (x,y),(u,v)=g.coords
 dx,dy=(u-x)/g.length,(v-y)/g.length
 (a,b),(c,d)=h.coords
 if abs(dx*(d-b)-dy*(c-a))<1e-6:
  if g.distance(h)<w+s:
   start,end=sorted([dx*(a-x)+dy*(b-y),dx*(c-x)+dy*(d-y)])
   return None,max(0,min(end,g.length)-max(start,0))
 else:
  z=g.intersection(h)
  if not z.is_empty:return (n,m,round(z.x,4),round(z.y,4)),0
 return None,0
@lru_cache(None)
def stable(p):
 return [rel(p,outer[j])for j in outertree.query(p[2],predicate='dwithin',distance=.6)]
def external(parts):
 focus=[q for q in shapes(([t for t in parts[0]if t[0]in TARGET],[]))]
 moving=[q for q in shapes(([t for t in parts[0]if replace_track(t) and t[0]not in TARGET],[]))]
 return cross(focus,moving)
def cross(focus,moving):
 hits=set();ov=0
 for p in focus:
  for hit,x in stable(p)+[rel(p,q) for q in moving]:
   ov+=x
   if hit:hits.add(hit)
 return [len(hits),round(ov,4)]
def actual(delta):
 focus=list(shapes(([t for t in delta[0]+kept[0]if t[0]in TARGET],[])))
 moving=list(shapes(([t for t in delta[0]if t[0]not in TARGET],[])))
 return cross(focus,moving)
def search():
 # Bounded search around the four-lane neck. Only common safe templates reach native validation.
 valid=[];rejected=Counter()
 for mode in ['direct','bend']:
  for mid,space,radius in (product([35.15,35.45,35.75,36.05,36.35],[.53],[.65]) if mode=='direct' else product([35.8+i*.1 for i in range(19)],[.42,.45,.5,.55,.6,.65,.7],[.44,.55,.70,.85,1.0,1.15])):
   args=dict(mode=mode,mid=round(mid,4),space=space,radius=radius)
   delta=plan(**args)
   issue=next(errors(delta),None)
   if issue:
    rejected['clearance']+=1;continue
   if min(math.dist(t[2:4],t[4:6])for t in delta[0]if 33<t[3]<41 and t[1]==2)<.4-1e-6:
    rejected['short between corners']+=1;continue
   parts=compose(delta)
   ctrl=group(parts,TARGET)
   if ctrl['parallel_pct']<68.41 or ctrl['span5']<10.38 or ctrl['crossings']>3:
    rejected['bundle']+=1;continue
   ct,ov=actual(delta)
   valid.append(dict(args=args,parallel=ctrl['parallel_pct'],length=ctrl['length'],lcd_cs=ctrl['lengths'][L],turns=ctrl['turns'],crossings=ct,overlap=ov))
 selected={}
 for name,tag in [('bend','F245L'),('direct','S245L')]:
  options=[t for t in valid if t['args']['mode']==name]
  def rank(t):
   return (max(0,t['crossings']-90),max(0,t['overlap']-11.246),-t['parallel'],t['lcd_cs'],t['overlap'],t['crossings'])
  selected[tag]=min(options,key=rank)
 return dict(tried=sum(rejected.values())+len(valid),rejected=rejected,valid=valid,selected=selected)
def check_parts(data,expected):
 assert pinmap(data)==nets
 for k in ('RULE','RULE_SELECTOR','PAD_NET','POLY','NET','COMPONENT'):
  if k=='COMPONENT':
   pose=lambda d:{refs[i]:[a[f]for f in ('x','y','angle','layerId','locked')]for i,a in table(d,k)}
   assert pose(data)==pose(tdata)
  else:assert dict(table(data,k))==dict(table(tdata,k))
 new=unpack(data)
 assert frozen(new,set())==frozen(expected,set())
 assert frozen(new,edited)==frozen(baseline,edited)
 for a,b in zip(new,kept):assert not Counter(map(tuple,b))-Counter(map(tuple,a))
 assert group(new,CAM)==group(baseline,CAM)
def write(dest,tag,params):
 delta=plan(**params)
 assert not list(errors(delta))
 q=compose(delta)
 check=read(template)
 removals=set()
 for h,b in check:
  if h['type']not in ['LINE','VIA']:continue
  geom=unpack([(h,b)])
  if (replace_track(geom[0][0])if geom[0]else replace_via(geom[1][0])):
   assert not b.get('locked')
   removals.add(h['id'])
 X=lambda x:round(ox+x/mm,5)
 Y=lambda y:round(oy+y/mm,5)
 target={'LINE':[dict(netName=n,layerId=l,startX=X(x),startY=Y(y),endX=X(u),endY=Y(v),width=w)for n,l,x,y,u,v,w,_ in delta[0]],'VIA':[dict(netName=n,centerX=X(x),centerY=Y(y),holeDiameter=d,viaDiameter=w)for n,x,y,w,d in delta[1]]}
 dump=lambda d:json.dumps(d,separators=(',',':'),ensure_ascii=False)
 raw=template.read_text(encoding='utf8')
 header=raw[:raw.rindex('{"type":"DOCHEAD"')]
 lines=[]
 for row in raw[len(header):].splitlines(keepends=True):
  if row.startswith(('{"type":"LINE"','{"type":"VIA"')):
   hh,body=row.split('||',1);h=json.loads(hh)
   if h['id']in removals:
    removals.remove(h['id'])
    slots=target[h['type']]
    if not slots:continue
    d=json.loads(body.rstrip('|\n'));d.update(slots.pop(0))
    row=hh+'||'+dump(d)+'|\n'
  lines.append(row)
 assert not removals and not any(target.values())
 shutil.copytree(prior/'T245L',dest/tag)
 f=dest/tag/'pcb/PCB.epcb2'
 f.write_text(header+''.join(lines),encoding='utf8',newline='\n')
 check_parts(read(f),q)
 a=analyze(f)
 print(tag,a['geometry'],a['counts'],a['direction']['hv_pct'],a['direction']['long_count'],a['stairs']['count'],str(a['issues'])[:300],flush=True)
 assert a['geometry']=='PASS' and a['direction']['hv_pct']>85
 (dest/(tag+'-quality.json')).write_text(json.dumps(a,indent=2))
def build(dest,result,tags,native):
 dest.mkdir()
 for name in 'base.py place.py pos9.json poses.json preflight.py make.py cam.py audit_h.py native_run.py rebuild-direct.js export.js'.split():
  shutil.copyfile(prior/name,dest/name)
 shutil.copytree(prior/'D-template-cam',dest/'D-template-cam')
 # Allow one further document-open attempt when the cold-start renderer is not ready.
 for name in ['rebuild-direct.js','export.js']:
  path=dest/name
  src=path.read_text(encoding='utf8')
  before='const ready=await eda.dmt_EditorControl.waitForDocumentReady(tab || pcb.uuid, 60000);'
  after='let ready=await eda.dmt_EditorControl.waitForDocumentReady(tab || pcb.uuid, 45000); if (!ready || ready.ok===false) { const again=await eda.dmt_EditorControl.openDocument(pcb.uuid); ready=await eda.dmt_EditorControl.waitForDocumentReady(again || pcb.uuid, 45000); }'
  assert src.count(before)==1
  path.write_text(src.replace(before,after),encoding='utf8')
 result['baseline']=sha(start)
 result['template']=sha(template)
 (dest/'selection.json').write_text(json.dumps(result,indent=1))
 for tag in tags:
  print(tag,result['selected'][tag],flush=True)
  write(dest,tag,result['selected'][tag]['args'])
 subprocess.run([sys.executable,'-B','make.py',*tags],cwd=dest,check=True)
 if native:subprocess.run([sys.executable,'-B','native_run.py',*tags],cwd=dest,check=True)
if __name__=='__main__':
 assert __debug__ and re.fullmatch('escape[0-9]+',sys.argv[1])
 result=search()
 build(home/sys.argv[1],result,['F245L','S245L'],'--native'in sys.argv)


