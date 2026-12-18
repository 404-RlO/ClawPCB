"""Create fresh project copies from frozen copper and verify the generated routes."""
import sys,argparse,shutil
from optimize import HOME,SEEDS,sha,load
from materialize import build
from labels_only import relabel

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('output')
    p.add_argument('seeds',type=int,nargs='+',choices=SEEDS)
    opt=p.parse_args()
    dest=HOME/opt.output
    if not __debug__ or dest.resolve().parent!=HOME.resolve():p.error('bad parameters')
    sys.path.insert(0,str(dest))
    results=load(dest/'selection.json')
    for seed in opt.seeds:
        assert sha(dest/f'{seed}-3.txt')==results[str(seed)]['sha']
        tag=build(dest,seed,3)
        shutil.copyfile(dest/tag/'pcb/PCB.epcb2',dest/(tag+'-initial.epcb2'))
    for seed in opt.seeds:
        relabel(dest,seed)
if __name__=='__main__':main()

