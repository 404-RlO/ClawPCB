"""Run the same K cleanup with the original layout, widths, label positions and USB pair routes."""
from pathlib import Path
import sys,json,subprocess,shutil
from concurrent.futures import ThreadPoolExecutor
src=Path(__file__).resolve().parent
root=Path.cwd()
sys.path.insert(0,str(root))
from preflight import inspect
from lq14_quality import analyze
def build(tag):
    seed=tag[1:]
    key=tag+'L'
    if json.loads(Path('run'+tag+'.json').read_text())['status']:return
    def fixed(p):
        return [x for x in Path(p).read_text().splitlines() if x.strip() and not x.startswith('D_DATA')]
    assert fixed('r'+tag+'.txt')==fixed('rC'+seed+'.txt')
    f=root/key/'pcb/PCB.epcb2'
    if not f.exists():
        shutil.copyfile('../phase3/K'+seed+'L-optimized.json',key+'-optimized.json')
        with open(key+'-build.log','x')as out:
            subprocess.run([sys.executable,'-B','build_h.py',tag,key],check=True,stdout=out,stderr=subprocess.STDOUT)
    a=analyze(f)
    if set(inspect(f))-{'GND'}:raise ValueError('Detached nets: '+key)
    with open(key+'-quality.json','x') as out:json.dump(a,out,indent=2)
    print(key,a['geometry'],str(a['issues'])[:160],flush=True)
with ThreadPoolExecutor(3) as pool:
    list(pool.map(build,[a+str(n)for n in [228,211,245]for a in 'KY']))

