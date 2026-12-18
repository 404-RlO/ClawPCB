"""Classify straight 45-degree runs, in mm. Group relief is opt-in by net family.

This soft cost never authorizes changing a protected trace or reducing clearance.
The raw 3 mm length statistic remains independent of the style decision.
"""
from collections import defaultdict
from itertools import combinations
from math import sqrt

def runs(tracks):
    groups = defaultdict(list)
    for t in tracks:
        (x,y),(u,v)=t['a'],t['b']
        dx,dy=u-x,v-y
        if t.get('angle') or min(abs(dx),abs(dy))<1e-5 or abs(abs(dx)-abs(dy))>2.1e-5:
            continue
        s=1 if dx*dy>0 else -1
        groups[t['net'],t['layer'],s,round(y-s*x,4)].append(sorted([x,u]))
    for (net,layer,s,c),pieces in groups.items():
        merged=[]
        for x,u in sorted(pieces):
            if merged and x<=merged[-1][1]+2e-5:
                merged[-1][1]=max(merged[-1][1],u)
            else:
                merged.append([x,u])
        for x,u in merged:
            yield dict(net=net,layer=layer,slope=s,offset=c/sqrt(2),
                       begin=(2*x+s*c)/sqrt(2),end=(2*u+s*c)/sqrt(2),
                       length=(u-x)*sqrt(2),a=(x,x*s+c),b=(u,u*s+c))

def evaluate(tracks,families,*,threshold=3.,ceiling=5.,min_ratio=.70,max_pitch=1.,pitch_ratio=1.25):
    """Require three different nets sharing one projected interval, never just a chain of pairs."""
    if not (0<threshold<=ceiling and 0<min_ratio<=1 and max_pitch>0 and pitch_ratio>=1):
        raise ValueError("Invalid diagonal parameters")
    family={}
    for idx,names in enumerate(families):
        for name in names:
            if name in family:
                raise ValueError("Overlapping diagonal families")
            family[name]=idx
    rows=[r for r in runs(tracks) if r['length']>=threshold-1e-6]
    pools=defaultdict(list)
    for r in rows:
        r['support']=0
        if r['net'] in family:
            pools[family[r['net']],r['layer'],r['slope']].append(r)
    for pool in pools.values():
        ordered=sorted(pool,key=lambda r:r['offset'])
        for i,a in enumerate(ordered):
            nearby=[]
            for b in ordered[i+1:]:
                if b['offset']-a['offset']>2*max_pitch+1e-5:
                    break
                if b['net']!=a['net'] and b['end']>a['begin'] and b['begin']<a['end']:
                    nearby.append(b)
            for b,c in combinations(nearby,2):
                if b['net']==c['net']:
                    continue
                d,e=b['offset']-a['offset'],c['offset']-b['offset']
                if min(d,e)<=1e-5 or max(d,e)>max_pitch+1e-5 or max(d,e)>pitch_ratio*min(d,e)+1e-5:
                    continue
                triple=(a,b,c)
                shared=min(t['end']for t in triple)-max(t['begin']for t in triple)
                if shared+1e-5>=min_ratio*max(t['length']for t in triple):
                    for r in triple:
                        r['support']=max(r['support'],shared)
    penalty=0.
    for r in rows:
        r['grouped']=bool(r['support'])
        r['limit']=ceiling if r['grouped'] else threshold
        r['excess']=max(0.,r['length']-r['limit'])
        # Keep a residual cost for every extra millimetre, even inside a bundle.
        penalty+=r['excess']+.15*(max(0,r['length']-threshold)-r['excess'])
    return dict(total=len(rows),grouped=sum(r['grouped']for r in rows),
                isolated=sum(not r['grouped']for r in rows),
                over_limit=sum(r['excess']>1e-5 for r in rows),
                cost=round(penalty,6),runs=rows)

