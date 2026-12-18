"""Joint escape templates in 0.1 mm units. Pad identities always follow net names."""
from pathlib import Path
import sys
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'b10_flow'))
from escape import HOME,read,measure,copper,BUS,fixture,conflicts,publish
from projection import readability

def candidate(left=True,right=True,rail=88.5,pitch=4,outer=511.15,inner=507.4,
              knee=484.6,via_y=74.5,offset=0):
    """Independent four-net order choices. Rows in D7, D6, D5, D4 order."""
    y7,y6,y5,y4=[rail+j*pitch for j in range(4)]
    p={}
    def route(i,start,bottom,end):
        paths=[(1,start),(2,[start[-1]]+bottom),(1,[bottom[-1]]+end)]
        p['D_DATA'+str(i)]=[(round(x,5),round(y,5),l)for l,pts in paths for x,y in pts]
    route(0,[(507,63),(507,55),(504,52),(467.4,52),(450.6,68.8)],
          [(450.6,226.7),(447.4,229.9)],[(437,240.3),(437,265)])
    route(1,[(497,63),(497,71.65),(490.55,78.1),(466.6,78.1),(460.3,71.8)],
          [(455.25,76.85),(455.25,231.65),(447.4,239.5)],[(442,244.9),(442,265)])
    route(2,[(492,63),(492,70.35),(490.55,71.8),(470.45,71.8)],
          [(459.9,82.35),(459.9,239.35),(449.5,249.75)],[(447,252.25),(447,265)])
    route(3,[(502,63),(502,72.5),(492,82.5),(469.5,82.5),(467.5,84.5)],
          [(464.55,87.45),(464.55,277),(457.05,284.5),(449.5,284.5)],[(452,282),(452,265)])
    route(4,[(512,63),(512,via_y-3.45),(515.45,via_y)],
          [(515.45,y4+outer-515.45),(outer,y4),(knee,y4),(483.15,knee+y4-483.15),(483.15,313.8),(478.25,318.7)],[(479.55,320),(497,320)])
    route(5,[(522,63),(522,50.5),(520.5,49)],
          [(509.15,60.35),(509.15,inner+y5-509.15),(inner,y5),(480,y5),(478.5,y5+1.5),(478.5,309.5),(466.6,321.4)],[(470.2,325),(497,325)])
    route(6,[(532,63),(532,50.4+offset),(533.4,49+offset)],
          [(526.9-offset,42.5),(505,42.5),(504.15,43.35),(504.15,y6-4.15),(500,y6),(477,y6),(473.85,y6+3.15),(473.85,305.15),(467.9,311.1)],[(457,322),(457,380)])
    route(7,[(542,63),(542,44.5)],
          [(535.5,38),(503,38),(499.75,41.25),(499.75,y7-2.75),(497,y7),(475.2,y7),(469.2,y7+6),(469.2,299.7),(457.8,311.1)],[(452,316.9),(452,380)])
    if not (left and right):
        previous=read(HOME/'flow04/245-3.txt')
        for n in p:
            if not (left if int(n[-1])<4 else right):
                p[n]=previous[n]
    return p
