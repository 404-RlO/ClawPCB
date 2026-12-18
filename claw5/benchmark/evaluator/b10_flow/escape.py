"""Fixed-order escape search on B10-245. Grid coordinates in 0.1 mm."""
import sys, pathlib, math, itertools
HERE=pathlib.Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'b10_fanout'))
from fine import template,copper,publish,HOME,read,BUS
from fit import measure
from clearance import fixture,conflicts

def candidate(h=305.6,x=466.4,shift=1.5,spread=1.5,left=499.75,right=504.15,join=505):
    p=template()
    def route(i,top,bottom):
        n='D_DATA'+str(i)
        old=p[n]
        j=next(j for j,(a,b) in enumerate(zip(old,old[1:]))if a[2]==b[2]==2 and b[1]-a[1]>140)
        p[n]=[(*pt,1) for pt in top]+[(*pt,2) for pt in [top[-1]]+bottom]+old[j+1:]
    route(0,[(507,63),(507,55),(504,52),(467.6,52),(450.6,69)],[])
    route(1,[(497,63),(497,71),(489.8,78.2),(466.55,78.2),(461.6,73.25)],[(455.25,79.6)])
    route(2,[(492,63),(492,70),(490.1,71.9),(474,71.9)],[(474,81.7),(464.55,91.15)])
    route(3,[(502,63),(502,72),(491.8,82.2),(464.6,82.2),(461.6,85.2)],[(459.9,86.9)])
    route(4,[(512,63),(512,76.1),(514.5,78.6)],[(514.5,92),(508.5,98),(485,98),(483.15,99.85)])
    route(5,[(522,63),(522,47.5),(519,44.5)],[(left,563.5-left),(left,583-left),(497,86),(475.2,86),(469.2,92)])
    route(6,[(532,63),(532,52.2),(533.4,50.8)],[(508,76.2),(508,join-414),(join,94),(480,94),(478.5,95.5)])
    route(7,[(542,63),(542,44.5)],[(529.5,44.5),(right,574-right),(right,590-right),(500,90),(477,90),(473.85,93.15)])
    # Adjust paired vias on the U17 side, holding the previous pad endpoints.
    for i,g,y in [(4,476,(325+h)/2),(6,476,h),(7,x,h)]:
        a=p['D_DATA'+str(i)]
        u=a[-5][0]
        b=(g+320-y,320,1) if i==4 else (a[-1][0],y+g-a[-1][0],1)
        a[-5:]=[(round(u,4),round(y-u+g,4),2),(g,y,2),(g,y,1),b,a[-1]]
    for i in (2,5):
        a=p['D_DATA'+str(i)]
        j=next(j for j,k in enumerate(a) if k[2]==2 and k[1]>280)
        for k in (j,j+1):
            u,v,l=a[k]
            a[k]=(u,v-shift,l)
    a=p['D_DATA2']
    j=a.index((456,315,2))
    a[j:j+2]=[(456,313,2),(451.65,317.35,2)]
    a=p['D_DATA0']
    for k in range(-5,-1):
        u,v,l=a[k]
        a[k]=(u,round(v-spread,5),l)
    return {n:[(round(u,5),round(v,5),l)for u,v,l in pts]for n,pts in p.items()}
