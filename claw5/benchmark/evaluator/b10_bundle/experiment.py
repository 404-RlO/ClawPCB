"""B10 fixed-background camera bundle experiments, starting from Team04."""
import argparse,sys,json,subprocess,shutil,re,hashlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'b10_axis'))
from run import HOME,BASE,ZIG,setup,edit
OLD=HOME/'team04'
SEEDS=(245,228,262,211,194,279)
BUS={f'D_DATA{i}'for i in range(8)}
def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()
def load(p):
    return json.loads(p.read_text(encoding='utf-8-sig'))
def inc(name):
    return (HERE/name).read_text(encoding='utf-8-sig')+'\n'
def router():
    assert sha(OLD/"local.c")=="135320bae1781a9e2126858808257128c903c9239a4aa4103722fc67734b67e7"
    s=(OLD/'local.c').read_text()
    s=s[:s.index('void route(int n){')]+s[s.index('static int diagonals'):s.index('static int angle_passes')]+inc('bundle.inc')+inc('slide.inc')+inc('search.inc')+s[s.index('int main(int argc'):]
    s=s[:s.index(' coordinate();windows();')]+''' fixed_copper(argv[7]);
 solve(argv[2],atoi(argv[8]));
 return 0;
}
'''
    for a,b in [
        ('if(argc!=7','if(argc!=9'),
        ('if(!z->size)return 12;', 'if(strncmp(z->name,"D_DATA",6))continue;if(!z->size)return 12;'),
        ('static int walk(', 'static int side,busy,lo,hi;static int channel(int,int);static int via_bonus(int);\nstatic int walk('),
        ('stage, pitch, viaRow, side, lo, hi;', 'stage,pitch;'),
        ('offer(start,8,0,-1,0,8,0,goal,two);','offer(start,side?2:6,0,-1,20,8,0,goal,two);'),
        ('int g=r.g+step_cost(d,k,s);','if(side?q%A/W<hi:q%A/W>lo)continue; int g=r.g+step_cost(d,k,s)-channel(k,q);'),
        ('r.g+via_cost,id','r.g+via_cost-via_bonus(a),id'),
        ('if(stage>=2){\n  if((k&2)', 'if(stage>=2&&x>=pitch&&x<W-pitch&&y>=pitch&&y<H-pitch){\n  if((k&2)'),
    ]:s=edit(s,a,b)
    return s

def prepare(dest,seeds):
    setup(dest)
    (dest/'bundle.c').write_text(router())
    subprocess.run([ZIG,'cc','-O3','bundle.c','-o','bundle.exe'],cwd=dest,check=True)
    (dest/'expand.py').write_text((BASE/'long.py').read_text().split('def compile_router')[0])
    sys.path.insert(0,str(dest))
    from base import documents,table,ox,oy,mm
    for tag in ('grid.txt','grid9.txt','poses.json','ink-mask.bin','width.txt'):
        assert sha(dest/tag)==sha(OLD/tag)
    for seed in seeds:
        f=OLD/f'K{seed}L/pcb/PCB.epcb2'
        assert sha(f)==load(OLD/f'K{seed}L-summary.json')['sha256']
        rows=documents(f.read_text(encoding='utf8'))[-1][1]
        def pt(b,key):
            return ((b[key+'X']-ox)*mm*10-.25,(b[key+'Y']-oy)*mm*10)
        with (dest/f'fixed{seed}.txt').open('w')as out:
            for kind in ('LINE','ARC','VIA'):
                for _,b in table(rows,kind):
                    if b['netName'] in BUS:continue
                    if kind=='VIA':
                        p=pt(b,'center')
                        print(0,*p,*p,b['viaDiameter']*.127,file=out)
                    else:
                        print(b['layerId'],*pt(b,'start'),*pt(b,'end'),b['width']*.127+(3 if kind=='ARC' else 0),file=out)
        for prefix,ext in [('r','txt'),('run','json'),('log','txt')]:
            shutil.copyfile(OLD/f'{prefix}Y{seed}.{ext}',dest/f'{prefix}C{seed}.{ext}')
def trial(dest,budget,seed):
    subprocess.run([sys.executable,'-B','-c',f'from expand import convert;convert({seed})'],cwd=dest,check=True)
    cmd=[dest/'bundle.exe','grid.txt',str(seed),str(seed),'width.txt','C',f'warm{seed}.txt',f'fixed{seed}.txt',str(budget)]
    with (dest/f'{seed}.log').open('x')as log:
        r=subprocess.run(cmd,cwd=dest,stdout=log,stderr=subprocess.STDOUT,timeout=900)
    print(seed,r.returncode,(dest/f'{seed}.log').read_text()[-250:],flush=True)
    return r.returncode
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('output')
    p.add_argument('--seeds',type=int,nargs='+',default=SEEDS,choices=SEEDS)
    p.add_argument('--budget',type=int,default=1150)
    args=p.parse_args()
    if args.budget<1 or not __debug__ or not re.fullmatch('[A-Za-z0-9_-]+',args.output) or len(set(args.seeds))!=len(args.seeds):p.error('bad parameters')
    dest=HOME/args.output
    prepare(dest,args.seeds)
    with ThreadPoolExecutor(4)as pool:codes=list(pool.map(lambda seed:trial(dest,args.budget,seed),args.seeds))
    if any(codes):raise SystemExit('Failed grid trial')
