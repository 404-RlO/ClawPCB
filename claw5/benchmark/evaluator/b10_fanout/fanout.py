"""Optimize the two ends of the eight-line B10 camera bus (245 layout)."""
import sys,os,subprocess,shutil,argparse,json,re
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'b10_trunk'))
from optimize import source,HOME,sha,load,ZIG,edit,init
BASE=HOME/'trunk04'
SEED=245

def router():
    s=source(4)
    def inc(f):return (HERE/f).read_text(encoding='utf-8-sig')+'\n'
    s=s[:s.index('static int group_score')]+inc('objective.inc')+s[s.index('static Cost cost(void)'):]
    s=s[:s.index('static int valid(Cost')]+'''static int valid(Cost a,Cost base){
 return !a.conflicts&&a.vias==16&&a.b<=62&&a.s<=2&&a.t<=3&&a.length<=28000
   &&span[6]>=190&&span[8]>=145;
}
'''+s[s.index('static int allowed(Cost'):]
    s=edit(s,'pitch=6;stage=3;mode=atoi(getenv("GROUP"));',
             'target=atoi(getenv("PITCH"));variant=atoi(getenv("VARIANT"));pitch=target;stage=3;mode=6;')
    s=edit(s,'static void solve(char*prefix,int budget){',inc('relax.inc')+'static void solve(char*prefix,int budget){')
    s=s[:s.index(' if(base.conflicts)exit(28);')]+''' if(base.conflicts||base.vias!=16)exit(28);
 relax(prefix,base,budget);
}
'''+s[s.index('int main(int argc'):]
    return s

def prepare(dest,parent):
    assert sha(BASE/'J245L/pcb/PCB.epcb2')==load(HOME/'trunk-final/metrics.json')['scores']['D245']['sha']
    assert sha(BASE/'245-3.txt')==load(BASE/'selection.json')['245']['sha']
    init(dest,[245],parent,4)
    (dest/'fan.c').write_text(router())
    subprocess.run([ZIG,'cc','-O3','fan.c','-o','fan.exe'],cwd=dest,check=True)
def trial(dest,pitch,variant,rep,budget):
    key=f'p{pitch}v{variant}r{rep}'
    cmd=[dest/'fan.exe','grid.txt',key,str(245+pitch*117+variant*723+rep*2017),'width.txt','C','warm245.txt','fixed245.txt',str(budget)]
    with (dest/(key+'.log')).open('x')as log:
        subprocess.run(cmd,cwd=dest,stdout=log,stderr=subprocess.STDOUT,timeout=900,check=True,
                       env=dict(os.environ,PITCH=str(pitch),VARIANT=str(variant)))
    print(key,(dest/(key+'.log')).read_text().splitlines()[-1],flush=True)
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('output')
    p.add_argument('--parent',default='trunk04')
    p.add_argument('--pitch',type=int,nargs='+',default=[5,4],choices=[4,5,6])
    p.add_argument('--variants',type=int,nargs='+',default=[0,1,2,3],choices=[0,1,2,3])
    p.add_argument('--budget',type=int,default=480000)
    p.add_argument('--reps',type=int,default=1)
    opt=p.parse_args()
    if not __debug__ or min(opt.budget,opt.reps)<1 or not all(re.fullmatch('[a-zA-Z0-9_-]+',k)for k in [opt.output,opt.parent]):p.error('invalid settings')
    dest=HOME/opt.output
    prepare(dest,HOME/opt.parent)
    (dest/'settings.json').write_text(json.dumps(vars(opt),indent=2))
    jobs=[(i,j,k)for k in range(opt.reps)for i in opt.pitch for j in opt.variants]
    with ThreadPoolExecutor(8)as pool:list(pool.map(lambda j:trial(dest,*j,opt.budget),jobs))

