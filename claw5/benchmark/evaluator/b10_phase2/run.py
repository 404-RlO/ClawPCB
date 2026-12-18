"""Rebuild matched C, J, Y and K boards in a new local folder under LQ14F."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
HOME = REPO / 'benchmark/results/LQ14F'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output')
    parser.add_argument('--seeds', type=int, nargs='+', choices=(211,228,245), default=[228,211,245])
    parser.add_argument('--labels', action='store_true')
    args = parser.parse_args()
    if (not re.fullmatch('[A-Za-z0-9_-]+',args.output)
            or len(set(args.seeds)) != len(args.seeds)):
        parser.error('Expected a new folder and distinct seeds')
    src = HOME/'phase1'
    dest = HOME/args.output
    dest.mkdir()
    for p in HERE.glob('*.py'):
        if p.name!='run.py':
            shutil.copyfile(p,dest/p.name)
    manifest = json.loads((HERE/'inputs.json').read_text())
    for name,expected in manifest.items():
        if hashlib.sha256((src/name).read_bytes()).hexdigest()!=expected:
            raise ValueError('Changed phase 1 input '+name)
        if name!='route.c':
            shutil.copyfile(src/name,dest/name)
    shutil.copytree(src/'D-template-cam',dest/'D-template-cam')
    def command(*cmd):
        subprocess.run([sys.executable,'-B',*cmd],cwd=dest,check=True)
    command('-c','import search;search.patch()')
    command('long.py',str(REPO/'.local/b10-compiler/ziglang/zig.exe'),*map(str,args.seeds))
    command('make.py',*(a+str(n) for n in args.seeds for a in 'CJYK'))
    if args.labels:
        for seed in args.seeds:
            command('labels.py',f'Y{seed}',f'K{seed}L')
            command('make.py',f'K{seed}L')


if __name__=='__main__':
    main()

