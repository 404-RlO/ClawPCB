"""B10 camera data group trial, based on the local phase3 raw routes."""
import argparse,hashlib,json,shutil,subprocess,sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE=Path(__file__).resolve().parent
REPO=HERE.parents[2]
HOME=REPO/'benchmark/results/LQ14F'
BASE=HOME/'phase3'

def build_source():
    s=(BASE/'long.c').read_text(encoding='utf8')
    start=s.index(' for(turn=1;turn<=20;turn++)')
    end=s.index('   int conflicts=0',start)
    s=s[:start]+(HERE/'group.c.inc').read_text(encoding='utf-8-sig')+s[end:]
    for a,b in [
      ('if(argc!=7','if(argc!=8'),
      ('policy=argv[5]', 'mode=atoi(argv[7]); policy=argv[5]'),
      ('void route(int n){',r'''static int lane[MAX],mode,center,lo,hi;
static int is_member(int n){
 const char *s=T[n].name;
 return strlen(s)==7&&!strncmp(s,"D_DATA",6)&&s[6]>='0'&&s[6]<='7';
}
static inline int attraction(int n,int p){
 if(!mode||!lane[n])return 0;
 int y=p%A/W;
 if(y<=lo||y>=hi)return 0;
 int delta=abs(p%W-lane[n]);
 int cost=(delta+2)/3+(p<A?4:0);
 if(cost>12)cost=12;
 if(y-lo<cost)cost=y-lo;
 if(hi-y<cost)cost=hi-y;
 return cost;
}
void route(int n){'''),
      ('if(pt->occ || (pt->hard&&pt->hard!=n))','if(pt->hard&&pt->hard!=n)'),
      ('!b->hard&&!b->occ&&b->own!=gen','!b->hard&&b->own!=gen'),
      ('int v=g+stair+10+', 'int v=g+stair+attraction(n,q)+10+'),
      ('if(conflicts<min){','if(!bad){')]:
        if s.count(a)!=1:raise ValueError(a)
        s=s.replace(a,b)
    return s

def setup(dest):
    dest.mkdir(exist_ok=True)
    if any(dest.iterdir()):raise FileExistsError(dest)
    for f in ('grid.txt grid9.txt ink-mask.bin width.txt pos9.json poses.json H-labels.json '
              'base.py place.py cam.py preflight.py protected.py fillet_g.py tidy.py chamfer.py '
              'labels.py audit_h.py native_run.py export.js rebuild-direct.js').split():
        shutil.copyfile(BASE/f,dest/f)
    shutil.copytree(BASE/'D-template-cam',dest/'D-template-cam')
    (dest/'bus.c').write_text(build_source(),encoding='utf8')
    zig=REPO/'.local/b10-compiler/ziglang/zig.exe'
    subprocess.run([zig,'cc','-O3','bus.c','-o','bus.exe'],cwd=dest,check=True)
    body=(BASE/'long.py').read_text(encoding='utf-8-sig').split('def compile_router')[0]
    (dest/'expand.py').write_text(body,encoding='utf8')
    s=(BASE/'build_h.py').read_text(encoding='utf-8-sig')
    s=s.replace("target.name[0] in \"KJ\"","target.name[0] in \"KY\"").replace("target.name[0] in 'JK'","target.name[0] in 'KY'").replace("},target.name[0])","},'K')")
    (dest/'build_h.py').write_text(s,encoding='utf8')

def trial(dest,seed):
    raw=('B' if seed==262 else 'Y')+str(seed)
    for prefix,ext in [('r','txt'),('run','json'),('log','txt')]:
        shutil.copyfile(BASE/f'{prefix}{raw}.{ext}',dest/f'{prefix}C{seed}.{ext}')
    subprocess.run([sys.executable,'-B','-c',f'from expand import convert;convert({seed})'],cwd=dest,check=True)
    for mode,arm in enumerate('YK'):
        tag=f'{arm}{seed}'
        args=[str(dest/'bus.exe'),'grid.txt',f'r{tag}.txt',str(seed),'width.txt','C',f'warm{seed}.txt',str(mode)]
        with (dest/f'log{tag}.txt').open('x')as log:
            p=subprocess.run(args,cwd=dest,stdout=log,stderr=subprocess.STDOUT,timeout=300)
        (dest/f'run{tag}.json').write_text(json.dumps(dict(status=p.returncode,mode=mode,source=raw)))
        print(tag,p.returncode,flush=True)

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('name')
    opts=parser.parse_args()
    if not opts.name.isascii() or not opts.name.replace('-','').isalnum():parser.error('New folder name required')
    dest=HOME/opts.name
    setup(dest)
    with ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(lambda n:trial(dest,n),[228,211,245]))

