"""Screen a family of B10 endpoint templates against frozen copper."""
from fine import BASE, HOME, read, template, copper, stats, bundle_span, publish
from clearance import fixture, conflicts
from itertools import product
import json, sys, re

def measure(paths):
    lines,holes=copper(paths)
    m=stats(lines,holes)
    m['span8']=bundle_span([t[:6]for t in lines],8)[0]
    extra=0
    for pts in paths.values():
        extra+=sum(abs(x-u)+abs(y-v)for (x,y,l),(u,v,k)in zip(pts,pts[1:]))
        extra-=abs(pts[0][0]-pts[-1][0])+abs(pts[0][1]-pts[-1][1])
    m['back']=round(extra/20,4)
    return m

def accept(m,old):
    return (m['holes']==old['holes'] and m['jogs']==0 and
            all(m[k]>=old[k] for k in ['span6','span8','aligned','bus']) and
            all(m[k]<old[k] for k in ['turns','back','camera_mm']))

def fit():
    check=fixture()
    old=measure(read(BASE/'245-3.txt'))
    valid=[]
    total=0
    for left,pitch,step,knee,y2,tip in product(
            [450.4,450.6,450.8],[4.6,4.65,4.7],[9.5,10],[489,490,491],[60,61],[434,434.1]):
        total+=1
        params=dict(left=left,pitch=pitch,step=step,knee=knee,y2=y2,tip=tip)
        paths=template(**params)
        if next(conflicts(paths,check),None):continue
        m=measure(paths)
        if accept(m,old):valid.append(dict(params=params,metrics=m))
    if not valid:raise ValueError('no feasible escape comb')
    def rank(row):
        m=row['metrics']
        return (m['aligned'],-m['turns'],-m['back'],m['bus'],m['paired'],-m['camera_mm'])
    valid.sort(key=rank,reverse=True)
    return dict(total=total,old=old,valid=valid)

if __name__=='__main__':
    if not __debug__ or len(sys.argv)!=2 or not re.fullmatch('[a-zA-Z0-9_-]+',sys.argv[1]):
        sys.exit('fit.py OUTPUT or fit.py preview')
    result=fit()
    winner=result['valid'][0]
    print(result['total'],len(result['valid']),winner)
    if sys.argv[1]!='preview':
        dest=HOME/sys.argv[1]
        publish(dest,template(**winner['params']))
        (dest/'fit.json').write_text(json.dumps(result,indent=2))

