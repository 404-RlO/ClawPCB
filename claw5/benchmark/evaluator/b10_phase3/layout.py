from place import *
from native_run import run
import shutil,hashlib,base64,zipfile
f=root/'../phase2/Reference/pcb/PCB.epcb2'
assert hashlib.sha256(f.read_bytes()).hexdigest()==json.loads((root/'../phase2/metrics.json').read_text())['scores']['Reference']['sha']
r=documents(f.read_text(encoding='utf8'))[-1][1]
assert pinmap(r)==nets and designators(r)==refs
coord={refs[k]:[b[c] for c in ('x','y','angle','layerId')] for k,b in table(r,'COMPONENT')}
assert len(coord)==125 and set(coord)==set(P)
for item,b in rows:
 k=item['type']
 if k=='COMPONENT':
  n=refs[item['id']]
  x,y,a,l=coord[n]
  assert l==1 and a%90==0
  if b['locked']:assert [b[z]for z in ('x','y','angle')]==[x,y,a]
  b.update(x=x,y=y,angle=a)
  P[n]=[(x-ox)*mm,(y-oy)*mm,a]
 if k=='ATTR':
  x,y,a,l=coord[refs[b['parentId']]]
  b.update(x=x,y=y,valueVisible=False)
for k in ['POUR','POURED','LINE','ARC','VIA','TEARDROP']:assert not table(rows,k)
(root/'pos9.json').write_text(json.dumps(P))
(root/'poses.json').write_text(json.dumps(coord))
(root/'H-labels.json').write_text(json.dumps(P))
dump=lambda x:json.dumps(x,separators=(',',':'),ensure_ascii=False)
prefix=text[:text.rindex('{"type":"DOCHEAD"')]
body=prefix+text[len(prefix):].splitlines()[0]+'\n'+'|\n'.join(dump(h)+'||'+dump(b) for h,b in rows)
target=root/'Blank'
shutil.copytree(src,target)
(target/'pcb/PCB.epcb2').write_text(body,encoding='utf8',newline='\n')
res=run(target,'unrouted','export')
(root/'blank.zip').write_bytes(base64.b64decode(res['data']))
out=root/'D-template-cam'
out.mkdir(exist_ok=True)
with zipfile.ZipFile(root/'blank.zip') as z:
 for k in z.namelist():
  if k.upper().endswith(('.GTO','.GTS','.GKO','.DRL')):(out/Path(k).name).write_bytes(z.read(k))

