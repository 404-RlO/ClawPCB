"""Verify a new B10 board against P245L, including all unchanged conductors."""
from permute import *
from review_escape import poses
init=seed_init
def validate_data(data,parts):
 assert pinmap(data)==nets and poses(data)==poses(read(seed))
 for k in ['RULE','RULE_SELECTOR','PAD_NET','NET','POLY']:
  assert dict(table(data,k))==dict(table(read(seed),k))
 assert frozen(unpack(data),set())==frozen(parts,set())
 assert frozen(parts,allowed)==frozen(p0,allowed)
 assert frozen(parts,TARGET)[1]==frozen(p0,TARGET)[1]
 assert Counter((n,w,d)for n,x,y,w,d in parts[1])==Counter((n,w,d)for n,x,y,w,d in p0[1])
 assert {(t[0],t[6])for t in parts[0]}=={(t[0],t[6])for t in p0[0]}
 assert group(parts,CAM)==group(p0,CAM)
 assert diag(parts)['isolated']<=diag(p0)['isolated']
allowed=TARGET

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
 shutil.copytree(seed_dir/'P245L',dest/tag)
 f=dest/tag/'pcb/PCB.epcb2'
 f.write_text(''.join(out),encoding='utf8',newline='\n')
 validate_data(read(f),parts)
 q=analyze(f)
 print(tag,q['counts'],q['direction']['hv_pct'],q['stairs']['count'],q['geometry'],str(q['issues'])[:230],flush=True)
 assert q['geometry']=='PASS' and q['direction']['hv_pct']>85 and q['counts']['bends']<=622
 assert q['counts']['short_between_bends']<=13 and q['stairs']['count']<=12
 (dest/(tag+'-quality.json')).write_text(json.dumps(q,indent=2))


def prepare(dest):
 dest.mkdir()
 for name in 'base.py place.py pos9.json poses.json preflight.py make.py cam.py audit_h.py native_run.py rebuild-direct.js export.js'.split():
  shutil.copyfile(seed_dir/name,dest/name)
 shutil.copytree(seed_dir/'D-template-cam',dest/'D-template-cam')
 result=search_order()
 (dest/'selection.json').write_text(json.dumps(result,indent=1))
 return result
def run(dest,tag,native):
 global allowed
 sel=prepare(dest) if tag=='X245L' else load(dest/'selection.json')
 assert sel['seed']==sha(seed)
 parts=assemble(sel['selected'])
 if tag in ('W245L','V245L'):
  from inside import pick_inside,route_inner
  from repeat import solve
  from trim import cleanup
  info=pick_inside(sel)
  if (dest/'inside.json').exists():assert load(dest/'inside.json')==info
  else:(dest/'inside.json').write_text(json.dumps(info,indent=1))
  parts,changes=cleanup(route_inner(sel,info))
  parts,repeat=solve(parts)
  assert frozen(parts,TARGET)==frozen(unpack(read(dest/'Y245L/pcb/PCB.epcb2')),TARGET)
  allowed=TARGET|set(changes)|{'0'}
  if tag=='V245L':
   from inside import cn5
   parts=cn5(parts)
   allowed|={'CIN_2','COUT_2'}
 if tag in ('Z245L','Y245L'):
  from trim import cleanup
  parts,changes=cleanup(parts)
  allowed=TARGET|set(changes)
  if tag=='Z245L':
   (dest/'cleanup.json').write_text(json.dumps(changes,indent=1))
  else:
   from repeat import solve
   assert frozen(parts,set())==frozen(unpack(read(dest/'Z245L/pcb/PCB.epcb2')),set())
   parts,info=solve(parts)
   allowed=allowed|{'0'}
   (dest/'repeat.json').write_text(json.dumps(info,indent=1))
 write_board(dest,tag,parts)
 subprocess.run([sys.executable,'-B','make.py',tag],cwd=dest,check=True)
 if native:subprocess.run([sys.executable,'-B','native_run.py',tag],cwd=dest,check=True)
if __name__=='__main__':
 assert __debug__ and re.fullmatch('order[0-9]+',sys.argv[1]) and sys.argv[2]in ('X245L','Z245L','Y245L','W245L','V245L')
 run(home/sys.argv[1],sys.argv[2],'--native'in sys.argv)






