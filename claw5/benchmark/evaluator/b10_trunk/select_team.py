"""Rank complete candidates on eight final centre lines, without the human routing."""
import itertools,sys,shutil,json,argparse
from optimize import HOME,SEEDS,HERE,BASELINE,load,sha
from geometry import stats,bundle_span

def read(p):
    traces=[];vias=[];ends={}
    for row in p.read_text().splitlines():
        n,*points=row.split()
        pts=[tuple(map(int,t.split(',')))for t in points]
        assert n not in ends
        ends[n]=sorted([pts[0],pts[-1]])
        for (x,y,k),(u,v,l) in itertools.pairwise(pts):
            if k==l:
                traces.append((n,k,x/10,y/10,u/10,v/10,8,0))
            else:
                assert (x,y)==(u,v)
                vias.append((n,x/10,y/10,25,15))
    a=stats(traces,vias)
    a['span8']=bundle_span([t[:6] for t in traces],8)[0]
    return a,ends

def rank(a):
    return (a['bus']*1.15+1.35*a['span6']+.46*a['span5']+.49*a['span']+
        .06*a['span8']+.24*a['paired']+.095*a['aligned']-1.25*a['jogs']-
        .16*a['turns']-.025*a['camera_mm']-2*a['holes'])

def select(dest,folders,seeds):
    report={}
    for seed in seeds:
        old,ends=read(BASELINE/f'{seed}-3.txt')
        choices={}
        for root in folders:
            for p in sorted(root.glob(f'{seed}-*-*-3.txt')):
                log=p.with_name(p.name[:-6]+'.log')
                data=log.read_text().splitlines()
                if len(data)<3 or not data[-2].startswith('accepted ') or not data[-1].endswith('conflicts 0'):continue
                a,pts=read(p)
                assert pts==ends
                if a['holes']>old['holes'] or a['bus']<old['bus'] or a['span6']<old['span6']:continue
                choices[p]=a
        best=max(choices,key=lambda p:rank(choices[p]))
        print(seed,best.name,choices[best],flush=True)
        tag=dest/f'{seed}-3.txt'
        if tag.exists():raise FileExistsError(tag)
        shutil.copyfile(best,tag)
        report[seed]=dict(chosen=str(best.relative_to(HOME)),sha=sha(best),
                          pool={str(k.relative_to(HOME)):v for k,v in choices.items()})
    (dest/'selection.json').write_text(json.dumps(report,indent=2))
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('out')
    p.add_argument('inputs',nargs='+')
    p.add_argument('--seeds',type=int,nargs='+',default=SEEDS,choices=SEEDS)
    args=p.parse_args()
    if not __debug__ or any((HOME/d).resolve().parent!=HOME.resolve()for d in [args.out,*args.inputs]):p.error('invalid directory')
    select(HOME/args.out,[HOME/f for f in args.inputs],args.seeds)

