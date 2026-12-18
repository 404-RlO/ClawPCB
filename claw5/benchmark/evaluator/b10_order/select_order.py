"""Screen bank orders and the spatial allocation of the bottom-layer fanout."""
from orderbus import candidate,readability,fixture,conflicts,copper,measure,publish,HOME,BUS
from itertools import product
import argparse,json,re

def evaluate(p,check):
    lines,vias=copper(p)
    m=measure(p)
    m.update(readability(lines,vias,BUS))
    m['order']=[n[-1]for x,n in sorted((x,n)for n,l,x,y,u,v,*_ in lines
               if l==2 and x==u and min(y,v)<16<max(y,v))]
    m['conflicts']=sum(1 for _ in conflicts(p,check))
    return m

def eligible(m):
    return (not m['conflicts'] and m['holes']==16 and not m['jogs'] and not m['overlap_mm']
            and m['min_nn']>=.96 and m['close_pairs']<=3 and m['crossings']<=5
            and m['turns']<=58 and m['bus']>=75 and m['span8']>=12.4)

def rank(m):
    return (-m['crossings'],-m['turns'],round(m['bus']+.55*m['span6']+.55*m['span8']
            +.15*m['aligned']+2*m['median_nn']-.12*m['close_pairs'],4),-m['back'],-m['camera_mm'])

def trial():
    check=fixture()
    controls=['00','10','01','11']
    rows=[]
    counts={k:dict(tested=0,clear=0,eligible=0)for k in controls}
    for rail,pitch,outer,inner,knee,vy,off in product(
            [86,87.5,88.5,89.5],[4,4.5],[508.5,511.15],[505,507.4],[484.6,485],[74.5,75],[0,1.8]):
        for key in controls:
            left,right=key[0]=='1',key[1]=='1'
            # Parameters only affect the right bank. Count fixed routes once.
            stat=counts[key]
            if not right and stat['tested']:continue
            kw=dict(left=left,right=right)
            if right:kw.update(rail=rail,pitch=pitch,outer=outer,inner=inner,knee=knee,via_y=vy,offset=off)
            m=evaluate(candidate(**kw),check)
            stat['tested']+=1
            if not m['conflicts']:stat['clear']+=1
            if eligible(m):
                stat['eligible']+=1
                rows.append(dict(params=kw,metrics=m,rank=rank(m)))
    if not rows:raise ValueError('No acceptable routes')
    rows.sort(key=lambda item:item['rank'],reverse=True)
    best={k:v for k,v in rows[0]['params'].items()if k not in ('left','right')}
    controls={key:evaluate(candidate(key[0]=='1',key[1]=='1',**best),check) for key in controls}
    return dict(total=sum(v['tested'] for v in counts.values()),counts=counts,valid=rows,controls=controls)

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--output',help='new LQ14F directory to build and verify')
    args=ap.parse_args()
    if not __debug__ or (args.output and not re.fullmatch('[a-zA-Z0-9_-]+',args.output)):ap.error('invalid output')
    result=trial()
    win=result['valid'][0]
    print(result['total'],len(result['valid']),win['params'],win['rank'],flush=True)
    if args.output:
        dest=HOME/args.output
        publish(dest,candidate(**win['params']))
        (dest/'selection.json').write_text(json.dumps(result,indent=2))

if __name__=='__main__':main()
