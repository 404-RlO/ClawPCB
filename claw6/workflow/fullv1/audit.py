from grade import *
for f,h in read(B/'freeze.json')['files'].items():assert sha(root/f)==h,f
assert not read(B/'K02/negative/result.json')['core_precheck']
files={}
for x in ['evaluation','images','diagnostic']:
 for f in (B/x).rglob('*'):
  if f.is_file():files[str(f.relative_to(B))]=sha(f)
for s in read(B/'batch.json')['cases']:
 i=s['id'];d=B/i
 for n in (d/'reference').glob('*.kicad_pcb'):files[str(n.relative_to(B))]=sha(n)
 for r in (B/'evaluation'/i).iterdir():
  q=read(r/'summary.json');v=read(r/'grade/verified.json')
  assert v['pcb']==q['pre']['checked_board']==q['cam']['source']==sha(r/'grade/candidate/board.kicad_pcb')
  assert q['pre']['input']==s['sha']
  if r.name=='reference':assert q['pre']['candidate']==sha(d/'reference'/read(d/'input/task.json')['pcb'])
  else:
   dr=read(d/r.name/'receipt.json')
   for f,h in dr['hashes'].items():assert sha(d/r.name/f)==h
   assert sha(d/r.name/'project'/read(d/'input/task.json')['pcb'])==v['pcb'],(i,r.name)
assert any(read(B/'evaluation'/s['id']/'reference/summary.json')['pre']['core_precheck'] for s in read(B/'batch.json')['cases'])
if not (B/'evidence.json').exists():write(B/'evidence.json',files)
assert read(B/'evidence.json')==files
print('PASS',len(files),'artifacts, blind negative, reference positive, project = evaluated board')
