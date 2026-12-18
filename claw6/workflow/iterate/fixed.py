"""KiCad IO for fixed placement. All coordinates and primitives come from the agents."""
from pathlib import Path
import sys, json, hashlib, math, atexit, os
import pcbnew as p
import wx
sink=wx.LogStderr()
old=wx.Log.SetActiveTarget(sink)
atexit.register(wx.Log.FlushActive)
def read(f):return json.loads(Path(f).read_text(encoding='utf-8-sig'))
def write(f,d):
    with Path(f).open('x', encoding='utf8') as h:json.dump(d,h,ensure_ascii=False,indent=1,allow_nan=False)
def pos(v):return [v.x/1e6,v.y/1e6]
def point(x,y):
    assert all(type(n) in (float,int) and math.isfinite(n) for n in (x,y))
    return p.VECTOR2I(round(1e6*x),round(1e6*y))
def width(n):
    assert type(n) in (float,int) and math.isfinite(n) and 0<n<100
    return round(n*1e6)
mode=sys.argv[1]
src=Path(sys.argv[2]).resolve()
board=p.LoadBoard(str(src))
assert board
layers=[p.F_Cu,p.B_Cu] if board.GetCopperLayerCount()==2 else [p.F_Cu,p.In1_Cu,p.In2_Cu,p.B_Cu]
assert board.GetCopperLayerCount()==len(layers)
def pads():
    for i,f in enumerate(board.GetFootprints()):
        for k,a in enumerate(f.Pads()):
            pin=f.GetReference()+'.'+a.GetNumber()+'#'+str(i)+'-'+str(k)
            yield dict(key=pin,net=a.GetNetname(),xy=pos(a.GetPosition()),size=pos(a.GetSize()),
                       drill=pos(a.GetDrillSize()),angle=a.GetOrientationDegrees(),layers=[j+1 for j,l in enumerate(layers) if a.IsOnLayer(l)],
                       pth=a.GetAttribute()==p.PAD_ATTRIB_PTH)
if mode=='survey':
    assert not list(board.GetTracks()),'source contains routes'
    box=board.GetBoardEdgesBoundingBox()
    items=list(pads())
    write('survey.json',dict(unit='absolute mm',layers=['F.Cu','B.Cu'] if len(layers)==2 else ['F.Cu','In1.Cu','In2.Cu','B.Cu'],display_names=[board.GetLayerName(l) for l in layers],
          bounds=[pos(box.GetOrigin()),pos(box.GetEnd())],pads=items,
          nets=sorted({q['net'] for q in items if q['net']}),zones=len(list(board.Zones())),
          copper_graphics=sum(any(d.GetLayer()==k for k in layers) for d in board.GetDrawings())))
elif mode=='emit':
    assert not list(board.GetTracks())
    data=read(sys.argv[3])
    for net,l,w,*pts in data['routes']:
        assert net and board.FindNet(net) and type(l)==int and 1<=l<=len(layers) and len(pts)>=2
        for a,z in zip(pts,pts[1:]):
            assert a!=z
            t=p.PCB_TRACK(board)
            t.SetLayer(layers[l-1]);t.SetWidth(width(w));t.SetStart(point(*a));t.SetEnd(point(*z))
            t.SetNet(board.FindNet(net));board.Add(t)
    for net,x,y,d,h in data['vias']:
        assert board.FindNet(net) and net and width(d)>width(h)
        t=p.PCB_VIA(board)
        t.SetLayerPair(p.F_Cu,p.B_Cu);t.SetWidth(width(d));t.SetDrill(width(h))
        t.SetPosition(point(x,y));t.SetNet(board.FindNet(net));board.Add(t)
    dest=Path(sys.argv[4]).resolve()
    tmp=dest.with_name('transcript.kicad_pcb')
    assert not dest.exists() and not tmp.exists() and p.SaveBoard(str(tmp),board)
    tmp.rename(dest)
elif mode=='verify':
    import collections
    sys.path.insert(0,str(Path(os.environ['CLAW5_HOME'])/'benchmark/evaluator'))
    import native
    native.p=p
    orig=read('survey.json')
    def norm(a):return json.dumps({k:v for k,v in a.items() if k!='key'},sort_keys=True)
    assert sorted(map(norm,pads()))==sorted(map(norm,orig['pads']))
    probes=[]
    for q in pads():
        if not q['net']:continue
        assert q['layers'] and (q['pth'] or len(q['layers'])==1),'unsupported probe '+q['key']
        probes.append([q['key'],q['net'],*q['xy'],q['layers'][0]-1])
    geom=read('first/geometry.json')
    pt=lambda a:tuple(round(v*1e6) for v in a)
    seg=collections.Counter((n,l,width(w),*sorted([pt(a),pt(z)])) for n,l,w,*pts in geom['routes'] for a,z in zip(pts,pts[1:]))
    via=collections.Counter((n,pt([x,y]),width(d),width(h)) for n,x,y,d,h in geom['vias'])
    for t in board.GetTracks():
        if isinstance(t,p.PCB_VIA):
            via[t.GetNetname(),pt(pos(t.GetPosition())),t.GetWidth(p.F_Cu),t.GetDrillValue()]-=1
        else:
            seg[t.GetNetname(),layers.index(t.GetLayer())+1,t.GetWidth(),*sorted([pt(pos(t.GetStart())),pt(pos(t.GetEnd()))])]-=1
    assert not any(seg.values()) and not any(via.values())
    d=src.parent.parent
    write(d/'connectivity.json',native.routing_metrics(board))
    write(d/'verified.json',dict(pcb=hashlib.sha256(src.read_bytes()).hexdigest(),probes=probes,
          layers=len(layers),expected_pth=sum(q['pth'] for q in orig['pads'])+len(geom['vias'])))
else:raise ValueError(mode)
