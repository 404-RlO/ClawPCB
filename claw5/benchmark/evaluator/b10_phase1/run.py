"""Reproduce the LQ14F B10 stage 1 commands in a NEW results subfolder."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
HOME = REPO / 'benchmark/results/LQ14F'


def launch(folder, tag):
    args = [str(folder / 'route.exe'), 'grid.txt', f'r{tag}.txt', tag[1:], 'width.txt', tag[0]]
    start = time.monotonic()
    with (folder/f'log{tag}.txt').open('x') as log:
        proc = subprocess.run(args, stdout=log, stderr=subprocess.STDOUT, cwd=folder, timeout=1500)
    result = dict(id=tag, seconds=round(time.monotonic()-start,2), status=proc.returncode, args=args)
    (folder/f'run{tag}.json').write_text(json.dumps(result))
    print(tag, proc.returncode, flush=True)
    if proc.returncode not in (0,1):
        proc.check_returncode()


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument('folder', help='New name below benchmark/results/LQ14F')
    args.add_argument('--seeds', type=int, nargs='+', default=[211,194,228,245,262,279])
    args.add_argument('--workers', type=int, default=4)
    opts = args.parse_args()
    if (not re.fullmatch('[A-Za-z0-9_-]+', opts.folder) or len(set(opts.seeds)) != len(opts.seeds)
            or not all(0 <= seed < 2**31 for seed in opts.seeds) or opts.workers < 1):
        args.error('Expected a new folder, distinct nonnegative seeds and positive worker count')
    source = HOME/'claw5-02'
    dest = HOME/opts.folder
    manifest = json.loads((HERE/'inputs.json').read_text())
    for name, digest in manifest.items():
        if sha256((source/name).read_bytes()).hexdigest() != digest:
            raise ValueError('Changed H input: '+name)
    dest.mkdir()
    for name in manifest:
        if '/' not in name and name != 'inkrouter.c':
            shutil.copyfile(source/name,dest/name)
    shutil.copytree(source/'D-template-cam',dest/'D-template-cam')
    for name in ['prepare.py','build.py','build_h.py','fillet_g.py','tidy.py','native_run.py']:
        shutil.copyfile(HERE/name,dest/name)
    subprocess.run([sys.executable,'-B','prepare.py'],cwd=dest,check=True)
    zig = REPO/'.local/b10-compiler/ziglang/zig.exe'
    subprocess.run([str(zig),'cc','-O3','route.c','-o','route.exe'],cwd=dest,check=True)
    tags = [arm+str(seed) for seed in opts.seeds for arm in 'ABC']
    with ThreadPoolExecutor(max_workers=opts.workers) as pool:
        list(pool.map(lambda tag: launch(dest,tag),tags))
    subprocess.run([sys.executable,'-B','build.py'],cwd=dest,check=True)


if __name__ == '__main__':
    main()

