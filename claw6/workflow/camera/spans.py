"""Length along ordered B10 camera traces. Only analyses existing CAD / CAM data."""
import sys, json, tempfile, math
from pathlib import Path
from collections import defaultdict
sys.path.insert(0,str(Path(__file__).resolve().parent.parent/'ground'))
from planes import check, sha, copper, load, sh, PCB
from camera_scope import BUS, camera_changes

def chain(name, tracks, vias):
    # Use layer and point together. Zero planar via length, no inference at crossings.
    edges = defaultdict(list)
    def link(a,b):
        check(a!=b, name+' zero length')
        edges[a].append(b)
        edges[b].append(a)
    for _,n,l,a,b,_ in tracks:
        if name==n:
            link((l,a),(l,b))
    for _,n,x,y in vias:
        if name==n:
            link((1,(x,y)),(2,(x,y)))
    ends=sorted(p for p,v in edges.items() if len(v)==1)
    check(len(ends)==2 and max(map(len,edges.values()))==2, name+' is not a serial chain '+repr(ends))
    at=ends[0]
    seen=set()
    while at!=ends[1]:
        seen.add(at)
        nxt,=set(edges[at])-seen
        yield at,nxt
        at=nxt
    check(len(seen)+1==len(edges),name+' orphan loop')

def profile(name, tracks, vias, earth):
    path, off, holes, gaps=[],[],[],[]
    length=0.
    for (l,a),(m,b) in chain(name,tracks,vias):
        if l!=m:
            holes.append(a)
            continue
        line=sh.LineString([a,b])
        path.append([l,a,b])
        sections=[]
        for piece in sh.get_parts(line.difference(earth[2-l])):
            if piece.length>0:
                v,w=piece.coords
                i,j=sorted([math.dist(a,v),math.dist(a,w)])
                sections.append((length+i,length+j,v,w))
        for start,end,v,w in sorted(sections):
            off.append([l,v,w])
            if gaps and start<=gaps[-1][1]+1e-7:
                gaps[-1][1]=end
            else:
                gaps.append([start,end])
        length+=line.length
    missing=sum(b-a for a,b in gaps)
    longest=max((b-a for a,b in gaps),default=0)
    return dict(path=path,off=off,holes=holes,gaps=gaps,mm=length,missing=missing,
                pct=100*(1-missing/length),longest=longest)

def measure(root,out,local):
    out.mkdir(exist_ok=True,parents=True)
    tempfile.tempdir=str(out)
    f=root/'cam'
    result=load(root/'result.json')
    pcb=sha(f/'project'/PCB)
    gerber=sha(f/'gerber.zip')
    check(pcb==local['source']==result['native']['pcb'] and gerber==result['cam']['gerber'],'wrong evidence')
    rows,via,tracks,*_,earth=copper(f)
    changed=camera_changes(root.parents[3],rows)
    signals={}
    for n in BUS:
        s=signals[n]=profile(n,tracks,via,earth)
        old=local['signals'][n]
        check(abs(s['mm']-old['mm'])<.00051 and abs(s['missing']-old['off_gnd_mm'])<.00051
              and len(s['holes'])==old['vias'] and abs(s['pct']-old['opp_gnd_pct'])<.051,n+' inconsistent measures')
    length=sum(s['mm'] for s in signals.values())
    missing=sum(s['missing'] for s in signals.values())
    data=dict(board=pcb,gerber=gerber,changed=changed,signals=signals,mm=length,missing=missing,
              pct=100*(1-missing/length),longest=max(s['longest'] for s in signals.values()))
    with (out/'spans.json').open('x',encoding='utf8') as h:
        json.dump(data,h,allow_nan=False)
    print(out.name,round(data['pct'],2),round(missing,3),round(data['longest'],3))

if __name__=='__main__':
    d,o,local=[Path(x).resolve() for x in sys.argv[1:]]
    measure(d,o,load(local/'measurements.json'))

