"""Build an isolated B10 trial from a conflict-free grid. Run inside trial directory."""
import argparse,json,shutil,sys,subprocess
from pathlib import Path
HERE=Path(__file__).resolve().parent
BASE=HERE.parents[1]/'results/LQ14F/phase3'
def prepare(dest):
    original=(BASE/'protected.py').read_text(encoding='utf8')
    # Reuse the branch, via, width and obstacle checks from the K cleanup.
    body=original.replace('from pcb_refine import paths','from pcb_refine import paths\nfrom polish import optimize')
    body=body.replace("q=straighten(p,safe,", "q=optimize(p,safe,")
    if body==original:raise ValueError('missing optimizer hook')
    (dest/'protected.py').write_text(body,encoding='utf8')
    shutil.copyfile(HERE/'polish.py',dest/'polish.py')

def build(key):
    if not key.isdecimal():raise ValueError(key)
    tag='K'+key+'L'
    if Path(tag).exists():raise FileExistsError(tag)
    def run(*args):
        return subprocess.run([sys.executable,'-B',*args],check=True)
    if json.loads(Path('runY'+key+'.json').read_text())['status']!=0:raise ValueError('unrouted')
    run('labels.py','Y'+key,tag)
    run('make.py',tag)
    return tag
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('keys',nargs='+')
    p.add_argument('--native',action='store_true')
    opt=p.parse_args()
    if not __debug__:raise RuntimeError('Keep assertions enabled')
    prepare(Path.cwd())
    for key in opt.keys:
        tag=build(key)
        if opt.native:
            subprocess.run([sys.executable,'-B','native_run.py',tag],check=True)
