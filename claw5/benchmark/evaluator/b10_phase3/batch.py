from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import subprocess,time,json,sys
def job(name):
 seed=int(name[1:])
 args=['.\\route.exe','grid.txt',f'r{name}.txt',str(seed),'width.txt',name[0]]
 start=time.monotonic()
 with open('log'+name+'.txt','x')as f:
  r=subprocess.run(args,stdout=f,stderr=subprocess.STDOUT,timeout=1500)
 out=dict(id=name,seconds=round(time.monotonic()-start,2),status=r.returncode,args=args)
 Path('run'+name+'.json').write_text(json.dumps(out))
 print(out,flush=True)
if __name__=='__main__':
 with ThreadPoolExecutor(max_workers=5) as pool:
  list(pool.map(job,['C'+seed for seed in sys.argv[1:]]))
