"""Full reroute experiment, using C's original grid, costs and negotiated congestion."""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import json,time,subprocess,sys
def patch():
 s=Path('../phase1/route.c').read_text(encoding='utf8')
 before='int run=di&&!change?C[p].run+1:1;'
 after=before+'''
    /* dir stores the heading preceding this run. Never inherit across a via. */
    int prior=di?C[p].dir:0;
    int stair=0;
    if(change){
     int span=C[p].run;
     int zig=prior==off[k];
     if(span<=3)stair+=48;
     else if(span<=7)stair+=16;
     if(zig && span<12)stair+=span<=6?46:22;
    }'''
 for a,b in [(before,after),('int v=g+10+', 'int v=g+stair+10+'),('c->run=run;', 'c->dir=change?di:prior;c->run=run;'),('z->high?8500:680','z->high?8500:970')]:
  assert s.count(a)==1
  s=s.replace(a,b)
 Path('phase2.c').write_text(s,encoding='utf8')
def job(seed):
 key='F'+str(seed)
 args=['.\\phase2.exe','grid.txt','r'+key+'.txt',str(seed),'width.txt','C']
 start=time.monotonic()
 with open('log'+key+'.txt','x')as log:
  proc=subprocess.run(args,stdout=log,stderr=subprocess.STDOUT,timeout=1500)
 out=dict(id=key,status=proc.returncode,seconds=round(time.monotonic()-start,2),args=args)
 Path('run'+key+'.json').write_text(json.dumps(out))
 print(out,flush=True)
if __name__=='__main__':
 patch()
 subprocess.run([sys.argv[1],'cc','-O3','phase2.c','-o','phase2.exe'],check=True)
 with ThreadPoolExecutor(max_workers=5) as pool:
  list(pool.map(job,[228,211,245,194,262,279]))

