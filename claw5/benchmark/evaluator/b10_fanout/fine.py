"""B10 / 245. Fit a uniform-pitch comb to the two escape windows.
Dimensions are in 0.1 mm grid units. No reference traces as inputs.
"""
from fanout import BASE, HOME, sha, load
from run import setup
from materialize import build
from labels_only import relabel
from geometry import BUS, stats, bundle_span
import sys, argparse, json, shutil, re

def template(left=450.6,pitch=4.65,bank=448.8,cap=239.22,via=458,low=45,
             step=10,knee=490,y2=61,tip=434.1,top=317.35):
    a,b,c,d,e,f,g,h=[round(left+i*pitch,5) for i in range(8)]
    paths={}
    def net(i,start,inner,end):
        pts=[]
        for layer,points in [(1,start),(2,inner),(1,end)]:
            for x,y in points:
                p=round(x,5),round(y,5),layer
                if not pts or pts[-1]!=p:pts.append(p)
        paths['D_DATA'+str(i)]=pts
    # Fixed escape windows for this placement. Maintain 45 degree tangencies.
    net(0,[(507,63),(507,71),(498.4,79.6),(bank,79.6)],
        [(bank,79.6),(a,79.6+a-bank),(a,cap-a+bank),(bank,cap)],
        [(bank,cap),(437,cap+bank-437),(437,265)])
    net(1,[(497,63),(497,55),(494,52),(457,52),(bank,509-bank),(bank,70)],
        [(bank,70),(b,70+b-bank),(b,cap+8.85-b+bank),(bank,cap+8.85)],
        [(bank,cap+8.85),(442,cap+8.85+bank-442),(442,265)])
    net(2,[(492,63),(492,71),(491.05,71.95),(via+71.95-y2,71.95),(via,y2)],
        [(via,y2),(d,y2+d-via),(d,302-d+456),(456,302),(456,315),
         (456+315-top,top),(tip+top-305,top),(tip,305),(tip,285)],
        [(tip,285),(439,285),(447,277),(447,265)])
    net(3,[(502,63),(502,70),(496.22,75.78),(via+5.78,75.78),(via,70)],
        [(via,70),(c,70+c-via),(c,285-c+457),(457,285),(450,285)],
        [(450,285),(452,283),(452,265)])
    rail=low+3*step
    net(4,[(512,63),(512,rail)],
        [(512,rail),(486,rail),(h,486+rail-h),(h,316-h+476),(476,316)],
        [(476,316),(480,320),(497,320)])
    net(5,[(522,63),(522,low+3),(519,low)],
        [(519,low),(knee,low),(e,knee+low-e),(e,304-e+460),(460,304),(460,309),(476,325)],
        [(476,325),(497,325)])
    net(6,[(532,63),(532,52.9),(533.5,51.4)],
        [(533.5,51.4),(584.9-low-2*step,low+2*step),(knee,low+2*step),(g,knee+low+2*step-g),(g,307-g+476),(476,307)],
        [(476,307),(457,326),(457,380)])
    net(7,[(542,63),(542,low)],
        [(542,low),(530.75,low),(530.75-step,low+step),(knee,low+step),(f,knee+low+step-f),(f,307-f+467),(467,307)],
        [(467,307),(452,322),(452,380)])
    return paths

def read(file):
    return {n:[(float(x),float(y),int(l))for x,y,l in (p.split(',') for p in pts)]
            for n,*pts in (s.split() for s in file.read_text().splitlines())}
def copper(paths):
    ref=read(BASE/'245-3.txt')
    assert paths.keys()==ref.keys()==BUS
    lines=[];holes=[]
    for n,pts in paths.items():
        assert {pts[0],pts[-1]}=={ref[n][0],ref[n][-1]}
        for (x,y,l),(u,v,k) in zip(pts,pts[1:]):
            if l!=k:
                assert (x,y)==(u,v)
                holes.append([n,round(x/10+.025,5),round(y/10,5)])
            else:
                assert (x,y)!=(u,v) and (x==u or y==v or abs(abs(x-u)-abs(y-v))<.00001)
                lines.append([n,l,round(x/10+.025,5),round(y/10,5),round(u/10+.025,5),round(v/10,5),8,0])
    return lines,holes

def publish(dest,paths):
    lines,holes=copper(paths)
    print(stats(lines,holes),bundle_span([t[:6]for t in lines],8),flush=True)
    setup(dest)
    sys.path.insert(0,str(dest))
    file=dest/'245-3.txt'
    file.write_text(''.join(n+' '+' '.join(f'{x:.5f},{y:.5f},{l}'for x,y,l in pts)+'\n'for n,pts in paths.items()))
    assert read(file)==paths
    tag=build(dest,245,3,float)
    shutil.copyfile(dest/tag/'pcb/PCB.epcb2',dest/(tag+'-initial.epcb2'))
    relabel(dest,245)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('output')
    opt=p.parse_args()
    if not __debug__ or not re.fullmatch('[a-zA-Z0-9_-]+',opt.output):p.error('invalid output')
    publish(HOME/opt.output,template())
