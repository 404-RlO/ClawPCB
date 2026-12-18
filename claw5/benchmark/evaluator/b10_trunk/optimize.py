"""Search B10 camera trunks against fixed Bundle04 backgrounds."""
import sys,os,shutil,subprocess,re,argparse,json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'b10_bundle'))
sys.path.insert(0,str(HERE.parent))
from b10_bundle.experiment import HOME,SEEDS,router,edit,sha,load,prepare,ZIG
BASELINE=HOME/'bundle04'
def source(profile=5):
    def inc(name):return (HERE/(name+'.inc')).read_text(encoding='utf-8-sig')+'\n'
    s=router()
    s=s[:s.index('static int lane_score')]+inc('end')+inc('group')+s[s.index('int main(int argc'):]
    s=edit(s,'static Cost cost(void){',inc('span')+'static Cost cost(void){')
    s=s[:s.index(' a.score= (int)')]+''' a.score=group_score(a);
'''+s[s.index(' return a;\n}',s.index(' a.score= (int)')):]
    s=s[:s.index('static int allowed')]+'''static int valid(Cost a,Cost base){
 return !a.conflicts&&a.vias<=base.vias&&a.b<=60&&a.s<=base.s+3&&a.t<=base.t+3&&
   a.length<=base.length+2400&&a.diag<=base.diag+320&&
   a.cover*base.length>=base.cover*a.length-380*base.length;
}
static int allowed(Cost a,Cost cur,Cost base,Cost prev){return valid(a,base)&&a.score>cur.score;}
'''+s[s.index('static Cost slide'):]
    s=edit(s,'if(side?q%A/W<hi:q%A/W>lo)continue;', 'if(q>=A&&(side?q%A/W<hi:q%A/W>lo))continue;')
    from profiles import apply
    return apply(s,profile)
def init(dest,seeds,parent,profile):
    prepare(dest,seeds)
    (dest/'trunk.c').write_text(source(profile))
    subprocess.run([ZIG,'cc','-O3','trunk.c','-o','trunk.exe'],cwd=dest,check=True)
    for seed in seeds:
        assert sha(dest/f'fixed{seed}.txt')==sha(BASELINE/f'fixed{seed}.txt')
        src=parent/f'{seed}-3.txt'
        assert parent.resolve().parent==HOME.resolve()
        shutil.copyfile(src,dest/f'rC{seed}.txt')
        subprocess.run([sys.executable,'-B','-c',f'from expand import convert;convert({seed})'],cwd=dest,check=True)
def trial(dest,seed,mode,rep,budget):
    prefix=f'{seed}-{mode}-{rep}'
    cmd=[dest/'trunk.exe','grid.txt',prefix,str(seed+1103*rep+113*mode),'width.txt','C',f'warm{seed}.txt',f'fixed{seed}.txt',str(budget)]
    with (dest/(prefix+'.log')).open('x')as log:
        subprocess.run(cmd,cwd=dest,stdout=log,stderr=subprocess.STDOUT,timeout=1200,env=dict(os.environ,GROUP=str(mode)),check=True)
    print(prefix,(dest/(prefix+'.log')).read_text().splitlines()[-1],flush=True)
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('name',type=str)
    p.add_argument('--budget',type=int,default=2400)
    p.add_argument('--seeds',type=int,nargs='+',default=SEEDS,choices=SEEDS)
    p.add_argument('--groups',type=int,nargs='+',default=(6,4,8),choices=(6,4,8))
    p.add_argument('--reps',type=int,default=1)
    p.add_argument('--parent',default='bundle04')
    p.add_argument('--profile',choices=[2,3,4,5],type=int,default=5)
    opt=p.parse_args()
    if not __debug__ or not re.fullmatch('[a-zA-Z0-9_-]+',opt.name) or min(opt.budget,opt.reps)<=0:p.error('invalid settings')
    dest=HOME/opt.name
    init(dest,opt.seeds,HOME/opt.parent,opt.profile)
    (dest/'settings.json').write_text(json.dumps(vars(opt),indent=2))
    jobs=[(s,g,r)for r in range(opt.reps)for g in opt.groups for s in opt.seeds]
    with ThreadPoolExecutor(8)as pool:
        list(pool.map(lambda j:trial(dest,*j,opt.budget),jobs))

