import sys,os,json,hashlib,re,math,collections,wx,pcbnew as p
from pathlib import Path
sink=wx.LogStderr();old=wx.Log.SetActiveTarget(sink)
from collections import Counter
# Count pads, via connections and straight bends with the frozen native definitions.
def pads(board):
    return Counter(
        (fp.GetReference(), pad.GetNumber(), pad.GetNetname())
        for fp in board.GetFootprints()
        for pad in fp.Pads()
    )


def stats(board):
    vias = 0
    length = 0
    by_net = Counter()
    for t in board.GetTracks():
        if isinstance(t, p.PCB_VIA):
            vias += 1
        else:
            length += t.GetLength()
            by_net[t.GetNetname()] += t.GetLength()
    return dict(
        pads=sum(pads(board).values()),
        parts=len(list(board.GetFootprints())),
        vias=vias,
        length_mm=round(p.ToMM(int(length)), 3),
        by_net_mm={k: round(p.ToMM(int(v)), 3) for k, v in by_net.items()},
    )


def routing_metrics(board):
    """Count straight-segment bends outside terminals. Leave arcs separate."""
    from collections import defaultdict

    joints = defaultdict(list)
    terminals = defaultdict(list)
    for fp in board.GetFootprints():
        for pad in fp.Pads():
            terminals[pad.GetNetname()].append(pad)
    arcs = 0
    for t in board.GetTracks():
        net = t.GetNetname()
        if isinstance(t, p.PCB_VIA):
            terminals[net].append(t)
            continue
        arc = isinstance(t, p.PCB_ARC)
        arcs += int(arc)
        a, b = t.GetStart(), t.GetEnd()
        for start, end in ((a, b), (b, a)):
            joints[net, t.GetLayer(), start.x, start.y].append(
                None if arc else (end.x - start.x, end.y - start.y)
            )
    bends = 0
    for (net, layer, x, y), dirs in joints.items():
        if len(dirs) != 2 or None in dirs:
            continue
        (ax, ay), (bx, by) = dirs
        if ax * by == ay * bx:
            continue
        if not any(
            term.IsOnLayer(layer) and term.HitTest(p.VECTOR2I(x, y))
            for term in terminals[net]
        ):
            bends += 1
    board.BuildConnectivity()
    return dict(
        stats(board),
        straight_bends=bends,
        arcs=arcs,
        unconnected=board.GetConnectivity().GetUnconnectedCount(False),
    )


f=Path('grade/candidate/board.kicad_pcb').resolve();b=p.LoadBoard(str(f))
L=[p.F_Cu,p.B_Cu] if b.GetCopperLayerCount()==2 else [p.F_Cu,p.In1_Cu,p.In2_Cu,p.B_Cu]
detailed=sys.argv[1:]==['--details']
m=routing_metrics(b) if detailed else dict(vias=sum(isinstance(t,p.PCB_VIA) for t in b.GetTracks()))
outline=p.SHAPE_POLY_SET();ok=b.GetBoardPolygonOutlines(outline,False)
outside=[];pins=[];pth=0;distances=[];nets=collections.defaultdict(list)
for part in b.GetFootprints():
 r=part.GetReference()
 for a in part.Pads():
  pth+=int(a.GetAttribute()==p.PAD_ATTRIB_PTH)
  n=a.GetNetname()
  if not n:continue
  q=a.GetPosition();x,y=q.x/1e6,q.y/1e6
  k=r+'.'+a.GetNumber()
  if not outline.Contains(q):outside.append(k)
  pins.append([k,n,x,y,next(i for i,l in enumerate(L) if a.IsOnLayer(l))])
  nets[n].append((r,k,x,y))
for n,P in nets.items():
 if re.search('gnd|vss|earth|^0v$',n,re.I):continue
 for r,k,x,y in P:
  if not re.match('U[0-9]',r):continue
  cs=sorted((round(math.hypot(x-X,y-Y),4),K) for R,K,X,Y in P if re.match('C[0-9]',R))
  if cs:distances.append([n,k,*cs[0]])
tracks=collections.defaultdict(list)
for a in b.GetTracks():
 if not isinstance(a,p.PCB_VIA):tracks[a.GetNetname()].append([a.GetLength()/1e6,a.GetWidth()/1e6,L.index(a.GetLayer())+1])
m.update(outline=ok,outside=outside)
if detailed:m.update(nearestCap=distances,netMetrics={n:[round(sum(t[0] for t in T),4),min(t[1] for t in T),max(t[1] for t in T),sorted(set(t[2] for t in T))] for n,T in tracks.items()})
Path('grade/verified.json').write_text(json.dumps(dict(pcb=hashlib.sha256(f.read_bytes()).hexdigest(),layers=len(L),probes=pins,expected_pth=pth+m['vias'],metrics=m),indent=1))
