"""Placement-only B10 replay. Uses local previous experiment code, never its routes."""
import argparse
from hashlib import sha256
from pathlib import Path
import json
import re
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
HOME = REPO/'benchmark/results/LQ14F'
SEEDS = [228,211,245,194,262,279]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output')
    parser.add_argument('--seeds',type=int,nargs='+',choices=SEEDS,default=SEEDS)
    parser.add_argument('--reuse-blank',action='store_true',help='Use verified empty placement already exported by phase3')
    parser.add_argument('--native',action='store_true',help='Reopen, verify and export each finished board')
    opts=parser.parse_args()
    if not re.fullmatch('[A-Za-z0-9_-]+',opts.output) or len(set(opts.seeds))!=len(opts.seeds):
        parser.error('Expected a fresh folder and unique seeds')
    dest=HOME/opts.output
    dest.mkdir()
    for src in HERE.glob('*.py'):
        if src.name!='run.py':
            shutil.copyfile(src,dest/src.name)
    for name,digest in json.loads((HERE/'inputs.json').read_text()).items():
        f=HOME/name
        if sha256(f.read_bytes()).hexdigest()!=digest:
            raise ValueError('Changed local input '+name)
        if f.name!='grid9.txt':
            shutil.copyfile(f,dest/f.name)
    def run(*argv,check=True):
        return subprocess.run([sys.executable,'-B',*map(str,argv)],cwd=dest,check=check)
    if opts.reuse_blank:
        for name,digest in json.loads((HERE/'blank.json').read_text()).items():
            src=HOME/'phase3'/name
            if sha256(src.read_bytes()).hexdigest()!=digest:
                raise ValueError('Changed blank input '+name)
            (dest/name).parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(src,dest/name)
    else:
        run('layout.py')
    run('prep.py')
    zig=REPO/'.local/b10-compiler/ziglang/zig.exe'
    subprocess.run([zig,'cc','-O3','route.c','-o','route.exe'],cwd=dest,check=True)
    run('-c','import search;search.patch()')
    run('batch.py',*opts.seeds)
    outputs=[]
    for seed in opts.seeds:
        result=json.loads((dest/f'runC{seed}.json').read_text())
        if result['status']!=0:
            print('Unrouted',seed,result['status'])
            continue
        run('long.py',zig,seed)
        run('make.py',f'C{seed}')
        tag=f'K{seed}L'
        if run('make.py',f'K{seed}',check=False).returncode:
            issues=json.loads((dest/f'K{seed}-quality.json').read_text())['issues']
            if any(v['kind']=='acute' for v in issues):
                run('retry.py',zig,seed)
                outputs.append(tag)
                continue
            if not issues or any(v['kind']!='right' for v in issues):
                raise ValueError(issues)
        run('labels.py',f'Y{seed}',tag)
        run('make.py',tag)
        outputs.append(tag)
    if opts.native and outputs:
        run('native_run.py',*outputs)
    if len(outputs)!=len(opts.seeds):
        raise SystemExit('Some requested seeds did not converge')


if __name__=='__main__':
    main()

