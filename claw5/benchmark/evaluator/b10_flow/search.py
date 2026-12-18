"""Select a readable escape and optionally materialize a new B10 project."""
from escape import candidate,fixture,conflicts,copper,measure,BUS,HOME,read,publish
from projection import readability
import argparse,itertools,json,re

def value(m):
    # After safety checks, cap penalties for crossing and crowding separately.
    return round(2*m['bus']+m['span8']+m['span6']+4*m['median_nn']+10*m['min_nn']
        +.15*m['aligned']-1.6*m['turns']-2*m['back']-8*m['crossings']
        -6*m['overlap_mm']-1.5*m['close_pairs']-.01*m['via_deflection'],5)

def trial():
    check=fixture()
    old=read(HOME/'fan15/245-3.txt')
    assert measure(old)['holes']==16
    pool=[]
    total=0
    for (h,x),left,right,join,spread in itertools.product(
            [(305,467),(305.5,466.5),(305.6,466.4),(305.8,466.25),(306,466)],
            [499.75,500],[504.15,504],[503,505],[1,1.5,2]):
        total+=1
        params=dict(h=h,x=x,left=left,right=right,join=join,spread=spread)
        p=candidate(**params)
        if next(conflicts(p,check),None):continue
        m=measure(p)
        if m['jogs'] or m['holes']!=16 or m['turns']>62 or m['span6']<18:continue
        m.update(readability(*copper(p),BUS))
        if m['turn_vias']!=16:continue
        pool.append(dict(params=params,score=value(m),metrics=m))
    pool.sort(key=lambda row:(-row['score'],row['metrics']['camera_mm']))
    if not pool:raise ValueError('no eligible routes')
    return dict(total=total,valid=pool,baseline=dict(measure(old),**readability(*copper(old),BUS)))

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--output',help='write and validate a new project in a fresh LQ14F run folder')
    opts=ap.parse_args()
    if not __debug__ or (opts.output and not re.fullmatch('[a-zA-Z0-9_-]+',opts.output)):ap.error('invalid output')
    result=trial()
    best=result['valid'][0]
    print(result['total'],len(result['valid']),best['params'],best['score'],flush=True)
    if opts.output:
        root=HOME/opts.output
        publish(root,candidate(**best['params']))
        (root/'selection.json').write_text(json.dumps(result,indent=2))
if __name__=='__main__':main()

