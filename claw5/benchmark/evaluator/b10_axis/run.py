"""Claw5 B10 orthogonal trunk trials. Reuses only the verified phase3 placement and grid."""
import argparse, hashlib, json, math, re, shutil, subprocess, sys, time
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from itertools import pairwise

HERE=Path(__file__).resolve().parent
REPO=HERE.parents[2]
HOME=REPO/'benchmark/results/LQ14F'
BASE=HOME/'phase3'
ZIG=REPO/'.local/b10-compiler/ziglang/zig.exe'

def edit(s,a,b):
    if s.count(a)!=1:raise ValueError(a)
    return s.replace(a,b)

def source(local=False):
    s=(BASE/'phase2.c').read_text(encoding='utf8')
    s=edit(s,'void route(int n){','static int price,cap,via_cost;\nvoid route(int n){')
    s=edit(s,'policy=argv[5]', 'price=atoi(getenv("PRICE"));cap=atoi(getenv("CAP"));via_cost=atoi(getenv("VIA"));policy=argv[5]')
    s=edit(s,'z->high?8500:970','z->high?8500:via_cost')
    s=edit(s,'+4*(x>y?y:x)','+10*(x>y?y:x)')
    if local:
        # Only relax unsettled cells. Reparenting an expanded cell can invalidate
        # the 45-degree limit already checked by its descendants.
        s=edit(s,'int hist,dist,prev,tree,stamp,dir,run;', 'int hist,dist,prev,tree,stamp,dir,run,closed;')
        s=edit(s,'if(C[p].dist!=g)continue;', 'if(C[p].dist!=g||C[p].closed==tag)continue;C[p].closed=tag;')
        s=edit(s,'if(pt->hard', 'if(c->closed==tag)continue; if(pt->hard')
        s=edit(s,'if(!b->hard', 'if(C[q].closed!=tag&&!b->hard')
        s=edit(s,'weight=12','weight=14')
    else:
        s=edit(s,'weight=12','weight=13')
    s=edit(s,'turn%35','turn%65')
    s=edit(s,'turn*7+6','turn*9+6')
    s=edit(s,'level>130)level=130','level>190)level=190')
    s=s[:s.index('    int stair=0;')]+(HERE/('corner.inc' if local else 'trunk.inc')).read_text(encoding='utf-8-sig')+'\n'+s[s.index('    if(c->stamp==tag&&c->dist<=v)continue;'):]
    return s

def measure(path):
    hv=diag=vias=bends=0
    for row in path.read_text().splitlines():
        prev=None
        for (x,y,l),(u,v,k) in pairwise(tuple(map(int,p.split(','))) for p in row.split()[1:]):
            if k!=l:
                vias+=1
                prev=None
                continue
            d=math.hypot(u-x,v-y)/10
            if x==u or y==v:hv+=d
            else:diag+=d
            if prev:bends+=1
            prev=True
    return [round(100*hv/(hv+diag),2),round(hv+diag,2),vias,bends]

def setup(dest):
    for name,expected in json.loads((HERE/'inputs.json').read_text()).items():
        if hashlib.sha256((BASE/name).read_bytes()).hexdigest()!=expected:
            raise ValueError('Changed phase3 input '+name)
    dest.mkdir()
    for f in ('grid.txt grid9.txt ink-mask.bin width.txt pos9.json poses.json H-labels.json '
              'base.py place.py cam.py preflight.py protected.py fillet_g.py tidy.py chamfer.py '
              'labels.py audit_h.py native_run.py export.js rebuild-direct.js build_h.py make.py').split():
        shutil.copyfile(BASE/f,dest/f)
    shutil.copytree(BASE/'D-template-cam',dest/'D-template-cam')
    (dest/'route.c').write_text(source(),encoding='utf8')
    subprocess.run([ZIG,'cc','-O3','route.c','-o','route.exe'],cwd=dest,check=True)

def trial(dest,seed,price,cap,via):
    import os
    name=f'{seed}{price:02}{cap}{via}'
    args=[str(dest/'route.exe'),'grid.txt',f'rY{name}.txt',str(seed),'width.txt','C']
    start=time.monotonic()
    with (dest/f'logY{name}.txt').open('x')as log:
        p=subprocess.run(args,cwd=dest,stdout=log,stderr=subprocess.STDOUT,env=dict(os.environ,PRICE=str(price),CAP=str(cap),VIA=str(via)),timeout=1200)
    result=dict(status=p.returncode,seed=seed,price=price,cap=cap,via=via,seconds=round(time.monotonic()-start,1))
    if p.returncode==0: result['raw']=measure(dest/f'rY{name}.txt')
    (dest/f'runY{name}.json').write_text(json.dumps(result))
    print(name,result,flush=True)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output')
    parser.add_argument('--seeds',type=int,nargs='+',default=[194,211,228,245,262,279])
    parser.add_argument('--native',action='store_true',help='Save, reopen and verify all final boards')
    parser.add_argument('--grid-only',action='store_true')
    args=parser.parse_args()
    if not re.fullmatch('[A-Za-z0-9_-]+',args.output):parser.error('fresh output name required')
    if not __debug__ or len(set(args.seeds))!=len(args.seeds) or not all(0<n<2**31 for n in args.seeds):
        parser.error('Keep assertions on and supply distinct positive seeds')
    if args.grid_only and args.native: parser.error('No board for native verification')
    dest=HOME/(args.output+'-grid' if not args.grid_only else args.output)
    if (HOME/args.output).exists():raise FileExistsError(args.output)
    setup(dest)
    with ThreadPoolExecutor(6)as pool:
        list(pool.map(lambda seed:trial(dest,seed,54,3,1050),args.seeds))
    keys=[str(n)+'5431050' for n in args.seeds]
    if any(json.loads((dest/f'runY{k}.json').read_text())['status'] for k in keys):
        raise SystemExit('Unresolved grid conflicts. Check individual search logs.')
    if args.grid_only:return
    subprocess.run([sys.executable,'-B',HERE/'refine.py',dest.name,args.output,*keys],check=True)
    if args.native:
        subprocess.run([sys.executable,'-B','native_run.py',*[f'K{n}L' for n in args.seeds]],
                       cwd=HOME/args.output,check=True)

if __name__=='__main__':main()
