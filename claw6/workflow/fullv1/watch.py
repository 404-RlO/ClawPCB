from grade import *
import time,traceback
ids=[x['id'] for x in read(B/'batch.json')['cases']]
seen=set()
while not (B/'freeze.json').exists():
 for i in ids:
  for p in (B/i).glob('R[0-5]/receipt.json'):
   if p in seen or time.time()-p.stat().st_mtime<1:continue
   seen.add(p)
   try:grade(i,p.parent.name)
   except Exception:traceback.print_exc()
 time.sleep(10)
