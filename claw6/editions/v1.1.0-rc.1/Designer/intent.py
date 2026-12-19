"""Read-only module intent comparison against native copper, KiCad Python."""
import sys,json,collections,hashlib,re
from pathlib import Path
import pcbnew as p,wx
sink=wx.LogStderr();old=wx.Log.SetActiveTarget(sink)
def read(f):return json.loads(f.read_text(encoding='utf-8-sig'))
def pt(q):return q.x,q.y
def mm(x):return round(x*1e6)
def expected(d,layers):
    c=collections.Counter()
    for file in (d/'modules').glob('*.json'):
        j=read(file)
        for n,x,y,w,h in j.get('vias',[]):c[('via',(mm(x),mm(y)),mm(w),mm(h),n)]+=1
        for n,l,w,*path in j.get('routes',[]):
            for a,z in zip(path,path[1:]):
                c[('line',layers[l-1],mm(w),tuple(sorted(tuple(map(mm,u)) for u in (a,z))),n)]+=1
    return c
def check(d):
    path=d/'project'/read(d.parent/'input/task.json')['pcb']
    board=p.LoadBoard(str(path))
    layers=[p.F_Cu,p.B_Cu] if board.GetCopperLayerCount()==2 else [p.F_Cu,p.In1_Cu,p.In2_Cu,p.B_Cu]
    a=expected(d,layers);b=collections.Counter()
    for q in board.GetTracks():
        if isinstance(q,p.PCB_VIA):b[('via',pt(q.GetPosition()),q.GetWidth(p.F_Cu),q.GetDrillValue(),q.GetNetname())]+=1
        else:b[('line',q.GetLayer(),q.GetWidth(),tuple(sorted((pt(q.GetStart()),pt(q.GetEnd())))),q.GetNetname())]+=1
    return dict(board=d.parent.name,tag=d.name,pcb=hashlib.sha256(path.read_bytes()).hexdigest(),records=sum(a.values()),matches=(a==b),missing=list((a-b).elements()),unexpected=list((b-a).elements()))
if __name__=='__main__':
 Path('intent.json').write_text(json.dumps(check(Path(sys.argv[1]))),encoding='utf8')
