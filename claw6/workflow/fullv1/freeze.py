from grade import *
import datetime,concurrent.futures
batch=read(B/'batch.json')
ids=[s['id'] for s in batch['cases']]
assert ids==['K02','K10','K01','P096','P219','P181']
def verify():
 files={}
 def bind(x):files[str(x.relative_to(root))]=sha(x)
 bind(B/'batch.json')
 for f,h in {**batch['parents'],**batch['lock']}.items():assert sha(root/f)==h
 assert len({s['sha'] for s in batch['cases']})==len(ids)
 for s in batch['cases']:
  i=s['id'];d=B/i
  for f in ['stop.md','handoff.md','brief.md','experience.md']:bind(d/f)
  packet=bench/('blind/dev/'+i+'.zip')
  assert sha(packet)==s['sha']
  with zipfile.ZipFile(packet) as z:
   for name in z.namelist():assert z.read(name)==(d/'input'/name).read_bytes(),(i,name)
  rounds=sorted(d.glob('R[0-5]'))
  assert len(rounds)<=6
  for n,r in enumerate(rounds):
   assert r.name=='R'+str(n)
   receipt=r/'receipt.json';bind(receipt)
   for f,h in read(receipt)['hashes'].items():assert sha(r/f)==h,(i,f)
   summary=B/'evaluation'/i/r.name/'summary.json'
   assert read(summary)['pre']['candidate']==sha(r/'draft.kicad_pcb')
   bind(summary)
   for x in (summary.parent).rglob('*'):
    if x.is_file():bind(x)
   for x in d.glob(r.name+'*md'):bind(x)
 return files
def reference(i):
 assert (B/'freeze.json').is_file()
 t=read(B/i/'input/task.json');d=B/i/'reference'
 name='private/dev/'+i+'.zip';z=bench/name;assert sha(z)==read(bench/'manifest.json')['files'][name]
 if not d.exists():
  with zipfile.ZipFile(z) as packet:
   pair=json.loads(packet.read('pairing.json').decode('utf-8-sig'))
   assert pair['id']==i
   raw=packet.read('original/'+pair['pcb']);assert hashlib.sha256(raw).hexdigest()==pair['sha']
   d.mkdir();(d/t['pcb']).write_bytes(raw)
 grade(i,'reference')
if __name__=='__main__':
 files=verify()
 if not (B/'freeze.json').exists():write(B/'freeze.json',dict(at=datetime.datetime.now().astimezone().isoformat(),files=files))
 assert files==read(B/'freeze.json')['files']
 if sys.argv[1:] == ['compare']:
  with concurrent.futures.ThreadPoolExecutor(3) as e:list(e.map(reference,ids))
 print('Verified',len(files),'files')
