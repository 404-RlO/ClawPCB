from cam import *
from place import *
from lq14_board import measure
import hashlib
from gerbonara import ExcellonFile
from gerbonara.utils import MM
from PIL import Image,ImageDraw
def sha(f):return hashlib.sha256(f.read_bytes()).hexdigest()
tag=sys.argv[1];name=tag+'-reopen'
dest=root/tag
f=dest/'pcb/PCB.epcb2'
raw=f.read_text(encoding='utf8')
read=documents(raw)[-1][1]
result=measure(read)
result.update(sha256=sha(f),input_hash=sha(src/'pcb/PCB.epcb2'),gerber_sha256=sha(root/(name+'.zip')))
assert pinmap(read)==nets
assert {refs[k]:[b[t] for t in ('x','y','angle','layerId')] for k,b in table(read,'COMPONENT')}==json.loads((root/'poses.json').read_text())
assert len(table(read,'POURED'))==2 and len(table(read,'POUR'))==2
assert all(b['pourFill']for k,b in table(read,'POURED'))
def pc(r,n):return dict(table(r,n))
for field in ['RULE','RULE_SELECTOR','POLY','PAD_NET','NET']:assert pc(rows,field)==pc(read,field),field
for k,p in table(read,'COMPONENT'):
 n=refs[k]
 if parts[n]['locked']:assert parts[n]==p,n
 P[n]=((p['x']-ox)*mm,(p['y']-oy)*mm,p['angle'])
result['checks']={}
for step in ['save','reopen']:
 q=root/(tag+'-'+step+'.json')
 r=json.loads(q.read_text(encoding='utf8'))['value']
 assert r['drc']['state']=='passed' and r['drc']['totalCount']==0 and not r['drc']['violations'] and not r['drc']['failedItems']
 assert all(not r[t]['hasMore'] and not r[t]['items'] and r[t]['total']==0 for t in ['ratlines','second'])
 pn={v['props']['Designator']:{k:i['net'] for k,i in v['pinInfoMap'].items()} for v in json.loads(r['netlist'])['components'].values()}
 assert pn==nets
 result['checks'][step]=dict(drc=r['drc'],ratlines=r['ratlines'],independent=r['second'],netlist_match=True,sha256=sha(q))
 if step=='save':assert r['saved'] and r['rebuilt']==2
(root/(tag+'.enet')).write_bytes(r['netlist'].encode('utf8'))
print('verified native',result['total_length_mm'],flush=True)
def load(ext):
 cache=root/(name+'-'+ext+'.wkb')
 if cache.exists():return s.from_wkb(cache.read_bytes())
 a=artwork(name,ext)
 cache.write_bytes(a.wkb);return a
top,bottom,ink,mask=map(load,['GTL','GBL','GTO','GTS'])
print('copper mm2',top.area,bottom.area,flush=True)
polys=list(s.get_parts(top))+list(s.get_parts(bottom))
trees=[s.STRtree(s.get_parts(g))for g in (top,bottom)]
offset=[0,len(s.get_parts(top))]
par=list(range(len(polys)))
def find(j):
 while par[j]!=j:par[j]=par[par[j]];j=par[j]
 return j
mapping=[];miss=[]
def record(n,net,x,y,t):
 cells=[]
 for l in range(1+int(t)):
  p=s.Point(x,y)
  hit=trees[l].query(p,predicate='intersects')
  if len(hit)!=1:
   miss.append([n,net,x,y,l+1]);continue
  j=int(hit[0])+offset[l]
  if cells:par[find(j)]=find(cells[0])
  cells.append(j)
  mapping.append((net,j,n))
for n,net,x,y,w,h,t,d in pads():
 if net:record(n,net,x,y,t)
for k,b in table(read,'VIA'):record(k,b['netName'],(b['centerX']-ox)*mm,(b['centerY']-oy)*mm,1)
comp=defaultdict(set);groups=defaultdict(set)
for net,j,n in mapping:comp[net].add(find(j));groups[find(j)].add(net)
opens={k:len(v)for k,v in comp.items()if len(v)!=1}
shorts=[sorted(v)for k,v in groups.items()if len(v)>1]
result['cam']=dict(top_area_mm2=round(top.area,3),bottom_area_mm2=round(bottom.area,3),nets=len(comp),missing=miss,opens=opens,shorts=shorts,ground_components=len(comp['GND']))
print(str(result['cam'])[:620],flush=True)
(root/(tag+'-summary.json')).write_text(json.dumps(result,indent=2))
holes=[]
for fn in ['Drill_PTH_Through.DRL','Drill_NPTH_Through.DRL']:
 for obj in ExcellonFile.open(root/(name+'-cam')/fn).objects:
  for p in obj.to_primitives(unit=MM):
   if type(p).__name__=='Circle':holes.append(s.Point(p.x,p.y).buffer(p.r))
   elif type(p).__name__=='Line':holes.append(s.LineString([(p.x1,p.y1),(p.x2,p.y2)]).buffer(p.width/2))
drill=s.union_all(holes)
outline=s.box(0,0,100,60).buffer(-3).buffer(3)
def render(layers,filename,scale=36):
 im=Image.new('RGB',(scale*102,scale*62),'#111923')
 def coords(curve):return [(round((x+1)*scale),round((61-y)*scale))for x,y in curve.coords]
 for geom,color in layers:
  alpha=Image.new('L',im.size);d=ImageDraw.Draw(alpha)
  for p in sorted(s.get_parts(geom),key=lambda a:-a.area):
   if not hasattr(p,'exterior'):continue
   d.polygon(coords(p.exterior),fill=255)
   for r in p.interiors:d.polygon(coords(r),fill=0)
  im.paste(color,(0,0,*im.size),alpha)
 im.resize((2040,1240),Image.Resampling.LANCZOS).save(root/(tag+'-'+filename+'.png'))
render([(outline,'#0a3036'),(bottom,'#124849'),(top,'#19705e'),(mask.intersection(top),'#efbf73'),(ink.intersection(outline),'#fcfaf0'),(drill,'#0c1a20')],'top')
render([(outline,'#162535'),(bottom,'#3374ae'),(top,'#dc624c'),(top.intersection(bottom),'#95485a'),(mask.intersection(top),'#ffe1a2'),(drill,'#101827')],'layers')

tmpl=artwork('D-template','GTO')
delta=ink.difference(tmpl.buffer(.002))
component=tmpl.intersection(mask)
silk=pcb_ink.inspect(root/(name+'.zip'),{},.1)
(root/(name+'-ink.json')).write_text(json.dumps(silk,indent=1))
result['silk_cam']=dict(status=silk['status'],failures=silk['blocking'],threshold_mm=.1,mask_area_mm2=silk['layers']['mask']['overlap_mm2'],drill_area_mm2=silk['layers']['drill']['overlap_mm2'],labels_to_drill_mm=round(delta.distance(drill),4),labels_to_mask_mm=round(delta.distance(mask),4),near_drill=len(silk['layers']['drill']['nearby']),overlap_drill=sum(v['overlap_mm2']>0 for v in silk['layers']['drill']['nearby']),template_mask_area_mm2=round(component.area,7),unchanged_shapes=tmpl.difference(ink).area<.00001)
print(result['silk_cam'])
print('format',json.loads((root/(tag+'-format.json')).read_text(encoding='utf8'))['value']['summary'])
result['control']=dict(source_only='LQ14F-B10',unchanged_rules=True,unchanged_locks=True,unchanged_outline=True,unchanged_pad_net=True)
result['widths_mil']=Counter(b['width']for k,b in table(read,'LINE'))
result['u14_cn5_mm']=round(math.dist(P['U14'][:2],P['CN5'][:2]),4)
result['channels']={v:dict(layers=sorted(set(b['layerId'] for k,b in table(read,'LINE')if b['netName']==v)),mm=round(sum(math.hypot(b['startX']-b['endX'],b['startY']-b['endY'])*mm for k,b in table(read,'LINE')if b['netName']==v),4))for v in sorted(set(nets['CN5'].values())-{'VDD','GND',''})}
(root/(tag+'-summary.json')).write_text(json.dumps(result,indent=2))
