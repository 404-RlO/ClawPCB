"""Freeze other nets, attempt multiple shape-aware rip-up passes per net."""
import argparse,json,subprocess,sys,shutil,re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from run import HOME,HERE,BASE,ZIG,edit,source,setup,measure
from finish import prepare,build

def local_source():
    s=source(local=True)
    t=(BASE/'long.c').read_text(encoding='utf8')
    s=s[:s.index('  if(end==-1)')]+t[t.index('  if(end==-1)'):t.index(' for(turn=1;turn<=20;turn++)')]+(HERE/'refine.inc').read_text(encoding='utf-8-sig')+t[t.index('   int conflicts=0'):]
    s=edit(s,'if(pt->hard','if(pt->occ || (pt->hard')
    s=edit(s,'pt->hard!=n)continue;','pt->hard!=n))continue;')
    s=edit(s,'!b->hard&&b->own','!b->hard&&!b->occ&&b->own')
    return edit(s,'static Net old;', (HERE/'shape.inc').read_text(encoding='utf-8-sig')+'\nstatic Net old;')

def trial(parent,dest,key):
    if not key.isdecimal():raise ValueError(key)
    info=json.loads((parent/f'runY{key}.json').read_text())
    seed=info['seed']
    for prefix,ext in [('r','txt'),('run','json'),('log','txt')]:
        shutil.copyfile(parent/f'{prefix}Y{key}.{ext}',dest/f'{prefix}C{seed}.{ext}')
    subprocess.run([sys.executable,'-B','-c',f'from expand import convert;convert({seed})'],cwd=dest,check=True)
    with (dest/f'logY{seed}.txt').open('x')as log:
        p=subprocess.run([dest/'local.exe','grid.txt',f'rY{seed}.txt',str(seed),'width.txt','C',f'warm{seed}.txt'],cwd=dest,stdout=log,stderr=subprocess.STDOUT,timeout=900)
    result=dict(status=p.returncode,seed=seed,parent=parent.name,key=key)
    if not p.returncode:result['raw']=measure(dest/f'rY{seed}.txt')
    (dest/f'runY{seed}.json').write_text(json.dumps(result))
    print(result,flush=True)
    build(str(seed))

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('parent')
    p.add_argument('output')
    p.add_argument('keys',nargs='+')
    a=p.parse_args()
    if not __debug__ or not all(re.fullmatch('[A-Za-z0-9_-]+',k)for k in (a.parent,a.output)):p.error('invalid run')
    dest=HOME/a.output
    parent=HOME/a.parent
    if not all(k.isdecimal() for k in a.keys):p.error('invalid route key')
    if len(set(json.loads((parent/f'runY{k}.json').read_text())['seed'] for k in a.keys))!=len(a.keys):p.error('duplicate seed')
    setup(dest)
    prepare(dest)
    (dest/'expand.py').write_text((BASE/'long.py').read_text(encoding='utf8').split('def compile_router')[0],encoding='utf8')
    (dest/'local.c').write_text(local_source(),encoding='utf8')
    subprocess.run([ZIG,'cc','-O3','local.c','-o','local.exe'],cwd=dest,check=True)
    import os
    os.chdir(dest)
    with ThreadPoolExecutor(4)as pool:
        tasks=[pool.submit(trial,parent,dest,key) for key in a.keys]
        for t in tasks:t.result()

if __name__=='__main__':main()
