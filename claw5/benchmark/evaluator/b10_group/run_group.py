"""Search from S245L. Compare a small chamfer and a group-relieved common turn."""
from shortcut import *
import re
from lq14_board import designators
from collections import Counter
from pcb_direction import metrics as headings
from run_escape import rel
AUX={'M_ALERT','M_SDA','S_RESET#','IO_CTRL1','IO_CTRL2'}
allowed=TARGET|AUX
def external_for(board):
 ext=[t for t in board[0]if t[0]not in TARGET|SHARED]
 rows=list(shapes((ext,[])))
 idx=STRtree([r[2]for r in rows])
 @lru_cache(None)
 def calc(q):
  return [rel(q,rows[i])for i in idx.query(q[2],predicate='dwithin',distance=.6)]
 def result(part):
  hits=set();length=0
  for q in shapes((local(part,TARGET)[0],[])):
   for pair,over in calc(q):
    length+=over
    if pair:hits.add(pair)
  return [len(hits),round(length,4)]
 return result
def proposal():
 tuned,log=refine(before)
 tuned=pair_io(tuned)
 return apart(tuned,TARGET),log

def search():
 other,log=proposal()
 ex=external_for(other)
 assert frozen(other,allowed)==frozen(before,allowed)
 rejects=Counter();valid=[]
 for case in ['small','group']:
  for rail,cut,spread,passage,level in product([52.45,52.55,52.72],
       ([.6,.9,1.15] if case=='small'else [2.15,2.30,2.45,2.6]),
       ([.26,.30]if case=='small'else [.18,.22,.26,.30]),
       [34.65,35.15,35.75],[52.77,52.79]):
   args=dict(rail=rail,cut=cut,spread=spread,passage=passage,level=level)
   t=bundle(**args)
   if collision(t):rejects['spacing']+=1;continue
   d=diag(t)
   if d['isolated'] or d['over_limit'] or d['grouped']!=(8 if case=='group'else 4):
    rejects['diagonal']+=1;continue
   m=group(t,TARGET)
   if m['parallel_pct']<77.67 or m['span5']<10.38 or m['crossings']>2 or m['overlap_mm']or m['turns']>=38:
    rejects['bundle']+=1;continue
   c,ov=ex(t)
   # Select within the same topology, so shorter corners are penalized only by actual path length.
   score=m['length']+d['cost']+.25*max(0,c-88)+.40*max(0,ov-10.0955)
   valid.append(dict(case=case,params=args,cost=round(score,5),length=m['length'],
       parallel=m['parallel_pct'],span4=m['span4'],span5=m['span5'],external=c,overlap=ov))
 selected={}
 for case,key in [('small','R245L'),('group','P245L')]:
  options=[r for r in valid if r['case']==case]
  if options:selected[key]=min(options,key=lambda a:(a['cost'],-a['parallel'],a['overlap']))
 return dict(seed=sha(board),input=sha(init),rejected=rejects,cleanup=log,valid=valid,selected=selected)
def candidate(selection,tag):
 other,log=proposal()
 t=bundle(**selection['selected'][tag]['params'])
 assert not collision(t)
 result=join(other,t)
 # Check new bundle against actual new surrounding routes too.
 test=make_check(other)
 assert not any(test(q)for q in shapes(t))
 assert frozen(result,allowed)==frozen(before,allowed)
 assert frozen(result, TARGET)[1]==frozen(before,TARGET)[1]
 assert diag(result)['isolated']<diag(before)['isolated']
 return result
def validate_data(data,expected):
 assert pinmap(data)==nets
 for k in ['RULE','RULE_SELECTOR','PAD_NET','NET','POLY']:
  assert dict(table(data,k))==dict(table(tdata,k))
 assert {refs[k]:[a[x] for x in ('x','y','angle','layerId')] for k,a in table(data,'COMPONENT')}==load(src/'poses.json')
 p=unpack(data)
 assert frozen(p,set())==frozen(expected,set())
 assert frozen(p,allowed)==frozen(before,allowed)
 assert group(p,CAM)==group(before,CAM)
 assert all(t[6]==8 for t in p[0] if t[0]in allowed)
def write_board(dest,tag,parts):
 # Serialize only the multiset difference so even the unaffected parts of changed nets stay untouched.
 old=unpack(read(init))
 remove=[Counter(map(tuple,a))-Counter(map(tuple,b))for a,b in zip(old,parts)]
 add=[list((Counter(map(tuple,b))-Counter(map(tuple,a))).elements())for a,b in zip(old,parts)]
 skip=set()
 for h,t in read(init):
  kind=h['type']
  if kind not in ['LINE','VIA']:continue
  i=int(kind=='VIA')
  k=tuple(unpack([(h,t)])[i][0])
  if remove[i][k]:
   assert not t.get('locked') and t['netName']in allowed
   skip.add(h['id']);remove[i][k]-=1
 assert not any(+r for r in remove)
 X=lambda x:round(ox+x/mm,5)
 Y=lambda y:round(oy+y/mm,5)
 repl={'LINE':[dict(netName=n,layerId=l,startX=X(x),startY=Y(y),endX=X(u),endY=Y(v),width=w) for n,l,x,y,u,v,w,a in add[0]],'VIA':[dict(netName=n,centerX=X(x),centerY=Y(y),viaDiameter=w,holeDiameter=d)for n,x,y,w,d in add[1]]}
 raw=init.read_text(encoding='utf8')
 end=raw.rindex('{"type":"DOCHEAD"')
 out=[raw[:end]]
 for line in raw[end:].splitlines(keepends=True):
  if line.startswith(('{"type":"LINE"','{"type":"VIA"')):
   h,r=line.split('||',1);head=json.loads(h)
   if head['id']in skip:
    skip.remove(head['id']);slots=repl[head['type']]
    if not slots:continue
    item=json.loads(r.rstrip('|\n'));item.update(slots.pop(0))
    line=h+'||'+json.dumps(item,separators=(',',':'),ensure_ascii=False)+'|\n'
  out.append(line)
 assert not skip and not any(repl.values())
 shutil.copytree(src/'S245L',dest/tag)
 f=dest/tag/'pcb/PCB.epcb2'
 f.write_text(''.join(out),encoding='utf8',newline='\n')
 validate_data(read(f),parts)
 q=analyze(f)
 print(tag,q['counts'],q['direction']['hv_pct'],q['stairs']['count'],q['geometry'],str(q['issues'])[:230],flush=True)
 assert q['geometry']=='PASS' and q['direction']['hv_pct']>85 and q['counts']['bends']<637
 assert q['counts']['short_between_bends']<=13 and q['stairs']['count']<=14
 (dest/(tag+'-quality.json')).write_text(json.dumps(q,indent=2))
def build(dest,selection,native):
 dest.mkdir()
 for name in 'base.py place.py pos9.json poses.json preflight.py make.py cam.py audit_h.py native_run.py rebuild-direct.js export.js'.split():
  shutil.copyfile(src/name,dest/name)
 shutil.copytree(src/'D-template-cam',dest/'D-template-cam')
 (dest/'selection.json').write_text(json.dumps(selection,indent=1))
 print(len(selection['valid']),selection['rejected'],selection['selected'],flush=True)
 tags=list(reversed(selection['selected']))
 assert 'P245L'in tags
 for tag in tags:write_board(dest,tag,candidate(selection,tag))
 subprocess.run([sys.executable,'-B','make.py',*tags],cwd=dest,check=True)
 if native:subprocess.run([sys.executable,'-B','native_run.py',*tags],cwd=dest,check=True)
if __name__=='__main__':
 assert __debug__ and re.fullmatch('group[0-9]+',sys.argv[1])
 build(home/sys.argv[1],search(),'--native'in sys.argv)

